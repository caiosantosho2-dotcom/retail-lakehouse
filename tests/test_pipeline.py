"""Testes do comando único `python -m src.pipeline` (a ordem, a parada no erro e o resumo). Os processos são simulados:
cada etapa já tem os seus testes, e o pipeline completo sobre os dados reais está em docs/validacao/fase3c_gold.md."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pytest
import yaml
from deltalake import DeltaTable, write_deltalake

from src import pipeline, registro_rodadas
from src.comum import carregar_config


def simular(monkeypatch, codigos: dict[str, int]) -> list[list[str]]:
    """Simula os processos das etapas. As chamadas ao registro de rodadas (G60) vão para `simular.registros`, como o
    JSON de cada etapa; o código delas vem de `codigos[pipeline.REGISTRO]` (padrão 0)."""
    chamadas = []
    registros = []

    def falso(comando, cwd, env=None):
        if comando[2] == pipeline.REGISTRO:
            registros.append(json.loads(comando[comando.index("--registro") + 1]))
            return type("R", (), {"returncode": codigos.get(pipeline.REGISTRO, 0)})()
        chamadas.append(comando)
        falso.ambientes.append((env or {}).get(pipeline.VARIAVEL))
        return type("R", (), {"returncode": codigos.get(comando[2], 0)})()

    falso.ambientes = []
    monkeypatch.setattr(pipeline.subprocess, "run", falso)
    simular.ambientes = falso.ambientes
    simular.registros = registros
    return chamadas


def test_roda_as_cinco_etapas_em_ordem_cada_uma_num_processo(monkeypatch, capsys):
    chamadas = simular(monkeypatch, {})
    assert pipeline.main([]) == 0
    assert chamadas == [[sys.executable, "-m", m] for m in
                        ("src.bronze.ingest", "src.silver.build", "src.gold.build", "src.gold.export", "src.gold.reconcile")]
    saida = capsys.readouterr().out
    assert "Resumo do pipeline" in saida and saida.count("sucesso") == 6   # 5 etapas + o total


def test_para_no_primeiro_erro_com_codigo_1(monkeypatch, capsys):
    chamadas = simular(monkeypatch, {"src.gold.build": 1})
    assert pipeline.main([]) == 1
    assert [c[2] for c in chamadas] == ["src.bronze.ingest", "src.silver.build", "src.gold.build"]
    saida = capsys.readouterr().out
    assert "gold build" in saida and "erro (código 1)" in saida
    assert saida.count("não rodou") == 2 and "parou no primeiro erro" in saida


def test_config_vai_para_todas_as_etapas(monkeypatch, tmp_path):
    chamadas = simular(monkeypatch, {})
    config = tmp_path / "config.yaml"
    assert pipeline.main(["--config", str(config)]) == 0
    assert all(c[-2:] == ["--config", str(config.resolve())] for c in chamadas)


def lake_com(tmp_path, bronze=True, silver=True, sem=()) -> str:
    """Config mínimo e um lake com as pastas _delta_log das tabelas da bronze e da silver (menos as de `sem`)."""
    cfg = {"paths": {"lake": "lake"}, "bronze": {"tabelas": [{"tabela": "vendas"}, {"tabela": "produto"}]},
           "silver": {"clean": [{"tabela": "vendas"}], "context": [{"tabela": "sales/fact_sales"}]}}
    tabelas = (["bronze/vendas", "bronze/produto"] if bronze else []) + \
              (["silver/clean/vendas", "silver/context/sales/fact_sales"] if silver else [])
    for tabela in tabelas:
        if tabela not in sem:
            (tmp_path / "lake" / tabela / "_delta_log").mkdir(parents=True)
    caminho = tmp_path / "config.yaml"
    caminho.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return str(caminho)


def test_escolhe_etapas_e_roda_na_ordem_do_pipeline(monkeypatch, tmp_path, capsys):
    config = lake_com(tmp_path)
    chamadas = simular(monkeypatch, {})
    # a ordem digitada não importa: rodam sempre bronze, silver, gold, export, reconcile
    assert pipeline.main(["--config", config, "--etapas", "reconcile,GOLD, export"]) == 0
    assert [c[2] for c in chamadas] == ["src.gold.build", "src.gold.export", "src.gold.reconcile"]
    assert simular.ambientes == ["gold,export,reconcile"] * 3          # a exportação grava isso no manifest
    saida = capsys.readouterr().out
    assert saida.count("pulada") == 2 and "etapas: gold, export, reconcile" in saida


def test_sem_a_opcao_roda_tudo_e_avisa_as_etapas(monkeypatch):
    simular(monkeypatch, {})
    assert pipeline.main([]) == 0
    assert simular.ambientes == ["bronze,silver,gold,export,reconcile"] * 5


def test_etapa_desconhecida_ou_vazia_e_erro_de_uso(monkeypatch):
    chamadas = simular(monkeypatch, {})
    for texto in ("gold,platina", ","):
        with pytest.raises(SystemExit) as e:
            pipeline.main(["--etapas", texto])
        assert e.value.code == 2
    assert chamadas == []


def test_falta_tabela_da_etapa_pulada_para_antes_de_rodar(monkeypatch, tmp_path, capsys):
    config = lake_com(tmp_path, sem=("silver/context/sales/fact_sales",))
    chamadas = simular(monkeypatch, {})
    assert pipeline.main(["--config", config, "--etapas", "gold,export"]) == 1
    assert chamadas == []
    saida = capsys.readouterr().out
    assert "silver/context/sales/fact_sales" in saida and "Nada rodou" in saida


def test_pular_bronze_confere_a_bronze_e_nao_a_silver_que_vai_rodar(monkeypatch, tmp_path):
    config = lake_com(tmp_path, silver=False)        # a silver ainda não existe, mas vai ser construída
    chamadas = simular(monkeypatch, {})
    assert pipeline.main(["--config", config, "--etapas", "silver,gold"]) == 0
    assert [c[2] for c in chamadas] == ["src.silver.build", "src.gold.build"]
    vazio = lake_com(tmp_path / "outro", bronze=False)
    assert pipeline.main(["--config", vazio, "--etapas", "silver"]) == 1


def test_so_a_bronze_nao_confere_nada(monkeypatch, tmp_path):
    config = lake_com(tmp_path, bronze=False, silver=False)
    chamadas = simular(monkeypatch, {})
    assert pipeline.main(["--config", config, "--etapas", "bronze"]) == 0
    assert [c[2] for c in chamadas] == ["src.bronze.ingest"]


# ---------------------------------------------------------------- registro de rodadas (G60)

def test_registra_cada_etapa_que_rodou_inclusive_a_que_falhou(monkeypatch):
    simular(monkeypatch, {"src.gold.build": 3})
    assert pipeline.main([]) == 1
    regs = simular.registros
    assert [(r["etapa"], r["status"], r["codigo_saida"]) for r in regs] == [
        ("bronze", "sucesso", 0), ("silver", "sucesso", 0), ("gold", "erro", 3)]   # export e reconcile não rodaram
    assert len({r["rodada_id"] for r in regs}) == 1
    assert all(r["etapas_rodada"] == "bronze,silver,gold,export,reconcile" for r in regs)
    assert all(datetime.fromisoformat(r["inicio"]) <= datetime.fromisoformat(r["fim"]) for r in regs)


def test_etapas_puladas_nao_ganham_linha(monkeypatch, tmp_path):
    config = lake_com(tmp_path)
    simular(monkeypatch, {})
    assert pipeline.main(["--config", config, "--etapas", "gold,reconcile"]) == 0
    assert [r["etapa"] for r in simular.registros] == ["gold", "reconcile"]
    assert {r["etapas_rodada"] for r in simular.registros} == {"gold,reconcile"}


def test_falha_no_registro_para_o_pipeline(monkeypatch, capsys):
    chamadas = simular(monkeypatch, {pipeline.REGISTRO: 1})
    assert pipeline.main([]) == 1
    assert [c[2] for c in chamadas] == ["src.bronze.ingest"]
    saida = capsys.readouterr().out
    assert "erro no registro da rodada (etapa: sucesso)" in saida and saida.count("não rodou") == 4


def config_registro(tmp_path) -> dict:
    caminho = tmp_path / "config.yaml"
    caminho.write_text(yaml.safe_dump({"paths": {"lake": "lake", "export": "export"},
                                       "bronze": {"fuso": "America/Sao_Paulo"}}), encoding="utf-8")
    return carregar_config(caminho)


def registro(etapa: str, inicio: datetime, segundos: float = 2.5, status: str = "sucesso") -> dict:
    return {"rodada_id": "r1", "etapas_rodada": "bronze,silver,gold,export,reconcile", "etapa": etapa,
            "inicio": inicio.isoformat(), "fim": (inicio + timedelta(seconds=segundos)).isoformat(),
            "status": status, "codigo_saida": 0 if status == "sucesso" else 1}


def test_registro_grava_a_linha_com_duracao_e_commit(tmp_path):
    cfg = config_registro(tmp_path)
    inicio = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
    registro_rodadas.registrar(cfg, registro("reconcile", inicio, 12.25))
    registro_rodadas.registrar(cfg, registro("reconcile", inicio, 1.0, status="erro"))   # append, sem sobrescrever
    t = DeltaTable(str(tmp_path / "lake" / "_controle" / "pipeline_runs")).to_pyarrow_table()
    assert t.column_names == registro_rodadas.esquema("America/Sao_Paulo").names
    linhas = sorted(t.to_pylist(), key=lambda l: l["status"], reverse=True)   # o Delta não garante a ordem (G20)
    assert [(l["status"], l["duracao_s"], l["linhas_gravadas"]) for l in linhas] == [
        ("sucesso", 12.25, None), ("erro", 1.0, None)]
    assert linhas[0]["inicio"] == inicio      # o mesmo instante (o Delta guarda o timestamp em UTC)
    hash_commit, sujo = registro_rodadas.commit()
    assert linhas[0]["commit"] == hash_commit and len(hash_commit) == 40 and linhas[0]["commit_sujo"] == sujo


def test_linhas_gravadas_contam_so_a_rodada_e_o_sucesso(tmp_path):
    cfg = config_registro(tmp_path)
    fuso = "America/Sao_Paulo"
    inicio = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
    antes, depois = inicio - timedelta(hours=1), inicio + timedelta(seconds=5)
    esquema = pa.schema([("carregado_em", pa.timestamp("us", tz=fuso)), ("linhas_gravadas", pa.int64()),
                         ("status", pa.string())])
    write_deltalake(str(tmp_path / "lake" / "bronze" / "_controle_cargas"), pa.Table.from_pylist([
        {"carregado_em": antes, "linhas_gravadas": 1000, "status": "sucesso"},     # rodada anterior
        {"carregado_em": depois, "linhas_gravadas": 30, "status": "sucesso"},
        {"carregado_em": depois, "linhas_gravadas": 12, "status": "sucesso"},
        {"carregado_em": depois, "linhas_gravadas": 0, "status": "erro"},
    ], schema=esquema))
    # a etapa falhou (uma tabela com erro), mas as que deram certo gravaram e contam
    assert registro_rodadas.registrar(cfg, registro("bronze", inicio, status="erro"))["linhas_gravadas"] == 42
    # etapa com controle ainda inexistente gravou 0 linhas
    assert registro_rodadas.linhas_gravadas(cfg, "silver", inicio, "erro") == 0


def test_linhas_da_exportacao_vem_do_manifest_desta_rodada(tmp_path):
    cfg = config_registro(tmp_path)
    inicio = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
    pasta = tmp_path / "export"
    pasta.mkdir()
    def manifest(gerado_em):
        (pasta / "manifest.json").write_text(json.dumps({"gerado_em": gerado_em.isoformat(timespec="seconds"),
            "arquivos": [{"nome": "a.json", "linhas": 7}, {"nome": "b.json", "linhas": 5}]}), encoding="utf-8")
    manifest(inicio + timedelta(seconds=30))
    assert registro_rodadas.linhas_gravadas(cfg, "export", inicio, "sucesso") == 12
    assert registro_rodadas.linhas_gravadas(cfg, "export", inicio, "erro") is None          # pasta antiga mantida
    manifest(inicio - timedelta(days=1))
    assert registro_rodadas.linhas_gravadas(cfg, "export", inicio, "sucesso") is None       # manifest antigo


def test_registro_pela_linha_de_comando_e_erro_vira_codigo_1(tmp_path, capsys):
    caminho = tmp_path / "config.yaml"
    config_registro(tmp_path)
    inicio = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
    assert registro_rodadas.main(["--config", str(caminho), "--registro", json.dumps(registro("gold", inicio))]) == 0
    assert DeltaTable(str(tmp_path / "lake" / "_controle" / "pipeline_runs")).to_pyarrow_table().num_rows == 1
    assert registro_rodadas.main(["--config", str(caminho), "--registro", "{}"]) == 1
    assert "Falha ao gravar o registro da rodada" in capsys.readouterr().out
