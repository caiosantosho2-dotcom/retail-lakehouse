"""Testes da gold (base comum, features, modelos e métricas) sobre uma silver sintética (tests/gold_sintetico.py).

A igualdade com o RAG e com o painel publicado é provada pelas conferências sobre os dados reais
(docs/validacao/fase3a_gold.md e fase3b_gold.md), não aqui: estes testes cobrem a parte mecânica (janela, definições,
macros, grão e colunas, semente, controle).
"""
from __future__ import annotations

import dataclasses
import importlib.util
import json
import math
import shutil
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pytest
import yaml
from deltalake import DeltaTable, write_deltalake

from src.comum import RAIZ, caminho_tabela, carregar_config, registrar_delta
from src.gold import build, export, reconcile
from src.gold.modelos import parametros
from tests.gold_sintetico import gerar

_spec = importlib.util.spec_from_file_location("espiar", RAIZ / "scripts" / "espiar.py")
espiar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(espiar)

MODELOS = ["customer_segment", "rfm_k_evaluation", "rfm_segment_profile", "churn_score", "churn_test_score",
           "churn_classifier", "churn_roc", "clv_segment", "discount_test_pair", "discount_test_segment", "model_summary"]
FEATURES = ["customer_rfm_features", "churn_features", "clv_features"]
METRICAS = [n for n, tipo in build.METRICAS if tipo in ("tabela", "por_periodo_departamento", "layout", "intervalo")]
TABELAS = [f"features/{t}" for t in FEATURES] + [f"models/{t}" for t in MODELOS]
TODAS = TABELAS + [f"metrics/{t}" for t in METRICAS]
SEGMENTOS = {"Fiéis", "Regulares", "Esporádicos", "Em pausa"}


def montar_config(pasta: Path) -> Path:
    """Config com a seção gold real (config.example.yaml) e o lake em `pasta`."""
    real = yaml.safe_load((RAIZ / "config.example.yaml").read_text(encoding="utf-8"))
    real["paths"] = {"raw": "raw", "lake": "lake", "export": "export/painel_v4", "contratos": str(RAIZ / "contracts"),
                     "painel_publicado": "publicado"}
    real["duckdb"] = {"memory_limit": "256MB", "threads": 1}
    # Vazamento (v5) na silver sintética: só 3 subcategorias e ~250 clientes; com os cortes reais nenhum par seria
    # elegível. Os cortes menores exercitam a mecânica; as regras com os cortes reais são testadas nos casos à mão.
    real["gold"]["vazamento"].update({"min_clientes_a": 10, "min_lift_clientes": 0.5})
    real["gold"]["conferencia"]["vazamento_par"] = {"departamento_a": "GROCERY", "subcategoria_a": "SOUP",
                                                    "departamento_b": "GROCERY", "subcategoria_b": "BREAD"}
    caminho = pasta / "config.yaml"
    caminho.write_text(yaml.safe_dump(real, allow_unicode=True), encoding="utf-8")
    return caminho


@pytest.fixture(scope="module")
def pronto(tmp_path_factory) -> tuple[Path, dict]:
    """Silver sintética + gold construída DUAS vezes: num processo só e pela linha de comando (um processo por etapa,
    G33). As duas versões iguais provam a idempotência e que separar os processos não muda o resultado."""
    pasta = tmp_path_factory.mktemp("gold")
    config = montar_config(pasta)
    perfil = gerar(pasta / "lake")
    cfg = carregar_config(config)
    assert build.executar(cfg) == 0
    assert build.main(["--config", str(config)]) == 0
    return config, perfil


@pytest.fixture
def cfg(pronto) -> dict:
    return carregar_config(pronto[0])


@pytest.fixture
def con(cfg):
    c = build.preparar_conexao(cfg)
    build.configurar_metricas(c, cfg)
    for t in TODAS:
        registrar_delta(c, t.split("/")[1], caminho_tabela(cfg, "gold", t))
    yield c
    c.close()


def um(con, sql):
    return con.sql(sql).fetchall()[0]


def resumo(con, modelo: str, chave: str):
    return json.loads(um(con, f"SELECT value FROM model_summary WHERE model = '{modelo}' AND key = '{chave}'")[0])


# ---------------------------------------------------------------- grãos (seção "Grãos e dimensões" das decisões)

# Chave de cada tabela da gold. Conferidos nos dados reais em 11/11/2026 (linhas = chaves distintas, 0 nulos).
GRAOS = {
    "features/customer_rfm_features": ["household_key"],
    "features/churn_features": ["household_key", "snapshot_week"],                 # cliente × foto
    "features/clv_features": ["household_key", "spend_window"],                    # cliente × janela de gasto
    "models/customer_segment": ["household_key"],
    "models/rfm_k_evaluation": ["k"],
    "models/rfm_segment_profile": ["segment"],
    "models/churn_score": ["household_key"],
    "models/churn_test_score": ["household_key", "snapshot_week"],
    "models/churn_classifier": ["classifier"],
    "models/churn_roc": ["classifier", "point"],
    "models/clv_segment": ["segment"],
    "models/discount_test_pair": ["segment_a", "segment_b"],
    "models/discount_test_segment": ["segment"],
    "models/model_summary": ["model", "key"],
    "metrics/dim_period": ["period"],
    "metrics/period_comparable_store": ["period", "store_id"],
    "metrics/customer_group": ["household_key"],
    "metrics/segment_subset": ["subset", "segment"],
    "metrics/cube_period": ["period", "segment", "department"],
    "metrics/department": ["department"],
    "metrics/revenue_over_time": ["period", "point", "segment", "department"],
    "metrics/kpi_filtered": ["period", "subset", "department"],
    "metrics/department_segment": ["period", "subset", "department"],
    "metrics/department_profile": ["period", "department"],
    "metrics/department_risk": ["period", "subset", "department"],
    "metrics/subcategory_top": ["period", "department", "subcategory"],
    "metrics/concentration": ["period", "subset"],
    "metrics/brand": ["period", "subset", "department"],
    "metrics/basket_pair": ["period", "subset", "department", "subcategory_a", "subcategory_b"],
    "metrics/network_node": ["node"],
    "metrics/network_link": ["period", "subset", "node_a", "node_b"],
    "metrics/network_neighbor": ["period", "subset", "node", "other"],
    "metrics/network_characteristic": ["period", "subset", "node_a", "node_b"],
    "metrics/crm_capacity": ["capacity", "objective", "method"],                   # v4.1
    "metrics/department_quadrant": ["period", "subset", "department"],            # v4.1
    "metrics/basket_gap_pairs": ["segment", "department_a", "subcategory_a", "department_b", "subcategory_b"],   # v5
    "metrics/basket_gap_customers": ["household_key", "department_a", "subcategory_a", "department_b", "subcategory_b"],
    "metrics/basket_gap_capacity": ["campaigns", "segment"],
}


def test_toda_tabela_da_gold_tem_grao_declarado():
    assert sorted(GRAOS) == sorted(TODAS)


@pytest.mark.parametrize("tabela", sorted(GRAOS))
def test_grao_unico_e_sem_nulos(con, tabela):
    nome, chave = tabela.split("/")[1], GRAOS[tabela]
    nulos = " OR ".join(f"{c} IS NULL" for c in chave)
    linhas, distintas, com_nulo = um(con, f"""
        SELECT count(*), count(DISTINCT ({', '.join(chave)})), count(*) FILTER (WHERE {nulos}) FROM {nome}""")
    assert linhas > 0 and linhas == distintas and com_nulo == 0, (linhas, distintas, com_nulo)


# ---------------------------------------------------------------- base comum

def test_janela_termina_na_ultima_semana_completa(con):
    # a semana 102 tem 3 dias: a janela vai até a 101; ano anterior = mesmas semanas - 52
    assert um(con, "SELECT week_start_current, week_end_current, week_start_prior, week_end_prior FROM analysis_window") \
        == (76, 101, 24, 49)


def test_semana_incompleta_no_fim_recua_a_janela(tmp_path):
    lake = tmp_path / "lake"
    gerar(lake)
    # a semana 101 perde um dia: a última completa passa a ser a 100
    dt = DeltaTable(str(lake / "silver/context/shared/dim_date")).to_pyarrow_table().to_pylist()
    for r in dt:
        if r["week_no"] == 101:
            r["days_in_week"], r["is_complete_week"] = 6, False
    write_deltalake(str(lake / "silver/context/shared/dim_date"), pa.Table.from_pylist(dt), mode="overwrite")
    cfg = carregar_config(montar_config(tmp_path))
    c = build.preparar_conexao(cfg)
    assert um(c, "SELECT week_end_current, week_start_current, week_end_prior FROM analysis_window") == (100, 75, 48)
    # os períodos do painel recuam junto
    build.configurar_metricas(c, cfg)
    c.execute(f"CREATE TEMP TABLE dim_period AS {build._sql_metrica('dim_period')}")
    assert {r for r in c.execute("SELECT period, week_start, week_end FROM dim_period").fetchall()} == \
        {("4s", 97, 100), ("13s", 88, 100), ("26s", 75, 100), ("base", 1, 100)}


def test_sales_item_so_mercadoria_ate_o_fim_e_desconto_positivo(con):
    esperado = um(con, """SELECT count(*), sum(sales_value), -sum(retail_disc + coupon_disc + coupon_match_disc)
                          FROM fact_sales WHERE is_merchandise AND week_no <= 101""")
    assert um(con, "SELECT count(*), sum(revenue), sum(discount) FROM sales_item") == esperado
    assert um(con, "SELECT count(*) FROM sales_item WHERE gross_value <> revenue + discount OR discount < 0") == (0,)
    assert um(con, "SELECT max(week_no) FROM sales_item") == (101,)


def test_customer_metrics_por_outro_caminho(con):
    # frequência = cestas distintas de mercadoria na janela; recência = dias da última compra até o fim da janela
    h = um(con, "SELECT household_key FROM customer_metrics WHERE period = 'current' ORDER BY household_key LIMIT 1")[0]
    cestas, ultima, fat = um(con, f"""SELECT count(DISTINCT f.basket_id), max(d.date), sum(f.sales_value)
        FROM fact_sales f JOIN dim_date d USING (day)
        WHERE f.household_key = {h} AND f.is_merchandise AND f.week_no BETWEEN 76 AND 101""")
    fim = um(con, "SELECT max(date) FROM dim_date WHERE week_no = 101")[0]
    m = um(con, f"SELECT frequency, recency_days, revenue FROM customer_metrics WHERE household_key = {h} AND period = 'current'")
    assert m == (cestas, (fim - ultima).days, fat)


def test_household_sem_membro_desconhecido(con, pronto):
    assert um(con, "SELECT count(*), min(household_key) FROM household") == (len(pronto[1]), 1)


def test_parametros_vem_da_secao_gold(cfg):
    parametros.configurar(cfg)
    assert parametros.CFG["semente"] == cfg["gold"]["semente"]
    assert parametros.CFG["analises"]["churn"] == cfg["gold"]["modelos"]["churn"]
    assert parametros.CFG["metricas"]["cliente_ativo_semanas"] == 8
    assert parametros.MEMO == {}


# ---------------------------------------------------------------- modelos

def test_todas_as_tabelas_dos_modelos_gravadas(cfg):
    for t in TABELAS:
        assert DeltaTable(str(caminho_tabela(cfg, "gold", t))).to_pyarrow_table().num_rows > 0, t


# ---------------------------------------------------------------- features (G12)

def test_features_do_rfm_sao_a_entrada_do_kmeans(con):
    n, segmentados = um(con, "SELECT count(*), (SELECT count(*) FROM customer_segment) FROM customer_rfm_features")
    assert n == segmentados
    assert um(con, "SELECT count(*) FROM customer_rfm_features WHERE monetary <= 0 OR week_start <> 76 OR week_end <> 101")[0] == 0
    # G21: variável = valor original; o log1p e a padronização são do modelo e não são gravados
    colunas = {c[0] for c in con.execute("DESCRIBE customer_rfm_features").fetchall()}
    assert not {c for c in colunas if c.startswith(("z_", "log1p_"))}
    seg = um(con, """SELECT count(*) FROM customer_rfm_features f JOIN customer_segment s USING (household_key)
                     WHERE f.monetary = s.monetary AND f.frequency = s.frequency AND f.recency_days = s.recency_days""")[0]
    assert seg == n


def test_features_do_churn_por_foto(con):
    papeis = dict(con.sql("SELECT role, count(DISTINCT snapshot_week) FROM churn_features GROUP BY 1").fetchall())
    assert papeis == {"treino": 10, "validacao": 1, "teste": 2, "final": 1}
    # rótulo em todas as fotos, menos na final (é o futuro)
    assert um(con, "SELECT count(*) FILTER (WHERE (label IS NULL) <> (role = 'final')) FROM churn_features")[0] == 0
    assert um(con, "SELECT count(*) FROM churn_features WHERE role = 'final'")[0] == um(con, "SELECT count(*) FROM churn_score")[0]
    # as variáveis do teste são as que geraram as notas: recência = nota da regra simples, rótulo igual
    n, iguais = um(con, """SELECT count(*), count(*) FILTER (WHERE f.recency_weeks = t.baseline_score AND f.label = t.label)
                           FROM churn_features f JOIN churn_test_score t USING (household_key, snapshot_week)
                           WHERE f.role = 'teste'""")
    assert n == iguais == um(con, "SELECT count(*) FROM churn_test_score")[0]


def test_features_do_clv_gasto_por_janela(con, pronto):
    janelas = dict(con.sql("SELECT spend_window, count(*) FROM clv_features GROUP BY 1").fetchall())
    assert janelas["atual"] == um(con, "SELECT count(*) FROM customer_segment")[0]
    assert janelas["calibracao"] + janelas["analogos_futuro"] == len(pronto[1])
    gasto = um(con, "SELECT sum(spend) FROM clv_features WHERE spend_window IN ('calibracao_futuro', 'analogos_futuro')")[0]
    assert abs(gasto - float(um(con, "SELECT sum(revenue) FROM sales_item WHERE week_no BETWEEN 50 AND 101")[0])) < 0.01


def test_segmento_um_por_cliente_com_os_nomes_do_contrato(con, pronto):
    perfil = pronto[1]
    n, distintos = um(con, "SELECT count(*), count(DISTINCT household_key) FROM customer_segment")
    assert n == distintos
    assert {r[0] for r in con.sql("SELECT DISTINCT segment FROM customer_segment").fetchall()} == SEGMENTOS
    # quem não comprou na janela fica fora (vira "Sem segmento" na 3b)
    fora = {h for h, p in perfil.items() if p == "antigo"}
    assert not fora & {r[0] for r in con.sql("SELECT household_key FROM customer_segment").fetchall()}
    assert n == um(con, "SELECT count(DISTINCT household_key) FROM customer_metrics WHERE period = 'current' AND revenue > 0")[0]
    assert um(con, "SELECT count(*) FROM rfm_k_evaluation WHERE chosen")[0] == 1


def test_perfil_do_rfm_soma_100(con):
    clientes, fat = um(con, "SELECT sum(households_pct), sum(revenue_pct) FROM rfm_segment_profile")
    assert abs(clientes - 100) < 0.5 and abs(fat - 100) < 0.5


def test_churn_devolve_probabilidade_por_cliente(con):
    limiar = resumo(con, "churn", "limiar")
    assert um(con, "SELECT count(*) FROM churn_score WHERE probability < 0 OR probability > 1")[0] == 0
    assert um(con, f"SELECT count(*) FROM churn_score WHERE is_high_risk <> (probability >= {limiar})")[0] == 0
    assert um(con, "SELECT count(*), count(DISTINCT household_key) FROM churn_score")[0] == \
        resumo(con, "churn", "populacao_prevista")
    # alertas e pausas esperadas do resumo do RAG = soma pelas probabilidades por cliente
    seg = resumo(con, "churn", "risco_por_segmento")
    alertas, pausas = um(con, "SELECT count(*) FILTER (WHERE is_high_risk), sum(probability) FROM churn_score")
    assert alertas == sum(s["alertas"] for s in seg)
    assert abs(pausas - sum(s["pausas_esperadas"] for s in seg)) < 0.01


def test_notas_do_teste_batem_com_a_matriz_e_a_auc(con):
    linhas = um(con, "SELECT count(*) FROM churn_test_score")[0]
    for nome in ("model", "baseline"):
        tn, fp, fn, tp, auc, auc_roc = um(con, f"""SELECT tn, fp, fn, tp, auc, auc_from_roc_scores
                                                  FROM churn_classifier WHERE classifier = '{nome}'""")
        assert tn + fp + fn + tp == linhas
        assert round(auc_roc, 4) == auc
    limiar = resumo(con, "churn", "limiar")
    assert um(con, f"SELECT count(*) FILTER (WHERE model_score >= {limiar} AND label = 1) FROM churn_test_score")[0] == \
        um(con, "SELECT tp FROM churn_classifier WHERE classifier = 'model'")[0]
    assert {r[0] for r in con.sql("SELECT DISTINCT snapshot_week FROM churn_test_score").fetchall()} == {85, 93}


def test_roc_vai_de_0_a_1(con):
    for nome in ("model", "baseline"):
        ini, fim, nulos = um(con, f"""SELECT arg_min(fpr, point) + arg_min(tpr, point), arg_max(fpr, point) + arg_max(tpr, point),
                                      count(*) FILTER (WHERE cutoff IS NULL) FROM churn_roc WHERE classifier = '{nome}'""")
        assert (ini, fim, nulos) == (0, 2, 1)


def test_clv_tem_os_segmentos_e_o_grupo_sem_compra(con, pronto):
    segs = {r[0] for r in con.sql("SELECT segment FROM clv_segment").fetchall()}
    assert segs == SEGMENTOS | {"Sem compra na janela"}
    total = resumo(con, "clv", "total")
    assert total["households"] == len(pronto[1])
    assert abs(um(con, "SELECT sum(clv_total) FROM clv_segment")[0] - total["clv_total_usd"]) < 0.01


def test_teste_de_desconto_pares_e_veredito(con):
    assert um(con, "SELECT count(*) FROM discount_test_pair")[0] == 6
    assert resumo(con, "teste_desconto", "veredito") in {"sem_diferenca_detectavel", "diferenca_desprezivel", "diferenca_relevante"}
    assert {r[0] for r in con.sql("SELECT model FROM model_summary").fetchall()} == {"rfm", "churn", "clv", "teste_desconto"}
    assert "conclusao" in resumo(con, "teste_desconto", "e_dai")


# ---------------------------------------------------------------- métricas: macros e uma definição por métrica

def test_macros_casos_feitos_a_mao(con):
    casos = {
        "avg_ticket(10, 4)": 2.5, "avg_ticket(10, 0)": None,
        "items_per_basket(30, 4)": 7.5, "items_per_basket(3, 0)": None,
        "discount_rate(15, 100)": 0.15, "discount_rate(1, 0)": None,
        "growth(110, 100)": 110 / 100 - 1, "growth(5, 0)": None,
        "share(1, 4)": 0.25, "share(1, 0)": None,
        "private_label_share(3, 12)": 0.25, "private_label_share(3, 0)": None,
        "penetration(20, 80)": 0.25, "penetration(2, 0)": None,
        "frequency(9, 3)": 3.0, "frequency(9, 0)": None,
        "support(2, 10)": 0.2, "confidence(2, 4)": 0.5,
        "lift(2, 4, 5, 10)": 1.0, "lift(4, 4, 5, 10)": 2.0,
        "jaccard(2, 4, 5)": 2 / 7,
        "index_vs_all(0.2, 0.1)": 200.0, "index_vs_all(1, 0)": None,
        "lift_index(3, 1.5)": 2.0,
    }
    for expressao, esperado in casos.items():
        valor = um(con, f"SELECT {expressao}")[0]
        assert (valor is None) if esperado is None else abs(valor - esperado) < 1e-12, expressao


def test_uma_definicao_por_metrica_nenhuma_conta_fora_das_macros():
    # Toda razão das métricas passa por uma macro de sql/gold/metricas.sql: nenhuma divisão escrita nos SQL dos cubos.
    for arquivo in sorted(build.METRICS_SQL.glob("*.sql")):
        codigo = "\n".join(l.split("--")[0] for l in arquivo.read_text(encoding="utf-8").splitlines())
        assert "/" not in codigo, arquivo.name


# ---------------------------------------------------------------- métricas: períodos, lojas e tempo

def test_periodos_terminam_na_ultima_semana_completa(con):
    linhas = con.execute("""SELECT period, week_start, week_end, prior_week_start, prior_week_end, point_grain
                            FROM dim_period ORDER BY position""").fetchall()
    assert linhas == [("4s", 98, 101, 46, 49, "day"), ("13s", 89, 101, 37, 49, "week"),
                      ("26s", 76, 101, 24, 49, "week"), ("base", 1, 101, None, None, "week")]


def test_loja_sem_venda_no_ano_anterior_nao_e_comparavel(con):
    lojas = dict(con.execute("SELECT period, list(store_id ORDER BY store_id) FROM period_comparable_store GROUP BY 1").fetchall())
    assert lojas == {"4s": [1, 2, 3], "13s": [1, 2, 3], "26s": [1, 2, 3]}
    # a loja 4 vende no período (fica no faturamento de todas as lojas), mas não no comparável
    total, comparavel = um(con, """SELECT sum(revenue), sum(revenue_comparable) FROM cube_period WHERE period = '4s'""")
    loja4 = um(con, "SELECT sum(revenue) FROM sales_item WHERE store_id = 4")[0]
    assert loja4 > 0 and total - comparavel == loja4


def test_faturamento_no_tempo_diario_em_4s_com_dia_menos_364(con):
    pontos = con.execute("""SELECT point, sum(revenue), sum(revenue_prior_year), any_value(point_grain)
                            FROM revenue_over_time WHERE period = '4s' GROUP BY point""").fetchall()
    dias = {d for (d,) in con.execute("SELECT day FROM calendar WHERE week_no BETWEEN 98 AND 101").fetchall()}
    assert {p[0] for p in pontos} <= dias and len(pontos) > 20
    for dia, fat, ant, grao in pontos:
        assert grao == "day"
        esperado = um(con, f"""SELECT coalesce(sum(revenue) FILTER (WHERE day = {dia}), 0),
                                      coalesce(sum(revenue) FILTER (WHERE day = {dia} - 364), 0)
                               FROM sales_item WHERE store_id IN (1, 2, 3)""")
        assert (fat, ant) == esperado, dia


def test_faturamento_no_tempo_semanal_e_base_sem_ano_anterior(con):
    assert {r[0] for r in con.execute("SELECT DISTINCT point_grain FROM revenue_over_time WHERE period <> '4s'").fetchall()} == {"week"}
    semana = um(con, """SELECT sum(revenue), sum(revenue_prior_year) FROM revenue_over_time
                        WHERE period = '26s' AND point = 100""")
    assert semana == um(con, """SELECT sum(revenue) FILTER (WHERE week_no = 100), sum(revenue) FILTER (WHERE week_no = 48)
                                FROM sales_item WHERE store_id IN (1, 2, 3)""")
    # base: todas as lojas (com a loja 4) e ano anterior nulo
    base = um(con, "SELECT sum(revenue), count(revenue_prior_year) FROM revenue_over_time WHERE period = 'base' AND point = 100")
    assert base == (um(con, "SELECT sum(revenue) FROM sales_item WHERE week_no = 100")[0], 0)
    assert um(con, "SELECT min(point), max(point) FROM revenue_over_time WHERE period = 'base'") == (1, 101)


# ---------------------------------------------------------------- métricas: grupos, filtros e departamento

def test_sem_segmento_e_os_15_subconjuntos(con, pronto):
    antigos = {h for h, p in pronto[1].items() if p == "antigo"}
    grupos = dict(con.execute("SELECT household_key, segment FROM customer_group").fetchall())
    assert len(grupos) == len(pronto[1])
    assert {grupos[h] for h in antigos} == {"Sem segmento"}
    assert um(con, "SELECT count(*) FROM customer_group WHERE segment = 'Sem segmento'")[0] == \
        len(pronto[1]) - um(con, "SELECT count(*) FROM customer_segment")[0]
    subconjuntos = dict(con.execute("SELECT subset, list(segment ORDER BY segment) FROM segment_subset GROUP BY 1").fetchall())
    assert len(subconjuntos) == 16
    assert sorted(subconjuntos["todos"]) == sorted(SEGMENTOS | {"Sem segmento"})
    assert um(con, "SELECT DISTINCT subset_mask FROM segment_subset WHERE subset = 'Fiéis+Regulares'")[0] == 3
    assert "Sem segmento" not in {s for k, v in subconjuntos.items() if k != "todos" for s in v}


def test_kpi_com_um_departamento_usa_as_definicoes_do_painel(con):
    # G10: cestas com o departamento; ticket = faturamento do departamento ÷ essas cestas; clientes ativos = compraram o
    # departamento nas 8 semanas finais (94–101)
    k = um(con, """SELECT baskets, avg_ticket, active_customers FROM kpi_filtered
                   WHERE period = '26s' AND subset = 'todos' AND department = 'PRODUCE'""")
    cestas, fat = um(con, """SELECT count(DISTINCT basket_id), sum(revenue) FROM sales_item
                            WHERE department = 'PRODUCE' AND week_no BETWEEN 76 AND 101""")
    ativos = um(con, "SELECT count(DISTINCT household_key) FROM sales_item WHERE department = 'PRODUCE' AND week_no BETWEEN 94 AND 101")[0]
    assert k == (cestas, float(fat) / cestas, ativos)
    # sem departamento, clientes ativos é a regra de customer_metrics
    assert um(con, "SELECT active_customers FROM kpi_filtered WHERE period = '26s' AND subset = 'todos' AND department = 'todos'")[0] == \
        um(con, "SELECT count(*) FROM customer_metrics WHERE period = 'current' AND is_active")[0]


def test_dinheiro_em_risco_so_de_quem_tem_alerta(con):
    risco = um(con, "SELECT money_at_risk FROM department_risk WHERE subset = 'todos' AND department = 'todos'")[0]
    esperado = um(con, """SELECT coalesce(sum(i.revenue), 0) FROM sales_item i JOIN churn_score c USING (household_key)
                          WHERE c.is_high_risk AND i.week_no BETWEEN 76 AND 101""")[0]
    assert risco == esperado
    assert um(con, "SELECT count(*) FROM department_risk WHERE money_at_risk > revenue")[0] == 0


def test_cubo_soma_todo_o_faturamento_do_periodo(con):
    for periodo, ini in (("4s", 98), ("26s", 76), ("base", 1)):
        assert um(con, f"SELECT sum(revenue) FROM cube_period WHERE period = '{periodo}'")[0] == \
            um(con, f"SELECT sum(revenue) FROM sales_item WHERE week_no BETWEEN {ini} AND 101")[0], periodo


def test_pares_de_cesta_e_rede(con):
    pares = con.execute("SELECT DISTINCT department, subcategory_a, subcategory_b FROM basket_pair").fetchall()
    assert pares == [("GROCERY", "BREAD", "SOUP")]
    assert um(con, "SELECT min(baskets_pair) FROM basket_pair")[0] >= 200
    nos, fora = um(con, "SELECT count(*), count(*) FILTER (WHERE x NOT BETWEEN 0 AND 1 OR y NOT BETWEEN 0 AND 1) FROM network_node")
    assert nos == 3 and fora == 0   # as 3 subcategorias de mercadoria
    assert um(con, "SELECT count(*) FROM network_link WHERE period = '26s' AND subset = 'todos'")[0] > 0


# ---------------------------------------------------------------- execução

def ordenada(caminho: str, versao: int) -> pa.Table:
    """A leitura de uma tabela Delta não garante a ordem das linhas: compara-se o conteúdo ordenado."""
    tabela = DeltaTable(caminho, version=versao).to_pyarrow_table()
    ordenaveis = [c for c in tabela.column_names if not pa.types.is_list(tabela.schema.field(c).type)]
    return tabela.sort_by([(c, "ascending") for c in ordenaveis])


def test_idempotencia_duas_execucoes_iguais(cfg):
    for t in TODAS:
        caminho = str(caminho_tabela(cfg, "gold", t))
        assert DeltaTable(caminho).version() == 1, t
        assert ordenada(caminho, 1).equals(ordenada(caminho, 0)), t


def test_controle_registra_as_execucoes(cfg):
    linhas = DeltaTable(str(caminho_tabela(cfg, "gold", build.CONTROLE))).to_pyarrow_table().to_pylist()
    assert len(linhas) == 2 * len(TODAS)
    assert {l["etapa"] for l in linhas} == {"modelos", "metricas"}
    assert all(l["status"] == "sucesso" and l["versao_fact_sales"] == 0 for l in linhas)


def test_tudo_roda_cada_etapa_num_processo_e_para_no_erro(monkeypatch, capsys):
    chamadas = []

    def falso(comando, cwd):
        chamadas.append(comando)
        return type("R", (), {"returncode": 1})()

    monkeypatch.setattr(build.subprocess, "run", falso)
    monkeypatch.setattr(build, "executar", lambda *a, **k: pytest.fail("tudo não roda no mesmo processo"))
    assert build.main([]) == 1
    assert chamadas == [[build.sys.executable, "-m", "src.gold.build", "--etapa", "modelos"]]
    assert "etapas seguintes não rodaram" in capsys.readouterr().out


def test_etapa_escolhida_roda_no_mesmo_processo(monkeypatch):
    monkeypatch.setattr(build.subprocess, "run", lambda *a, **k: pytest.fail("não deveria abrir processo"))
    monkeypatch.setattr(build, "carregar_config", lambda c: {})
    monkeypatch.setattr(build, "executar", lambda cfg, etapa: 0 if etapa == "metricas" else 1)
    assert build.main(["--etapa", "metricas"]) == 0


def test_sem_silver_termina_com_1(tmp_path, capsys):
    cfg = carregar_config(montar_config(tmp_path))
    assert build.executar(cfg) == 1
    assert "silver não está pronta" in capsys.readouterr().out
    assert not (tmp_path / "lake" / "gold").exists()


def test_espiar_le_as_tabelas_da_gold(pronto):
    config = pronto[0]
    assert espiar.main(["gold/models/churn_score", "contagem", "--config", str(config)]) == 0
    assert espiar.main(["gold/features/churn_features", "contagem", "--config", str(config)]) == 0
    assert espiar.main(["gold/metrics/kpi_filtered", "contagem", "--config", str(config)]) == 0
    assert espiar.main(["gold/_controle_gold", "--config", str(config)]) == 0
    assert espiar.main(["gold/models/nao_existe", "--config", str(config)]) == 2


# ---------------------------------------------------------------- exportação e conferência (3c)

@pytest.fixture(scope="module")
def exportado(pronto) -> Path:
    """A exportação da gold sintética (uma vez por módulo)."""
    config = pronto[0]
    assert export.main(["--config", str(config)]) == 0
    return config


def foto(pasta: Path) -> dict:
    return {p.name: p.read_bytes() for p in sorted(pasta.glob("*.json"))}


def test_compactar_ida_e_volta_feito_a_mao():
    linhas = [{"periodo": "4s", "grupo": "Fiéis", "valor": 1.5}, {"periodo": "4s", "grupo": "Regulares", "valor": None},
              {"periodo": "13s", "grupo": "Fiéis", "valor": 2}]
    dado = export.compactar("teste", linhas, ("periodo", "grupo"))
    assert dado["dimensoes"] == {"periodo": ["4s", "13s"], "grupo": ["Fiéis", "Regulares"]}
    assert dado["linhas"] == [[0, 0, 1.5], [0, 1, None], [1, 0, 2]]
    assert export.expandir(dado) == linhas


def test_exportacao_valida_todos_os_arquivos_e_o_manifest(exportado, cfg):
    pasta = cfg["paths"]["export"]
    nomes = [n for _, n, _ in export.nomes_arquivos(cfg)]
    assert len(nomes) == 53 and set(foto(pasta)) == {*nomes, "manifest.json"}
    assert export.validar(pasta, cfg) == []
    m = json.loads((pasta / "manifest.json").read_text(encoding="utf-8"))
    assert m["versao_contrato"] == "5.2" and [a["nome"] for a in m["arquivos"]] == nomes
    assert m["silver_versoes"] == {t: 0 for t in build.SILVER.values()}
    assert not any(pasta.parent.glob("*.tmp")) and not any(pasta.parent.glob("*.old"))


def test_formato_compacto_ida_e_volta_nos_arquivos(exportado, cfg):
    for a, nome, _ in export.nomes_arquivos(cfg):
        dado = json.loads((cfg["paths"]["export"] / nome).read_text(encoding="utf-8"))
        if a.dimensoes:
            assert export.compactar(dado["grao"], export.expandir(dado), a.dimensoes, dado["colunas"]) == dado, nome


def test_exportacao_sem_metrica_no_codigo_so_renomeia_e_arredonda(exportado, cfg, con):
    """O KPI exportado é o da gold arredondado: nenhuma conta nova na exportação."""
    k = {(l["periodo"], l["subconjunto"], l["departamento"]): l
         for l in export.expandir(json.loads((cfg["paths"]["export"] / "kpis_filtrados.json").read_text(encoding="utf-8")))}
    for periodo, subset, dep, ticket, crescimento in con.execute(
            "SELECT period, subset, department, avg_ticket, avg_ticket_growth FROM kpi_filtered").fetchall():
        assert k[(periodo, subset, dep)]["ticket_medio"] == (None if ticket is None else round(ticket, 2))
        assert k[(periodo, subset, dep)]["ticket_medio_variacao_pct"] == (None if crescimento is None else round(crescimento, 4))


def test_json_invalido_termina_com_1_e_a_pasta_antiga_fica(exportado, cfg, monkeypatch, capsys):
    pasta = cfg["paths"]["export"]
    antes = foto(pasta)
    arquivos = [dataclasses.replace(export.ARQUIVOS[0], grao=""), *export.ARQUIVOS[1:]]   # grao vazio fere o contrato
    monkeypatch.setattr(export, "ARQUIVOS", arquivos)
    assert export.main(["--config", str(exportado)]) == 1
    assert "departamentos.json: grao" in capsys.readouterr().out
    assert foto(pasta) == antes
    assert not any(pasta.parent.glob("*.tmp"))


def test_gold_de_outra_versao_da_silver_nao_exporta(exportado, monkeypatch, capsys):
    monkeypatch.setattr(export, "silver_versoes", lambda cfg: {t: 1 for t in build.SILVER.values()})
    assert export.main(["--config", str(exportado)]) == 1
    assert "rode `python -m src.gold.build`" in capsys.readouterr().out


def test_manifest_registra_as_etapas_do_pipeline(exportado, cfg, monkeypatch):
    pasta = cfg["paths"]["export"]
    assert json.loads((pasta / "manifest.json").read_text(encoding="utf-8"))["pipeline_etapas"] is None   # fora do pipeline
    monkeypatch.setenv("PIPELINE_ETAPAS", "gold,export,reconcile")
    assert export.main(["--config", str(exportado)]) == 0
    m = json.loads((pasta / "manifest.json").read_text(encoding="utf-8"))
    assert m["pipeline_etapas"] == ["gold", "export", "reconcile"] and export.validar(pasta, cfg) == []


def test_igualdade_da_conferencia():
    assert reconcile.igual(7, 7.0) and reconcile.igual(None, None) and reconcile.igual({"a": [1, 2]}, {"a": [1, 2.0]})
    assert not reconcile.igual(True, 1) and not reconcile.igual(0.1 + 0.2, 0.3)
    assert not reconcile.igual({"a": 1, "b": 2}, {"b": 2, "a": 1})   # a ordem das colunas faz parte do contrato


def test_conferencia_acusa_valor_e_ordem_e_aceita_excecao_registrada(exportado, cfg):
    """Publicado = cópia do exportado: tudo igual. Depois um valor e uma ordem estragados no publicado."""
    exp, pub = cfg["paths"]["export"], cfg["paths"]["painel_publicado"]
    shutil.rmtree(pub, ignore_errors=True)
    shutil.copytree(exp, pub)
    cubo = json.loads((exp / "faturamento_tempo_26s.json").read_text(encoding="utf-8"))
    cubo["colunas"] = ["semana_inicio" if c == "inicio" else c for c in cubo["colunas"]]
    cubo["dimensoes"] = {("semana_inicio" if k == "inicio" else k): v for k, v in cubo["dimensoes"].items()}
    (pub / "cubo_faturamento.json").write_text(json.dumps(cubo, ensure_ascii=False), encoding="utf-8")
    r = reconcile.caminho_1(cfg)
    assert all(not x["diferencas"] for x in r) and all(x["bytes_iguais"] in (True, None) for x in r)

    k = json.loads((pub / "kpis_filtrados.json").read_text(encoding="utf-8"))
    col = k["colunas"].index("cestas")
    k["linhas"][0][col] += 1
    (pub / "kpis_filtrados.json").write_text(json.dumps(k, ensure_ascii=False), encoding="utf-8")
    d = json.loads((pub / "lab_desconto.json").read_text(encoding="utf-8"))
    d["linhas"][0], d["linhas"][1] = d["linhas"][1], d["linhas"][0]
    (pub / "lab_desconto.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    r = {x["arquivo"]: x for x in reconcile.caminho_1(cfg)}
    assert [(i, c) for i, c, _, _ in r["kpis_filtrados.json"]["sem_explicacao"]] == [(0, "cestas")]
    assert r["lab_desconto.json"]["iguais"] == 4 and r["lab_desconto.json"]["iguais_pela_chave"] == 6   # só a ordem

    cfg["gold"]["conferencia"]["excecoes"] = [{"arquivo": "kpis_filtrados.json", "coluna": "cestas", "motivo": "teste"}]
    r = {x["arquivo"]: x for x in reconcile.caminho_1(cfg)}
    assert r["kpis_filtrados.json"]["diferencas"] and not r["kpis_filtrados.json"]["sem_explicacao"]


def test_faturamento_tempo_exportado_bate_com_sql_proprio(exportado, cfg):
    c = reconcile.Caminho2(cfg)
    try:
        for p in c.periodos:
            linhas = export.expandir(json.loads((cfg["paths"]["export"] / f"faturamento_tempo_{p}.json").read_text(encoding="utf-8")))
            t = c.faturamento_tempo(p, linhas)
            assert t["iguais"] == t["proprio"] == t["exportado"] > 0, t
    finally:
        c.con.close()


# ---------------------------------------------------------------- blocos de decisão v4.1 (G45, G46)

def _macros() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect()
    c.execute(build.MACROS_SQL.read_text(encoding="utf-8"))
    return c


def _crm(final: list[tuple], teste: list[tuple], capacidades: list[int], segmentos=("Fiéis", "Regulares")) -> dict:
    """Roda o SQL de crm_capacity sobre um caso feito à mão. final = (cliente, probabilidade, faturamento, segmento);
    teste = (cliente, foto, rótulo, nota do modelo, semanas sem comprar, faturamento até a foto)."""
    c = _macros()
    c.register("config_crm_capacity", pa.table({"capacity": pa.array(capacidades, pa.int32())}))
    c.register("config_segment", pa.table({"segment": list(segmentos), "bit": pa.array(range(len(segmentos)), pa.int32())}))
    c.register("churn_score", pa.table({"household_key": [l[0] for l in final], "probability": [l[1] for l in final],
                                        "segment": [l[3] for l in final]}))
    c.register("churn_test_score", pa.table({"household_key": [l[0] for l in teste], "snapshot_week": [l[1] for l in teste],
                                             "label": [l[2] for l in teste], "model_score": [l[3] for l in teste],
                                             "baseline_score": [float(l[4]) for l in teste]}))
    features = [(l[0], 101, "final", math.log1p(l[2])) for l in final] + [(l[0], l[1], "teste", math.log1p(l[5])) for l in teste]
    c.register("churn_features", pa.table({"household_key": [l[0] for l in features], "snapshot_week": [l[1] for l in features],
                                           "role": [l[2] for l in features], "log_value_26w": [l[3] for l in features]}))
    cur = c.execute(build._sql_metrica("crm_capacity"))
    colunas = [d[0] for d in cur.description]
    return {(l[0], l[1], l[2]): dict(zip(colunas, l)) for l in cur.fetchall()}


def test_crm_objetivo_valor_ordena_pela_prioridade_e_o_empate_vai_para_o_menor_cliente():
    # prioridades: cliente 1 = 0,5 × 100 = 50; 2 e 3 = 0,3 × 300 = 90 (empate exato); 4 = 0,1 × 100 = 10
    final = [(3, 0.3, 300.0, "Regulares"), (1, 0.5, 100.0, "Fiéis"), (2, 0.3, 300.0, "Fiéis"), (4, 0.1, 100.0, "Regulares")]
    teste = [(1, 85, 1, 0.5, 1, 100.0), (2, 85, 0, 0.5, 1, 100.0)]
    r = _crm(final, teste, [1, 2, 3])
    # N = 1: o empate vai para o cliente 2 (menor household_key), e não para o 3 nem para o 1 (maior probabilidade)
    assert abs(r[(1, "value", "model")]["pauses_expected"] - 0.3) < 1e-9
    assert abs(r[(1, "value", "model")]["revenue_26s_at_stake"] - 300) < 1e-6
    assert [(m["segment"], m["customers"]) for m in r[(1, "value", "model")]["segment_mix"]] == [("Fiéis", 1), ("Regulares", 0)]
    assert [(m["segment"], m["customers"]) for m in r[(2, "value", "model")]["segment_mix"]] == [("Fiéis", 1), ("Regulares", 1)]
    assert abs(r[(3, "value", "model")]["pauses_expected"] - 1.1) < 1e-9           # o cliente 1 entra depois dos dois


def test_crm_objetivo_pausas_ordena_pela_probabilidade_e_o_empate_vai_para_o_menor_cliente():
    final = [(3, 0.3, 300.0, "Regulares"), (1, 0.5, 100.0, "Fiéis"), (2, 0.3, 300.0, "Fiéis"), (4, 0.1, 100.0, "Regulares")]
    teste = [(1, 85, 1, 0.5, 1, 100.0), (2, 85, 0, 0.5, 1, 100.0)]
    r = _crm(final, teste, [1, 2])
    # N = 1: o cliente 1, de maior probabilidade, mesmo com a menor prioridade entre os três primeiros
    assert abs(r[(1, "pauses", "model")]["pauses_expected"] - 0.5) < 1e-9
    assert abs(r[(1, "pauses", "model")]["revenue_26s_at_stake"] - 100) < 1e-6
    # N = 2: o empate de 0,3 vai para o cliente 2, de Fiéis, e não para o 3, de Regulares
    assert [(m["segment"], m["customers"]) for m in r[(2, "pauses", "model")]["segment_mix"]] == [("Fiéis", 2), ("Regulares", 0)]


def test_crm_regra_simples_desempata_pelo_faturamento_e_e_igual_nos_dois_objetivos():
    final = [(1, 0.5, 100.0, "Fiéis")]
    # foto 85: todos com 3 semanas sem comprar, exceto o 4 (5 semanas). Ordem da regra: 4; depois 2 e 3 (mais faturamento); 1.
    teste = [(1, 85, 1, 0.9, 3, 10.0), (2, 85, 0, 0.1, 3, 50.0), (3, 85, 1, 0.1, 3, 50.0), (4, 85, 1, 0.1, 5, 1.0)]
    r = _crm(final, teste, [1, 2, 3])
    for objetivo in ("pauses", "value"):
        assert r[(1, objetivo, "baseline")]["hist_precision"] == 1.0              # 4 pausou
        assert r[(2, objetivo, "baseline")]["hist_precision"] == 0.5              # 4 pausou, 2 não (2 vem antes do 3 no empate)
        assert abs(r[(3, objetivo, "baseline")]["hist_precision"] - 2 / 3) < 1e-12
        assert r[(1, objetivo, "baseline")]["pauses_expected"] is None
        assert r[(1, objetivo, "baseline")]["revenue_26s_at_stake"] is None
        assert r[(1, objetivo, "baseline")]["segment_mix"] is None
    for n in (1, 2, 3):
        a, b = r[(n, "pauses", "baseline")], r[(n, "value", "baseline")]
        assert {k: v for k, v in a.items() if k != "objective"} == {k: v for k, v in b.items() if k != "objective"}


def test_crm_precisao_e_recall_a_mao_media_das_duas_fotos():
    final = [(1, 0.5, 100.0, "Fiéis")]
    teste = [
        # foto 85: notas 0,9 (cliente 1, pausou), 0,4 (2, não), 0,1 (3, pausou). 2 pausas reais.
        (1, 85, 1, 0.9, 1, 100.0), (2, 85, 0, 0.4, 2, 100.0), (3, 85, 1, 0.1, 3, 100.0),
        # foto 93: notas 0,8 (1, não), 0,5 (2, pausou), 0,2 (3, não). 1 pausa real.
        (1, 93, 0, 0.8, 3, 100.0), (2, 93, 1, 0.5, 1, 100.0), (3, 93, 0, 0.2, 2, 100.0),
    ]
    r = _crm(final, teste, [1, 2])
    # O faturamento é igual para todos, então as duas ordens do modelo coincidem.
    for objetivo in ("pauses", "value"):
        # N = 1: foto 85 acerta 1 de 1 (precisão 1, recall 1/2); foto 93 acerta 0 de 1 (0 e 0)
        assert abs(r[(1, objetivo, "model")]["hist_precision"] - (1 + 0) / 2) < 1e-12
        assert abs(r[(1, objetivo, "model")]["hist_pauses_caught_share"] - (1 / 2 + 0) / 2) < 1e-12
        # N = 2: foto 85 acerta 1 de 2 (1/2 e 1/2); foto 93 acerta 1 de 2 (1/2 e 1)
        assert abs(r[(2, objetivo, "model")]["hist_precision"] - 0.5) < 1e-12
        assert abs(r[(2, objetivo, "model")]["hist_pauses_caught_share"] - (1 / 2 + 1) / 2) < 1e-12


def test_crm_valor_capturado_a_mao_nos_dois_objetivos_e_zero_quando_nao_acerta():
    final = [(1, 0.5, 100.0, "Fiéis")]
    teste = [
        # foto 85: pausaram o 1 (US$ 10) e o 3 (US$ 300); valor real de US$ 310. Prioridades: 9, 50 e 30.
        (1, 85, 1, 0.9, 1, 10.0), (2, 85, 0, 0.5, 2, 100.0), (3, 85, 1, 0.1, 3, 300.0),
        # foto 93: pausou o 1 (US$ 100). Prioridades: 90 e 10.
        (1, 93, 1, 0.9, 1, 100.0), (2, 93, 0, 0.1, 2, 100.0),
    ]
    r = _crm(final, teste, [1, 2])
    def confere(n, objetivo, metodo, valor, fracao):
        linha = r[(n, objetivo, metodo)]
        assert abs(linha["hist_value_caught"] - valor) < 1e-6, (n, objetivo, metodo)
        assert abs(linha["hist_value_caught_share"] - fracao) < 1e-9, (n, objetivo, metodo)
    # pela probabilidade, N = 1: o cliente 1 nas duas fotos
    confere(1, "pauses", "model", (10 + 100) / 2, (10 / 310 + 1) / 2)
    # pela prioridade, N = 1: foto 85 pega o 2, que não pausou (zero, não nulo); foto 93 pega o 1
    confere(1, "value", "model", (0 + 100) / 2, (0 + 1) / 2)
    # pela prioridade, N = 2: foto 85 pega o 2 e o 3; foto 93 pega os dois
    confere(2, "value", "model", (300 + 100) / 2, (300 / 310 + 1) / 2)
    # regra simples, N = 1: foto 85 pega o 3; foto 93 pega o 2, que não pausou. Igual nos dois objetivos.
    for objetivo in ("pauses", "value"):
        confere(1, objetivo, "baseline", (300 + 0) / 2, (300 / 310 + 0) / 2)


def test_crm_calibracao_no_teste_a_mao_por_objetivo_e_nula_na_regra_simples():
    final = [(1, 0.5, 100.0, "Fiéis")]
    teste = [
        # foto 85: notas 0,9 (pausou, US$ 10), 0,5 (não, US$ 100), 0,1 (pausou, US$ 300). Prioridades: 9, 50 e 30.
        (1, 85, 1, 0.9, 1, 10.0), (2, 85, 0, 0.5, 2, 100.0), (3, 85, 1, 0.1, 3, 300.0),
        # foto 93: notas 0,8 (pausou, US$ 100), 0,2 (não, US$ 100). Prioridades: 80 e 20.
        (1, 93, 1, 0.8, 1, 100.0), (2, 93, 0, 0.2, 2, 100.0),
    ]
    r = _crm(final, teste, [1, 2])
    def confere(n, objetivo, esperadas, reais):
        linha = r[(n, objetivo, "model")]
        assert abs(linha["hist_pauses_expected"] - esperadas) < 1e-9, (n, objetivo)
        assert abs(linha["hist_pauses_actual"] - reais) < 1e-9, (n, objetivo)
    # pela probabilidade, N = 1: 0,9 (pausou) e 0,8 (pausou)
    confere(1, "pauses", (0.9 + 0.8) / 2, (1 + 1) / 2)
    # pela prioridade, N = 1: foto 85 pega a nota 0,5 (não pausou); foto 93 pega a nota 0,8 (pausou)
    confere(1, "value", (0.5 + 0.8) / 2, (0 + 1) / 2)
    # N = 2: 0,9 + 0,5 (1 pausa) e 0,8 + 0,2 (1 pausa); pela prioridade, 0,5 + 0,1 (1 pausa) e 0,8 + 0,2 (1 pausa)
    confere(2, "pauses", (1.4 + 1.0) / 2, (1 + 1) / 2)
    confere(2, "value", (0.6 + 1.0) / 2, (1 + 1) / 2)
    for n in (1, 2):
        for objetivo in ("pauses", "value"):
            assert r[(n, objetivo, "baseline")]["hist_pauses_expected"] is None
            assert r[(n, objetivo, "baseline")]["hist_pauses_actual"] is None


def test_crm_no_teste_usa_o_faturamento_ate_a_foto_e_nao_o_de_hoje():
    # hoje o cliente 2 vale muito mais, mas na foto 85 quem valia mais era o 1: a ordem do teste não olha o futuro
    final = [(1, 0.5, 1.0, "Fiéis"), (2, 0.5, 1000.0, "Fiéis")]
    teste = [(1, 85, 1, 0.5, 1, 500.0), (2, 85, 0, 0.5, 1, 5.0)]
    assert _crm(final, teste, [1])[(1, "value", "model")]["hist_precision"] == 1.0


def test_crm_capacidade_maior_que_a_populacao_aciona_quem_existe():
    final = [(1, 0.2, 100.0, "Fiéis"), (2, 0.3, 100.0, "Fiéis")]
    teste = [(1, 85, 1, 0.5, 1, 100.0), (2, 85, 0, 0.1, 1, 100.0)]
    r = _crm(final, teste, [10])
    for objetivo in ("pauses", "value"):
        linha = r[(10, objetivo, "model")]
        assert abs(linha["pauses_expected"] - 0.5) < 1e-9
        assert linha["hist_precision"] == 0.5 and linha["hist_pauses_caught_share"] == 1.0
        assert abs(linha["hist_value_caught"] - 100) < 1e-6 and abs(linha["hist_value_caught_share"] - 1) < 1e-9


def test_crm_na_gold_sintetica_grao_e_mix(cfg, con):
    registrar_delta(con, "crm_capacity", caminho_tabela(cfg, "gold", "metrics/crm_capacity"))
    capacidades = cfg["gold"]["crm"]["capacidades"]
    assert capacidades == [25, 50, 100, 150, 200, 300]
    linhas = con.execute("SELECT capacity, objective, method, segment_mix FROM crm_capacity").fetchall()
    assert {l[:3] for l in linhas} == {(n, o, m) for n in capacidades for o in ("pauses", "value") for m in ("model", "baseline")}
    assert len(linhas) == 24
    populacao = um(con, "SELECT count(*) FROM churn_score")[0]
    for n, _, metodo, mix in linhas:
        if metodo == "model":
            assert sum(m["customers"] for m in mix) == min(n, populacao)


def test_macro_do_quadrante_nos_4_cantos_e_na_linha_do_corte():
    c = _macros()
    casos = {(0.1, 0.5, 0.9, 0.5): "invest", (0.9, 0.5, 0.9, 0.5): "keep", (0.9, 0.5, 0.1, 0.5): "defend", (0.1, 0.5, 0.1, 0.5): "review",
             # igual ao corte conta como "acima"
             (0.5, 0.5, 0.9, 0.5): "keep", (0.5, 0.5, 0.1, 0.5): "defend", (0.1, 0.5, 0.5, 0.5): "invest", (0.5, 0.5, 0.5, 0.5): "keep"}
    for argumentos, esperado in casos.items():
        assert c.execute(f"SELECT quadrant_of{argumentos}").fetchall()[0][0] == esperado, argumentos
    assert abs(c.execute("SELECT gap_value(1000, 0.02, 0.05)").fetchall()[0][0] - -30) < 1e-9


def _quadrante(linhas: list[tuple]) -> dict:
    """Roda o SQL de department_quadrant num caso à mão. linhas = (período, subconjunto, departamento, share, growth,
    ano anterior, amostra pequena no subconjunto, amostra pequena no período)."""
    c = _macros()
    c.execute("SET VARIABLE periodo_base = 'base'")
    c.register("department_segment", pa.table({
        "period": [l[0] for l in linhas], "subset": [l[1] for l in linhas], "subset_mask": pa.array([0] * len(linhas), pa.int64()),
        "department": [l[2] for l in linhas], "share": [l[3] for l in linhas], "growth": pa.array([l[4] for l in linhas], pa.float64()),
        "revenue_prior_year": [l[5] for l in linhas], "small_sample": [l[6] for l in linhas]}))
    perfil = [l for l in linhas if l[2] != "todos"]
    c.register("department_profile", pa.table({"period": [l[0] for l in perfil], "department": [l[2] for l in perfil],
                                               "small_sample": [l[7] for l in perfil]}))
    cur = c.execute(build._sql_metrica("department_quadrant"))
    colunas = [d[0] for d in cur.description]
    return {(l[0], l[1], l[3]): dict(zip(colunas, l)) for l in cur.fetchall()}


def test_quadrante_cortes_gap_e_destaques():
    def d(nome, share, growth, ano=1000.0, pequena=False):
        return ("26s", "todos", nome, share, growth, ano, pequena, pequena)
    r = _quadrante([
        ("26s", "todos", "todos", 1.0, 0.05, 1.0, False, False),
        d("A", 0.40, 0.01, 1000.0), d("B", 0.30, 0.02, 3000.0), d("C", 0.20, -0.05, 100.0), d("D", 0.05, 0.10), d("E", 0.04, 0.0),
        d("F", 0.01, 0.50, pequena=True),
    ])
    assert "F" not in {k[2] for k in r}                                          # amostra pequena fica fora
    assert {v["share_cut"] for v in r.values()} == {0.20}                        # mediana dos 5 válidos, sem o F
    assert {v["growth_cut"] for v in r.values()} == {0.05}                       # o total do recorte, não zero
    assert {k[2]: v["quadrant"] for k, v in r.items()} == {"A": "defend", "B": "defend", "C": "defend", "D": "invest", "E": "review"}
    assert abs(r[("26s", "todos", "B")]["gap_value"] - 3000 * (0.02 - 0.05)) < 1e-9
    # os 3 de defend, do gap mais negativo para o menos: B (−90), A (−40), C (−10); ninguém mais tem rank
    assert {k[2]: v["highlight_rank"] for k, v in r.items()} == {"A": 2, "B": 1, "C": 3, "D": None, "E": None}


def test_quadrante_so_3_destaques_e_empate_pelo_departamento():
    linhas = [("26s", "todos", "todos", 1.0, 0.5, 1.0, False, False)]
    linhas += [("26s", "todos", n, 0.2, 0.0, 100.0, False, False) for n in "DCBA"]
    r = _quadrante(linhas)
    assert {k[2]: v["highlight_rank"] for k, v in r.items()} == {"A": 1, "B": 2, "C": 3, "D": None}


def test_quadrante_base_inteira_e_crescimento_nulo_ficam_fora():
    r = _quadrante([
        ("base", "todos", "todos", 1.0, None, 0.0, False, False), ("base", "todos", "A", 0.9, None, 0.0, False, False),
        ("26s", "todos", "todos", 1.0, 0.0, 1.0, False, False), ("26s", "todos", "A", 0.9, 0.1, 1.0, False, False),
        ("26s", "todos", "B", 0.1, None, 0.0, False, False),
    ])
    assert list(r) == [("26s", "todos", "A")]


def test_quadrante_na_gold_sintetica_share_e_base_ausente(cfg, con):
    registrar_delta(con, "department_quadrant", caminho_tabela(cfg, "gold", "metrics/department_quadrant"))
    assert {r[0] for r in con.execute("SELECT DISTINCT period FROM department_quadrant").fetchall()} <= {"4s", "13s", "26s"}
    # soma de share = 1 entre os válidos e os fora do quadrante
    fora = con.execute("""
        SELECT s.period, s.subset, sum(s.share) FROM department_segment s
        WHERE s.department <> 'todos' AND s.period <> 'base' GROUP BY 1, 2 HAVING abs(sum(s.share) - 1) > 1e-9""").fetchall()
    assert fora == []
    assert um(con, """SELECT count(*) FROM (SELECT period, subset, department FROM department_quadrant GROUP BY ALL HAVING count(*) > 1)""")[0] == 0
    assert um(con, "SELECT count(*) FROM department_quadrant WHERE highlight_rank IS NOT NULL AND quadrant <> 'defend'")[0] == 0


def test_contrato_5_1_arquivos_novos_e_base_ausente(exportado, cfg):
    pasta = cfg["paths"]["export"]
    nomes = {n for _, n, _ in export.nomes_arquivos(cfg)}
    assert {"acionamento_crm.json", "departamentos_quadrante_4s.json", "departamentos_quadrante_13s.json",
            "departamentos_quadrante_26s.json"} <= nomes
    assert "departamentos_quadrante_base.json" not in nomes
    assert "acionamento_crm" in {a.base for a in export.ARQUIVOS if a.carga == "abertura"}
    linhas = json.loads((pasta / "acionamento_crm.json").read_text(encoding="utf-8"))["linhas"]
    assert list(linhas[0]) == ["capacidade", "objetivo", "metodo", "pausas_esperadas", "faturamento_26s_em_jogo", "mix_segmentos",
                               "precisao_historica", "pausas_capturadas_historica", "valor_capturado_historico",
                               "fracao_valor_capturado_historica", "pausas_esperadas_historicas", "pausas_reais_historicas"]
    assert len(linhas) == 24
    assert [(l["capacidade"], l["objetivo"], l["metodo"]) for l in linhas[:4]] == [
        (25, "pausas", "modelo"), (25, "pausas", "regra_simples"), (25, "valor", "modelo"), (25, "valor", "regra_simples")]
    assert list(linhas[0]["mix_segmentos"]) == cfg["gold"]["metricas"]["segmentos"]
    assert linhas[1]["mix_segmentos"] is None and linhas[1]["pausas_esperadas"] is None
    assert linhas[0]["pausas_esperadas_historicas"] is not None and linhas[0]["pausas_reais_historicas"] is not None
    assert linhas[1]["pausas_esperadas_historicas"] is None and linhas[1]["pausas_reais_historicas"] is None


def test_contrato_5_1_recusa_outra_versao_e_arquivo_da_base(exportado, cfg, tmp_path):
    pasta = tmp_path / "copia"
    shutil.copytree(cfg["paths"]["export"], pasta)
    (pasta / "departamentos_quadrante_base.json").write_text('{"grao":"x","linhas":[]}', encoding="utf-8")
    assert "departamentos_quadrante_base.json: arquivo fora do contrato" in export.validar(pasta, cfg)
    (pasta / "departamentos_quadrante_base.json").unlink()
    m = json.loads((pasta / "manifest.json").read_text(encoding="utf-8"))
    m["versao_contrato"] = "5.0"
    (pasta / "manifest.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    assert any(e.startswith("manifest.json: versao_contrato") for e in export.validar(pasta, cfg))


def test_conferencia_dos_blocos_por_sql_proprio(exportado, cfg):
    c = reconcile.Caminho2(cfg)
    pasta = cfg["paths"]["export"]
    try:
        crm = export.expandir(json.loads((pasta / "acionamento_crm.json").read_text(encoding="utf-8")))
        checks = c.crm(crm)
        assert checks and all(x["ok"] for x in checks), [x for x in checks if not x["ok"]]
        # um valor estragado é acusado, em cada métrica dos objetivos
        for coluna, estragado in (("precisao_historica", 1.0), ("valor_capturado_historico", 1e9), ("fracao_valor_capturado_historica", 1.0),
                                  ("pausas_esperadas_historicas", 1e9), ("pausas_reais_historicas", 1e9)):
            original = crm[2][coluna]
            crm[2][coluna] = estragado if original != estragado else 0.0
            assert not all(x["ok"] for x in c.crm(crm)), coluna
            crm[2][coluna] = original
        # na regra simples, a calibração tem de ser nula: um valor ali também é acusado
        crm[1]["pausas_reais_historicas"] = 1.0
        assert not all(x["ok"] for x in c.crm(crm))
        for p in ("4s", "13s", "26s"):
            q = c.quadrante(p, export.expandir(json.loads((pasta / f"departamentos_quadrante_{p}.json").read_text(encoding="utf-8"))))
            assert q["iguais"] == q["proprio"] == q["exportado"] and q["soma_share_ok"], q
    finally:
        c.con.close()


def test_pausas_com_a_populacao_inteira_somam_todas_as_probabilidades(exportado, cfg, con):
    n, pausas = reconcile.pausas_populacao_inteira(cfg)
    total, quantos = um(con, "SELECT sum(probability), count(*) FROM churn_score")
    assert n == quantos and set(pausas) == {"pauses", "value"}
    assert all(abs(v - total) < 1e-9 for v in pausas.values())


# ---------------------------------------------------------------- bloco de vazamento de cesta, v5 (G51-G54)

GAP_SQL = ["_gap_candidate", "_gap_customer_sub", "_gap_customer", "_gap_seasonal", "_gap_directed", "_gap_check", "_gap_customer_pair",
           "_gap_pair", "basket_gap_pairs", "basket_gap_customers", "_gap_hist_unit", "basket_gap_capacity"]


def _vazamento(itens: list[tuple], segmento: dict | None = None, campanhas=(1, 2), min_cestas=3, min_clientes=1,
               min_lift=0.0, tirar_da_rede=None, grupos: dict | None = None, excluir=(), limite_sazonal=None,
               max_por_b=None) -> duckdb.DuckDBPyConnection:
    """Roda os SQL do vazamento sobre um caso feito à mão. itens = (cliente, cesta, semana, subcategoria, faturamento),
    todos no departamento D. Foto atual 101 (semanas 76–101); foto histórica 85 (60–85), adoção em 86–101.
    Todo par com pelo menos 1 cesta entra; a rede (_network_pair) é a própria regra na foto atual, menos `tirar_da_rede`."""
    from decimal import Decimal
    c = _macros()
    c.register("_item", pa.table({
        "household_key": pa.array([i[0] for i in itens], pa.int64()), "basket_id": pa.array([i[1] for i in itens], pa.int64()),
        "week_no": pa.array([i[2] for i in itens], pa.int32()), "department": ["D"] * len(itens),
        "commodity_desc": [i[3] for i in itens],
        "revenue": pa.array([Decimal(str(i[4])) for i in itens], pa.decimal128(18, 4))}))
    c.execute("CREATE TABLE basket AS SELECT basket_id, any_value(household_key) AS household_key, "
              "any_value(week_no) AS week_no FROM _item GROUP BY basket_id")
    clientes = sorted({i[0] for i in itens})
    segmento = segmento or {}
    c.register("customer_group", pa.table({"household_key": pa.array(clientes, pa.int64()),
                                           "segment": [segmento.get(k, "Fiéis") for k in clientes]}))
    c.register("config_segment", pa.table({"segment": ["Fiéis", "Regulares"], "bit": pa.array([0, 1], pa.int32())}))
    build.configurar_vazamento(c, {"janela_semanas": 26, "janela_fim": 101, "foto_historica": 85, "teste_fim": 101,
                                   "campanhas": list(campanhas), "grupos_condicao": grupos or {}, "excluir_como_b": list(excluir),
                                   "sazonalidade": {"semanas": 52, "top_semanas": 4, "limite": limite_sazonal},
                                   "max_pares_por_b": max_por_b})
    c.execute("CREATE TABLE analysis_window AS SELECT 101 AS week_end_current")
    c.execute("CREATE TABLE dim_period AS SELECT '26s' AS period, 76 AS week_start, 101 AS week_end")
    for nome, valor, tipo in (("rede_nos", 100, "INTEGER"), ("par_cestas", 1, "INTEGER"), ("periodo_segmento", "26s", "VARCHAR"),
                              ("vaz_janela_fim", 101, "INTEGER"), ("vaz_janela_semanas", 26, "INTEGER"),
                              ("vaz_foto_historica", 85, "INTEGER"), ("vaz_min_cestas_a", min_cestas, "INTEGER"),
                              ("vaz_min_clientes_a", min_clientes, "INTEGER"), ("vaz_min_lift_clientes", min_lift, "DOUBLE")):
        c.execute(f"SET VARIABLE {nome} = ?::{tipo}", [valor])
    for nome in GAP_SQL:
        if nome == "_gap_check":
            problemas = c.execute(build._sql_metrica(nome)).fetchall()
            assert problemas == [] or tirar_da_rede, problemas
            c.execute(f"CREATE TABLE _gap_check AS {build._sql_metrica(nome)}")
            continue
        c.execute(f"CREATE TABLE {nome} AS {build._sql_metrica(nome)}")
        if nome == "_gap_candidate":   # a rede da foto atual = a regra (o build confere a igualdade nos dados reais)
            c.execute("""CREATE TABLE network_node AS
                SELECT (row_number() OVER (ORDER BY subcategory) - 1)::INTEGER AS node, 'D' AS department, subcategory
                FROM (SELECT subcategory_a AS subcategory FROM _gap_candidate WHERE photo = 101
                      UNION SELECT subcategory_b FROM _gap_candidate WHERE photo = 101)""")
            c.execute("""CREATE TABLE _network_pair AS
                SELECT '26s' AS period, 'todos' AS subset, least(a.node, b.node) AS node_a, greatest(a.node, b.node) AS node_b,
                       false AS small_sample
                FROM _gap_candidate g JOIN network_node a ON a.subcategory = g.subcategory_a
                JOIN network_node b ON b.subcategory = g.subcategory_b
                WHERE g.photo = 101 AND NOT (least(g.subcategory_a, g.subcategory_b) = least($1, $2)
                                             AND greatest(g.subcategory_a, g.subcategory_b) = greatest($1, $2))""",
                      list(tirar_da_rede or ("-", "-")))
    return c


def _par(c, a: str, b: str, segmento: str = "todos") -> dict:
    cur = c.execute("SELECT * FROM basket_gap_pairs WHERE subcategory_a = ? AND subcategory_b = ? AND segment = ?", [a, b, segmento])
    colunas = [d[0] for d in cur.description]
    linhas = cur.fetchall()
    assert len(linhas) == 1, (a, b, segmento, linhas)
    return dict(zip(colunas, linhas[0]))


def _cestas(cliente: int, sub: str, n: int, semana: int = 90, valor: float = 1.0, primeira: int = 0) -> list[tuple]:
    """n cestas do cliente, cada uma só com a subcategoria `sub` (ids de cesta únicos por cliente e subcategoria)."""
    base = cliente * 1000 + {"A": 0, "B": 100, "C": 200}[sub] + primeira
    return [(cliente, base + k, semana, sub, valor) for k in range(n)]


def test_vazamento_cliente_com_2_cestas_de_a_nao_conta():
    itens = (_cestas(1, "A", 3) + _cestas(2, "A", 2)          # 1 compra A (3 cestas); 2 tem só 2 cestas de A
             + [(3, 3001, 90, "A", 1.0), (3, 3001, 90, "B", 5.0)])   # 3 leva A e B na mesma cesta (o par existe)
    c = _vazamento(itens)
    p = _par(c, "A", "B")
    assert (p["customers_a"], p["customers_a_with_b"], p["customers_without_b"]) == (1, 0, 1)
    # com mínimo de 2 cestas, o cliente 2 passa a contar
    p = _par(_vazamento(itens, min_cestas=2), "A", "B")
    assert (p["customers_a"], p["customers_without_b"]) == (2, 2)
    assert {k for (k,) in c.execute("SELECT household_key FROM basket_gap_customers WHERE subcategory_a = 'A' AND subcategory_b = 'B'").fetchall()} == {1}


def test_vazamento_lift_no_nivel_do_cliente_feito_a_mao():
    # 5 clientes com compra na janela: 1 e 2 compram A (3 cestas); 1 leva B. 3 compra só B; 4 e 5 só C.
    itens = (_cestas(1, "A", 3) + [(1, 1500, 90, "A", 1.0), (1, 1500, 90, "B", 10.0)] + _cestas(2, "A", 3)
             + _cestas(3, "B", 1) + _cestas(4, "C", 1) + _cestas(5, "C", 1))
    p = _par(_vazamento(itens), "A", "B")
    assert p["customers_with_purchase_window"] == 5 and p["customers_b"] == 2
    assert p["adoption_b_given_a"] == 0.5 and abs(p["adoption_b_overall"] - 0.4) < 1e-12
    assert abs(p["lift_customers"] - 0.5 / 0.4) < 1e-12                      # 1,25
    assert p["eligible"] and p["rank"] is not None
    # lift mínimo 1,5: o par sai dos elegíveis e perde o rank
    p = _par(_vazamento(itens, min_lift=1.5), "A", "B")
    assert not p["eligible"] and p["rank"] is None
    # mínimo de compradores de A acima de 2: também sai
    assert not _par(_vazamento(itens, min_clientes=3), "A", "B")["eligible"]


def test_vazamento_mediana_do_gasto_em_b_com_numero_impar_e_par():
    from decimal import Decimal
    def caso(gastos):
        itens = []
        for k, g in enumerate(gastos, start=1):
            itens += _cestas(k, "A", 3) + [(k, k * 1000, 90, "B", g)]       # B na mesma cesta de um A
        itens += _cestas(99, "A", 3)                                         # um comprador de A sem B
        return _par(_vazamento(itens), "A", "B")
    p = caso([10, 30, 20])                                                   # ímpar: o do meio
    assert p["typical_spend_b"] == Decimal("20") and p["customers_without_b"] == 1
    assert p["potential_value"] == Decimal("20")
    p = caso([10, 40, 30, 20.5])                                             # par: média dos dois do meio
    assert p["typical_spend_b"] == Decimal("25.25")
    assert p["potential_value"] == Decimal("25.25")


def test_vazamento_clientes_unicos_sem_dupla_contagem_e_valor_total():
    # O cliente 1 compra A e não leva nem B nem C: está nos dois pares, mas conta uma vez só.
    # O cliente 2 leva A, B e C (dá o gasto típico); o 3 só tem A e B (sem C).
    itens = (_cestas(1, "A", 3) + _cestas(2, "A", 3)
             + [(2, 2500, 90, "A", 1.0), (2, 2500, 90, "B", 8.0), (2, 2500, 90, "C", 4.0)]
             + _cestas(3, "A", 3) + [(3, 3500, 90, "A", 1.0), (3, 3500, 90, "B", 8.0)])
    c = _vazamento(itens, campanhas=(1, 2))
    ab, ac = _par(c, "A", "B"), _par(c, "A", "C")
    assert (ab["customers_without_b"], ac["customers_without_b"]) == (1, 2)
    assert (ab["potential_value"], ac["potential_value"]) == (8, 8)       # 1 × 8 e 2 × 4
    linhas = {(n, s): (u, total, pares) for n, s, u, total, pares in c.execute(
        "SELECT campaigns, segment, unique_customers, potential_value_total, pairs_n FROM basket_gap_capacity").fetchall()}
    # 2 campanhas: A→B e A→C (B→A, C→A etc. não têm comprador de B ou C sem A com 3 cestas). Clientes sem B ou sem C: 1 e 3.
    assert linhas[(2, "todos")] == (2, 16, 2)
    soma = ab["customers_without_b"] + ac["customers_without_b"]
    assert linhas[(2, "todos")][0] < soma                                  # 2 < 3: o cliente 1 não conta duas vezes
    assert linhas[(1, "todos")][2] == 1


def test_vazamento_segmentos_somam_o_todos_e_teste_so_no_todos():
    itens = (_cestas(1, "A", 3) + _cestas(2, "A", 3) + [(2, 2500, 90, "A", 1.0), (2, 2500, 90, "B", 8.0)]
             + _cestas(3, "A", 3) + _cestas(4, "B", 1))
    c = _vazamento(itens, segmento={1: "Fiéis", 2: "Regulares", 3: "Sem segmento"})
    # o cliente 3, sem segmento, entra só no 'todos'; na foto atual ele não está nos 4 segmentos
    t, f, r = _par(c, "A", "B"), _par(c, "A", "B", "Fiéis"), _par(c, "A", "B", "Regulares")
    assert t["customers_a"] == 3 and f["customers_a"] + r["customers_a"] == 2
    hist = c.execute("""SELECT segment, hist_adoption_flagged, hist_adoption_others_raw, hist_adoption_others_adjusted
                        FROM basket_gap_capacity WHERE segment <> 'todos'""").fetchall()
    assert hist and all(h[1:] == (None, None, None) for h in hist)


def _caso_historico(depois: list[tuple]) -> list[tuple]:
    """Foto 85 (semanas 60–85): f1 e f2 compram A (3 cestas) e não B; b1 compra A e B; o1, o2 (1 cesta de C) e o3, o4
    (3 cestas de C) não compram nem A nem B. Quartis de cestas: {1, 1, 3, 3, 3, 3, 3} -> cortes 2, 3, 3; 1 cesta = 1º
    quartil, 3 cestas = 2º. Um cliente na foto atual (z) mantém o par A-B na rede de hoje."""
    f1, f2, b1, o1, o2, o3, o4, z = 11, 12, 13, 21, 22, 23, 24, 31
    itens = (_cestas(f1, "A", 3, semana=70) + _cestas(f2, "A", 3, semana=70)
             + _cestas(b1, "A", 2, semana=70) + [(b1, 13999, 70, "A", 1.0), (b1, 13999, 70, "B", 6.0)]
             + _cestas(o1, "C", 1, semana=70) + _cestas(o2, "C", 1, semana=70)
             + _cestas(o3, "C", 3, semana=70) + _cestas(o4, "C", 3, semana=70)
             + _cestas(z, "A", 2, semana=95) + [(z, 31999, 95, "A", 1.0), (z, 31999, 95, "B", 6.0)])
    return itens + depois


def test_vazamento_teste_historico_bruta_e_ajustada_diferem_feito_a_mao():
    # depois da foto: f1 compra B (sinalizados: 1 de 2); o1 e o2 compram B (demais: 2 de 4), o3 e o4 não.
    depois = [(11, 11900, 90, "B", 5.0), (21, 21900, 90, "B", 5.0), (22, 22900, 90, "B", 5.0)]
    c = _vazamento(_caso_historico(depois), campanhas=(1,))
    linha = c.execute("""SELECT hist_flagged, hist_others, hist_adoption_flagged, hist_adoption_others_raw,
                                hist_adoption_others_adjusted FROM basket_gap_capacity WHERE segment = 'todos'""").fetchall()
    # O par da foto 85 com maior valor é A→B (o único com comprador de B). 2 sinalizados e 4 demais (cliente × par).
    assert linha == [(2, 4, 0.5, 0.5, 0.0)]
    # bruta 0,5: 2 de 4 demais adotaram. Ajustada 0: os sinalizados estão todos no 2º quartil, onde nenhum dos demais
    # (o3, o4) adotou; os que adotaram (o1, o2) são do 1º quartil e pesam zero.


def test_vazamento_teste_historico_nao_usa_dado_posterior_a_foto():
    depois = [(11, 11900, 90, "B", 5.0)]
    base = _vazamento(_caso_historico(depois), campanhas=(1,))
    # Depois da foto, o2 passa a comprar muito A e f2 vira grande comprador de C: nada disso muda quem foi sinalizado,
    # os pares escolhidos, os quartis nem os demais; só a adoção de B depois da foto conta.
    extra = _cestas(22, "A", 5, semana=88) + _cestas(12, "C", 6, semana=88)
    outro = _vazamento(_caso_historico(depois + extra), campanhas=(1,))
    sql = """SELECT hist_pairs, hist_flagged, hist_others, hist_adoption_flagged, hist_adoption_others_raw,
                    hist_adoption_others_adjusted FROM basket_gap_capacity WHERE segment = 'todos'"""
    assert base.execute(sql).fetchall() == outro.execute(sql).fetchall()
    assert base.execute("SELECT count(*) FROM _gap_customer WHERE photo = 85").fetchall() == \
           outro.execute("SELECT count(*) FROM _gap_customer WHERE photo = 85").fetchall()


def test_vazamento_regra_que_nao_reproduz_a_rede_para_a_gold():
    itens = _cestas(1, "A", 3) + [(2, 2001, 90, "A", 1.0), (2, 2001, 90, "B", 5.0)]
    c = _vazamento(itens, tirar_da_rede=("A", "B"))
    problemas = [p for (p,) in c.execute("SELECT * FROM _gap_check").fetchall()]
    assert any("regra refeita que não está na rede" in p for p in problemas), problemas


def test_vazamento_macros_feitas_a_mao():
    c = _macros()
    casos = {"adoption_rate(1, 4)": 0.25, "adoption_rate(1, 0)": None, "lift_customers(0.5, 0.25)": 2.0,
             "lift_customers(0.5, 0)": None, "median_middle(2, 3)": 2.5, "potential_value(3, 2.5)": 7.5,
             "standardized_rate(1.5, 3)": 0.5}
    for expressao, esperado in casos.items():
        valor = c.execute(f"SELECT {expressao}").fetchall()[0][0]
        assert (valor is None) if esperado is None else abs(float(valor) - esperado) < 1e-12, expressao
    assert [c.execute(f"SELECT is_median_position({p}, {n})").fetchall()[0][0] for n, p in ((3, 2), (3, 1), (4, 2), (4, 3), (4, 1))] \
        == [True, False, True, True, False]


def test_vazamento_na_gold_sintetica(cfg, con):
    v = cfg["gold"]["vazamento"]
    linhas = con.execute("SELECT campaigns, segment FROM basket_gap_capacity").fetchall()
    assert {n for n, _ in linhas} == set(v["campanhas"]) and {s for _, s in linhas} >= {"todos"}
    assert um(con, "SELECT count(*) FROM basket_gap_pairs WHERE customers_a <> customers_a_with_b + customers_without_b")[0] == 0
    assert um(con, f"SELECT count(*) FROM basket_gap_pairs WHERE eligible AND lift_customers < {v['min_lift_clientes']}")[0] == 0
    assert um(con, "SELECT count(*) FROM basket_gap_pairs WHERE eligible")[0] > 0
    assert um(con, "SELECT count(*) FROM basket_gap_capacity WHERE segment <> 'todos' AND hist_adoption_flagged IS NOT NULL")[0] == 0


def test_contrato_5_2_arquivos_novos_e_manifest(exportado, cfg, tmp_path):
    pasta = cfg["paths"]["export"]
    nomes = [n for _, n, _ in export.nomes_arquivos(cfg)]
    assert {"vazamento_cesta.json", "vazamento_campanhas.json"} <= set(nomes)
    assert {a.carga for a in export.ARQUIVOS if a.base.startswith("vazamento")} == {"produtos"}
    cesta = json.loads((pasta / "vazamento_cesta.json").read_text(encoding="utf-8"))["linhas"]
    assert list(cesta[0]) == ["subcategoria_a", "subcategoria_b", "departamento_a", "departamento_b", "clientes_a", "clientes_sem_b",
                              "adocao_b_dado_a", "adocao_b_geral", "lift_clientes", "gasto_b_tipico", "valor_potencial", "rank",
                              "ordem_campanha", "segmento"]
    assert cesta[0]["segmento"] == "todos" and cesta[0]["rank"] == 1
    maior = max(cfg["gold"]["vazamento"]["campanhas"])
    assert all(l["rank"] <= cfg["gold"]["vazamento"]["exportar_top"] or (l["ordem_campanha"] or 99) <= maior for l in cesta)
    camp = json.loads((pasta / "vazamento_campanhas.json").read_text(encoding="utf-8"))["linhas"]
    assert list(camp[0]) == ["campanhas", "segmento", "pares", "clientes_unicos", "valor_potencial_total", "hist_adocao_sinalizados",
                             "hist_adocao_demais_bruta", "hist_adocao_demais_ajustada", "hist_diferenca_pp", "hist_ic95_inf",
                             "hist_ic95_sup"]
    for l in camp:   # o intervalo existe se e só se a diferença existe
        assert (l["hist_ic95_inf"] is None) == (l["hist_ic95_sup"] is None) == (l["hist_diferenca_pp"] is None)
    assert [(l["campanhas"], l["segmento"]) for l in camp[:3]] == [(3, "todos"), (5, "todos"), (10, "todos")]
    m = json.loads((pasta / "manifest.json").read_text(encoding="utf-8"))
    assert m["versao_contrato"] == "5.2" and m["parametros_vazamento"]["min_cestas_a"] == 3
    pv = m["parametros_vazamento"]
    assert pv["bootstrap_repeticoes"] == 1000 and pv["grupos_condicao"] == cfg["gold"]["vazamento"]["grupos_condicao"]
    assert "INFANT FORMULA" in pv["excluir_como_b"] and pv["max_pares_por_b"] == 1
    assert pv["sazonalidade"] == {"semanas": 52, "top_semanas": 4, "limite": cfg["gold"]["vazamento"]["sazonalidade"]["limite"]}
    assert m["parametros_vazamento"]["teste"] == {"foto": 85, "semana_ini": 60, "adocao_ini": 86, "adocao_fim": 101,
                                                  "ajuste": "padronização direta pelos quartis de cestas na janela da foto"}
    # o validador recusa um manifest 5.1 (o painel 5.1 não conhece os arquivos novos)
    copia = tmp_path / "copia"
    shutil.copytree(pasta, copia)
    m["versao_contrato"] = "5.1"
    (copia / "manifest.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    assert any(e.startswith("manifest.json: versao_contrato") for e in export.validar(copia, cfg))


def test_contrato_5_2_so_acrescenta():
    # Os contratos de dados do 5.1 não mudam: no manifest, só a versão e a seção parametros_vazamento.
    import subprocess
    anteriores = subprocess.run(["git", "ls-tree", "--name-only", "a13034a", "contracts/"], cwd=RAIZ, capture_output=True,
                                text=True)
    if anteriores.returncode != 0:
        pytest.skip("sem o histórico do git")
    for caminho in anteriores.stdout.split():
        antes = json.loads(subprocess.run(["git", "show", f"a13034a:{caminho}"], cwd=RAIZ, capture_output=True,
                                          text=True, encoding="utf-8").stdout)
        agora = json.loads((RAIZ / caminho).read_text(encoding="utf-8"))
        if caminho.endswith("manifest.schema.json"):
            assert agora["properties"]["versao_contrato"] == {"const": "5.2"}
            agora["properties"]["versao_contrato"] = {"const": "5.1"}
            del agora["properties"]["parametros_vazamento"]
            agora["required"].remove("parametros_vazamento")
        assert agora == antes, caminho


def test_conferencia_do_vazamento_por_outro_caminho(exportado, cfg):
    c = reconcile.Caminho2(cfg)
    pasta = cfg["paths"]["export"]
    try:
        cesta, camp = (export.expandir(json.loads((pasta / f"{n}.json").read_text(encoding="utf-8"))) for n in reconcile.NOVOS_V5)
        checks = c.vazamento(cesta, camp)
        assert checks and all(x["ok"] for x in checks), [x for x in checks if not x["ok"]]
        assert any("SOUP -> BREAD" in x["nome"] for x in checks)
        # um número estragado é acusado
        camp[0]["clientes_unicos"] = 10 ** 9
        assert not all(x["ok"] for x in c.vazamento(cesta, camp))
    finally:
        c.con.close()


def test_vazamento_regra_de_condicao_nas_duas_fotos():
    # Grupo de condição {B, C}: B só é alvo quando A é do grupo. C → B passa; A → B não; B → A passa (A não é de grupo).
    def bloco(semana, base):
        return ([(1, base + 1, semana, "C", 1.0), (1, base + 1, semana, "B", 5.0)] + _cestas(1, "C", 3, semana, primeira=base)
                + [(2, base + 2, semana, "A", 1.0), (2, base + 2, semana, "B", 5.0)] + _cestas(2, "A", 3, semana, primeira=base)
                + [(3, base + 3, semana, "B", 1.0), (3, base + 3, semana, "A", 5.0)] + _cestas(3, "B", 3, semana, primeira=base))
    c = _vazamento(bloco(70, 10) + bloco(95, 50), grupos={"g": ["B", "C"]})
    linhas = {(f, a, b): (ok, el) for f, a, b, ok, el in c.execute(
        "SELECT photo, subcategory_a, subcategory_b, condition_ok, eligible FROM _gap_pair WHERE segment = 'todos'").fetchall()}
    for foto in (101, 85):
        assert linhas[(foto, "A", "B")] == (False, False), foto
        assert linhas[(foto, "C", "B")][0] and linhas[(foto, "B", "A")][0], foto
    # sem grupos, A → B volta a ser elegível
    sem = _vazamento(bloco(70, 10) + bloco(95, 50))
    assert sem.execute("""SELECT condition_ok, eligible FROM basket_gap_pairs
                          WHERE segment = 'todos' AND subcategory_a = 'A' AND subcategory_b = 'B'""").fetchall() == [(True, True)]


def _unidades(c) -> tuple:
    u = c.execute("SELECT campaigns, household_key, activity_quartile, flagged, adopted FROM _gap_hist_unit").df()
    clientes = np.array([k for (k,) in c.execute("""SELECT household_key FROM _gap_customer
                                                    WHERE photo = 85 AND segment = 'todos' ORDER BY 1""").fetchall()])
    return u, clientes


def test_vazamento_bootstrap_com_peso_1_da_a_diferenca_da_gold():
    depois = [(11, 11900, 90, "B", 5.0), (21, 21900, 90, "B", 5.0), (22, 22900, 90, "B", 5.0)]
    c = _vazamento(_caso_historico(depois), campanhas=(1,))
    u, clientes = _unidades(c)
    d = build.diferenca_por_peso(u, clientes, np.ones((1, len(clientes)), dtype=np.int64))
    gold = c.execute("SELECT hist_difference_pp FROM basket_gap_capacity WHERE segment = 'todos'").fetchall()[0][0]
    assert gold == 50.0 and abs(d[1][0] - gold) < 1e-12       # 100 × (0,5 − 0)


def test_vazamento_bootstrap_reamostra_clientes_e_nao_linhas():
    # Peso 2 num cliente = todas as linhas cliente × par dele contadas duas vezes, nunca só uma delas.
    depois = [(11, 11900, 90, "B", 5.0), (21, 21900, 90, "B", 5.0)]
    c = _vazamento(_caso_historico(depois), campanhas=(1,))
    u, clientes = _unidades(c)
    pesos = np.ones((1, len(clientes)), dtype=np.int64)
    pesos[0, list(clientes).index(11)] = 2
    duplicado = pd.concat([u, u[u["household_key"] == 11]])
    um_peso = np.ones((1, len(clientes)), dtype=np.int64)
    assert build.diferenca_por_peso(u, clientes, pesos)[1][0] == build.diferenca_por_peso(duplicado, clientes, um_peso)[1][0]


def test_vazamento_intervalo_igual_com_a_mesma_semente():
    depois = [(11, 11900, 90, "B", 5.0), (21, 21900, 90, "B", 5.0), (22, 22900, 90, "B", 5.0)]
    def rodar(semente):
        c = _vazamento(_caso_historico(depois), campanhas=(1,))
        build.intervalo_vazamento(c, {"gold": {"vazamento": {"bootstrap_semente": semente, "bootstrap_repeticoes": 200}}})
        return c.execute("""SELECT hist_ci95_low, hist_ci95_high, hist_bootstrap_valid
                            FROM basket_gap_capacity WHERE segment = 'todos'""").fetchall()
    a, b = rodar(42), rodar(42)
    assert a == b and a[0][0] <= a[0][1] and a[0][2] is not None
    assert rodar(7) != a


def test_vazamento_intervalo_na_gold_sintetica(con):
    linhas = con.execute("""SELECT hist_difference_pp, hist_ci95_low, hist_ci95_high, hist_bootstrap_valid FROM basket_gap_capacity
                            WHERE segment = 'todos'""").fetchall()
    # Na silver sintética todo cliente compra SOUP em toda cesta: não há "demais" (sem A e sem B) para comparar, então a
    # diferença e o intervalo ficam nulos. O intervalo com números é testado nos casos à mão.
    assert linhas and all((l[0] is None) == (l[1] is None) == (l[2] is None) for l in linhas)
    assert all(l[1] <= l[2] and l[3] == 1000 for l in linhas if l[0] is not None)
    assert um(con, "SELECT count(*) FROM basket_gap_capacity WHERE segment <> 'todos' AND hist_ci95_low IS NOT NULL")[0] == 0



def test_vazamento_lista_de_exclusao_vale_ate_dentro_do_grupo():
    # B no grupo {B, C} e na lista de exclusão: C → B não entra, mesmo com A do grupo; B continua podendo ser A.
    itens = ([(1, 11, 90, "C", 1.0), (1, 11, 90, "B", 5.0)] + _cestas(1, "C", 3) + _cestas(2, "C", 3)
             + [(3, 13, 90, "B", 1.0), (3, 13, 90, "C", 5.0)] + _cestas(3, "B", 3) + _cestas(4, "B", 3))
    c = _vazamento(itens, grupos={"g": ["B", "C"]}, excluir=["B"])
    cb, bc = _par(c, "C", "B"), _par(c, "B", "C")
    assert cb["condition_ok"] and cb["excluded_b"] and not cb["eligible"] and cb["rank"] is None
    assert not bc["excluded_b"] and bc["eligible"]
    assert _par(_vazamento(itens, grupos={"g": ["B", "C"]}), "C", "B")["eligible"]   # sem a lista, entra


def test_vazamento_sazonalidade_por_foto_sem_dado_posterior():
    # B: venda concentrada numa semana dentro das 52 até a foto atual: 99 na semana 60 e 1 em cada uma das semanas 55,
    # 70, 80, 90 e 95 (total 104). As 4 maiores somam 99 + 1 + 1 + 1 = 102, então a fração é 102 ÷ 104 na foto 101.
    # C vende 1 em cada uma das 52 semanas (uniforme).
    itens = ([(1, 11, 90, "A", 1.0), (1, 11, 90, "B", 1.0)] + _cestas(1, "A", 3) + _cestas(2, "A", 3)
             + [(9, 9000 + k, s, "B", 1.0) for k, s in enumerate((55, 70, 80, 95))] + [(9, 9100, 60, "B", 99.0)]
             + [(8, 8000 + s, s, "C", 1.0) for s in range(50, 102)])
    sem = _par(_vazamento(itens), "A", "B")
    assert sem["eligible"] and abs(sem["season_share_b"] - 102 / 104) < 1e-12 and not sem["seasonal_b"]
    com = _par(_vazamento(itens, limite_sazonal=0.25), "A", "B")
    assert com["seasonal_b"] and not com["eligible"]
    c = _vazamento(itens, limite_sazonal=0.25)
    fr = dict(((f, s), x) for f, s, x in c.execute("SELECT photo, subcategory, season_share FROM _gap_seasonal").fetchall())
    assert abs(fr[(101, "C")] - 4 / 52) < 1e-12                        # uniforme: 4 de 52 semanas
    # na foto 85 (semanas 34–85), só as semanas 55, 60, 70 e 80 contam; a venda de B depois da foto não entra
    antes = fr[(85, "B")]
    extra = [(9, 9200, 96, "B", 500.0)]                                 # pico enorme depois da foto
    c2 = _vazamento(itens + extra, limite_sazonal=0.25)
    assert c2.execute("SELECT season_share FROM _gap_seasonal WHERE photo = 85 AND subcategory = 'B'").fetchall()[0][0] == antes
    assert antes == 1.0                                                 # 4 semanas com venda: todas entre as 4 maiores


def test_vazamento_diversidade_no_maximo_um_par_por_b():
    itens = (_cestas(1, "A", 3) + [(1, 1500, 90, "A", 1.0), (1, 1500, 90, "B", 10.0)] + _cestas(2, "A", 3)
             + _cestas(3, "C", 3) + [(3, 3500, 90, "C", 1.0), (3, 3500, 90, "B", 10.0)] + _cestas(4, "C", 3)
             + _cestas(6, "A", 3) + [(6, 6500, 90, "A", 1.0), (6, 6500, 90, "D", 4.0)])
    # valor potencial: A→B 2 × 10 = 20; C→B 1 × 10 = 10; A→D 2 × 4 = 8
    def ordem(c):
        return {(a, b): (r, cr) for a, b, r, cr in c.execute("""SELECT subcategory_a, subcategory_b, rank, campaign_rank
               FROM basket_gap_pairs WHERE segment = 'todos' AND eligible""").fetchall()}
    livre = ordem(_vazamento(itens, campanhas=(2,)))
    assert livre[("A", "B")] == (1, 1) and livre[("C", "B")] == (2, 2) and livre[("A", "D")] == (3, 3)
    c = _vazamento(itens, campanhas=(2,), max_por_b=1)
    um_por_b = ordem(c)
    assert um_por_b[("A", "B")] == (1, 1) and um_por_b[("C", "B")] == (2, None) and um_por_b[("A", "D")] == (3, 2)
    pares = c.execute("SELECT pairs FROM basket_gap_capacity WHERE segment = 'todos'").fetchall()[0][0]
    assert [(p["subcategory_a"], p["subcategory_b"]) for p in pares] == [("A", "B"), ("A", "D")]
