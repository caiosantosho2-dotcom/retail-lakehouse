"""Pipeline: `python -m src.pipeline` (G42), com escolha de etapas (`--etapas`, G57).

Roda, em ordem, bronze → silver → gold (build) → exportação → conferência, cada etapa num processo Python novo (a
memória de uma volta ao sistema antes da próxima, como na G33). Para na primeira etapa que terminar com erro e sai
com código 1; no fim mostra o tempo e o status de cada etapa. Este processo só orquestra: não importa nada pesado.

`--etapas gold,export,reconcile` roda só essas, sempre na ordem acima (a ordem digitada não importa). Sem a opção,
roda tudo. Ao pular bronze ou silver antes de uma etapa que lê delas, as tabelas Delta da etapa pulada têm de existir
no lake; se faltar alguma, nada roda e o código é 1. As etapas desta rodada vão para os processos filhos na variável
de ambiente PIPELINE_ETAPAS, e a exportação as registra no manifest (`pipeline_etapas`).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[1]
# (chave do --etapas, nome no resumo, módulo), na ordem em que rodam
ETAPAS = [
    ("bronze", "bronze", "src.bronze.ingest"),
    ("silver", "silver", "src.silver.build"),
    ("gold", "gold build", "src.gold.build"),
    ("export", "gold export", "src.gold.export"),
    ("reconcile", "gold reconcile", "src.gold.reconcile"),
]
CHAVES = [c for c, _, _ in ETAPAS]
VARIAVEL = "PIPELINE_ETAPAS"


def escolher(texto: str | None) -> list[str]:
    """As etapas pedidas, na ordem do pipeline. Sem texto, todas. Nome desconhecido ou lista vazia = ValueError."""
    if texto is None:
        return list(CHAVES)
    pedidas = {e.strip().lower() for e in texto.split(",") if e.strip()}
    desconhecidas = sorted(pedidas - set(CHAVES))
    if desconhecidas or not pedidas:
        raise ValueError(f"etapa desconhecida: {', '.join(desconhecidas) or '(nenhuma)'}; use {', '.join(CHAVES)}")
    return [c for c in CHAVES if c in pedidas]


def tabelas_faltando(config: str | None, etapas: list[str]) -> list[str]:
    """Tabelas Delta de bronze ou silver puladas que uma etapa escolhida depois delas precisa (pasta sem _delta_log)."""
    puladas = [c for c in ("bronze", "silver") if c not in etapas
               and any(CHAVES.index(e) > CHAVES.index(c) for e in etapas)]
    if not puladas:
        return []
    caminho = Path(config) if config else RAIZ / "config.yaml"
    cfg = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    lake = (caminho.resolve().parent / cfg["paths"]["lake"]).resolve()
    tabelas = {"bronze": [f"bronze/{t['tabela']}" for t in cfg["bronze"]["tabelas"]],
               "silver": [f"silver/clean/{t['tabela']}" for t in cfg["silver"]["clean"]]
                         + [f"silver/context/{t['tabela']}" for t in cfg["silver"]["context"]]}
    return [t for c in puladas for t in tabelas[c] if not (lake / t / "_delta_log").is_dir()]


def executar(config: str | None = None, etapas: list[str] | None = None) -> int:
    etapas = etapas or list(CHAVES)
    faltando = tabelas_faltando(config, etapas)
    if faltando:
        print(f"Etapa pulada sem as tabelas no lake ({len(faltando)} faltando: {', '.join(faltando[:5])}"
              f"{', ...' if len(faltando) > 5 else ''}). Rode a etapa que as cria antes, ou inclua-a em --etapas. "
              "Nada rodou.")
        return 1
    ambiente = {**os.environ, VARIAVEL: ",".join(etapas)}
    resultados: list[tuple[str, float | None, str]] = []
    erro = False
    for chave, nome, modulo in ETAPAS:
        if chave not in etapas:
            resultados.append((nome, None, "pulada"))
            continue
        if erro:
            resultados.append((nome, None, "não rodou"))
            continue
        comando = [sys.executable, "-m", modulo]
        if config:
            comando += ["--config", str(Path(config).resolve())]
        print(f"\n=== pipeline: {nome} ({' '.join(comando[1:])}) ===", flush=True)
        t0 = time.time()
        codigo = subprocess.run(comando, cwd=RAIZ, env=ambiente).returncode
        segundos = time.time() - t0
        erro = codigo != 0
        resultados.append((nome, segundos, "sucesso" if not erro else f"erro (código {codigo})"))

    print(f"\nResumo do pipeline (etapas: {', '.join(etapas)})")
    for nome, segundos, status in resultados:
        tempo = "-" if segundos is None else f"{segundos:,.0f} s"
        print(f"  {nome:<16} {tempo:>8}  {status}")
    total = sum(s for _, s, _ in resultados if s is not None)
    print(f"  {'total':<16} {total:>6,.0f} s  {'sucesso' if not erro else 'parou no primeiro erro'}")
    return 1 if erro else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Roda bronze, silver, gold, exportação e conferência, em ordem.")
    parser.add_argument("--config", help="caminho do config.yaml (padrão: config.yaml da raiz)")
    parser.add_argument("--etapas", help=f"só estas etapas, separadas por vírgula ({','.join(CHAVES)}); "
                                         "rodam sempre nesta ordem. Sem a opção, todas")
    args = parser.parse_args(argv)
    try:
        etapas = escolher(args.etapas)
    except ValueError as e:
        parser.error(str(e))
    return executar(args.config, etapas)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
