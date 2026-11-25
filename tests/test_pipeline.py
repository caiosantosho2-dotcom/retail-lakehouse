"""Testes do comando único `python -m src.pipeline` (a ordem, a parada no erro e o resumo). Os processos são simulados:
cada etapa já tem os seus testes, e o pipeline completo sobre os dados reais está em docs/validacao/fase3c_gold.md."""
from __future__ import annotations

import sys

import pytest
import yaml

from src import pipeline


def simular(monkeypatch, codigos: dict[str, int]) -> list[list[str]]:
    chamadas = []

    def falso(comando, cwd, env=None):
        chamadas.append(comando)
        falso.ambientes.append((env or {}).get(pipeline.VARIAVEL))
        return type("R", (), {"returncode": codigos.get(comando[2], 0)})()

    falso.ambientes = []
    monkeypatch.setattr(pipeline.subprocess, "run", falso)
    simular.ambientes = falso.ambientes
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
