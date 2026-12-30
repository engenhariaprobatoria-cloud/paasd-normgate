# -*- coding: utf-8 -*-
"""
auditar_casos.py — auditoria de identificação direta nos casos anonimizados.

O que faz
    Percorre uma pasta de arquivos JSON (um caso anonimizado por arquivo),
    verifica presença dos campos nome_imovel e codigo_car no bloco
    identificacao e conta a distribuição de diagnostico.status_geral.
    Escreve o resumo em Markdown.

O que NÃO faz (limite declarado)
    Não é teste de re-identificação. Um imóvel descrito por município, área
    e centróide é potencialmente re-identificável na base pública do SICAR,
    e este script não mede isso. Também não verifica outros campos, não
    verifica sha256 e não cobre manifestos com outro schema (por exemplo o
    da segunda porta, que usa 'caso' e 'detector_regime'): apontado para
    eles, devolve 0 vazamentos por vacuidade.

Uso
    python3 auditar_casos.py <pasta_dos_json> <saida.md>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

CAMPOS_IDENTIFICACAO = ("nome_imovel", "codigo_car")


def auditar(pasta: Path) -> tuple[int, list[str], dict[str, int]]:
    arquivos = sorted(pasta.glob("*.json"))
    vazamentos: list[str] = []
    contagem_status: dict[str, int] = {}

    for arq in arquivos:
        try:
            dados = json.loads(arq.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError, UnicodeDecodeError):
            continue

        ident = dados.get("identificacao", {}) or {}
        if any(ident.get(c) is not None for c in CAMPOS_IDENTIFICACAO):
            vazamentos.append(arq.name)

        st = (dados.get("diagnostico") or {}).get("status_geral", "SEM_STATUS")
        contagem_status[st] = contagem_status.get(st, 0) + 1

    return len(arquivos), vazamentos, contagem_status


def montar_md(total: int, vazamentos: list[str], contagem: dict[str, int]) -> str:
    linhas = [
        "# Auditoria dos casos anonimizados (paasd-normgate)",
        "",
        f"- Total de arquivos verificados: {total}",
        f"- Vazamentos de nome_imovel ou codigo_car: {len(vazamentos)}",
        "",
        "## Distribuicao por status_geral",
        "",
        "| Status | Quantidade |",
        "| :--- | :---: |",
    ]
    for k, v in sorted(contagem.items()):
        linhas.append(f"| {k} | {v} |")
    if vazamentos:
        linhas += ["", "## Alertas de vazamento", ""] + [f"- {v}" for v in vazamentos]
    linhas += [
        "",
        "## Limite do teste",
        "",
        "Verifica presença de nome_imovel e codigo_car no bloco identificacao.",
        "Não é teste de re-identificação por município, área e centróide.",
    ]
    return "\n".join(linhas) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    pasta = Path(argv[1])
    saida = Path(argv[2])
    if not pasta.is_dir():
        print(f"pasta nao existe: {pasta}")
        return 1
    total, vazamentos, contagem = auditar(pasta)
    saida.write_text(montar_md(total, vazamentos, contagem), encoding="utf-8")
    print(f"Auditoria concluida: {total} arquivos | Vazamentos: {len(vazamentos)}")
    print(f"Resumo salvo em: {saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
