# -*- coding: utf-8 -*-
"""fila_pendencias v0.1.0 — Estagio 3 do pipeline CAR.

Le resumos JSON do car2geom (um arquivo ou uma pasta de resumos) e gera a
fila unica de pendencias acionadas, tipificada, com rota de resolucao,
responsavel e evidencia de fechamento por item.

Regras herdadas do PAASD:
- Sobreposicao de CAR e ALERTA de revisao do IEF, nunca bloqueio
  (correcao de 2026-12-06; sem base legal para trava de 30%).
- Ausencia de camada vira LACUNA declarada, nunca zero.
- Numero so entra com base nomeada (ha medidos em EPSG:31983 pelo car2geom).
- Fechamento so com evidencia (recibo, demonstrativo novo, protocolo);
  este modulo aciona e organiza — quem retifica e assina e o cadastrante.

Contexto opcional (JSON): {codigo_car: {"situacao_cadastro": "Ativo",
"n_retificacoes": 3, "notificacao": {"codigo": "MG-NOT-2025-...",
"prazo_dias_restantes": 42}}} — alimenta pendencias de situacao,
notificacao e retificacoes altas. Sem contexto, esses tipos nao sao
acionados (lacuna de contexto declarada no relatorio).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime

VERSAO = "0.1.0"

# Limiar operacional (heuristica declarada, nao norma): a partir de quantas
# retificacoes o cadastro entra em revisao completa de geometria.
LIMIAR_RETIFICACOES = 5

ROTAS = {
    "NOTIFICACAO_PRAZO": {
        "rota": "Responder a notificacao com documentos e, se cabivel, retificacao fundamentada, dentro do prazo.",
        "responsavel": "Cadastrante + proprietario",
        "evidencia": "Protocolo da resposta dentro do prazo",
        "severidade": 1,
    },
    "SITUACAO_BLOQUEANTE": {
        "rota": "Regularizar a situacao do cadastro (Suspenso/Cancelado fecha a certidao de dispensa) antes de qualquer pedido.",
        "responsavel": "Proprietario com o cadastrante",
        "evidencia": "Situacao Ativo/Pendente no demonstrativo",
        "severidade": 2,
    },
    "DEFICIT_RL": {
        "rota": "Recomposicao/compensacao via PRA ou termo de compromisso; realocacao interna de RL so com aprovacao do IEF.",
        "responsavel": "Cadastrante + proprietario",
        "evidencia": "PRA/termo protocolado e nova medicao conferida",
        "severidade": 3,
    },
    "DIVERGENCIA": {
        "rota": "Retificar no SICAR com a geometria medida; proprietario avisado somente depois da retificacao gravada.",
        "responsavel": "Cadastrante",
        "evidencia": "Recibo de retificacao + demonstrativo atualizado",
        "severidade": 4,
    },
    "SOBREPOSICAO_ALERTA": {
        "rota": "Registrar por vizinho como alerta de revisao do IEF (nunca bloqueio). Se o vizinho for cadastro interno/duplicado, retificar o duplicado; caso contrario, declarar no dossie e aguardar a revisao do orgao.",
        "responsavel": "Cadastrante",
        "evidencia": "Medicao arquivada + decisao registrada",
        "severidade": 5,
    },
    "SOBREPOSICAO_NAO_VERIFICADA": {
        "rota": "Obter a vizinhanca pela rota publica (download municipal) ou pelo ZIP de feicoes autenticado; ate la, sobreposicao permanece LACUNA declarada.",
        "responsavel": "Cadastrante",
        "evidencia": "Medicao de sobreposicao executada e arquivada",
        "severidade": 6,
    },
    "TEMA_AUSENTE": {
        "rota": "Obter o tema faltante (rota publica ou ZIP autenticado); medicao parcial declarada ate a camada chegar.",
        "responsavel": "Cadastrante",
        "evidencia": "Tema obtido e triade remedida, ou LACUNA mantida e nomeada",
        "severidade": 6,
    },
    "RETIFICACOES_ALTAS": {
        "rota": "Revisao completa da geometria antes de qualquer protocolo que dependa dela (indicador de instabilidade cadastral).",
        "responsavel": "Cadastrante",
        "evidencia": "Ficha de revisao arquivada",
        "severidade": 7,
    },
    "ALERTA_CAR2GEOM": {
        "rota": "Ler o alerta no manifesto e registrar a decisao correspondente.",
        "responsavel": "Cadastrante",
        "evidencia": "Decisao registrada na ficha do imovel",
        "severidade": 7,
    },
}


def _num(valor):
    return valor if isinstance(valor, (int, float)) else None


def classificar(resumo, contexto=None):
    """Devolve a lista de pendencias acionadas para um resumo car2geom."""
    contexto = contexto or {}
    codigo = resumo.get("codigo_car")
    itens = []

    def acionar(tipo, detalhe):
        meta = ROTAS[tipo]
        itens.append({
            "codigo_car": codigo,
            "tipo": tipo,
            "severidade": meta["severidade"],
            "detalhe": detalhe,
            "rota_resolucao": meta["rota"],
            "responsavel": meta["responsavel"],
            "evidencia_fechamento": meta["evidencia"],
            "estado": "acionada",
        })

    # Contexto externo (demonstrativo/plataforma), quando fornecido.
    notif = contexto.get("notificacao")
    if notif:
        prazo = notif.get("prazo_dias_restantes")
        acionar("NOTIFICACAO_PRAZO",
                "Notificacao %s%s." % (
                    notif.get("codigo", "(sem codigo)"),
                    "" if prazo is None else "; prazo restante: %s dias" % prazo))
    situacao = contexto.get("situacao_cadastro")
    if situacao in ("Suspenso", "Cancelado"):
        acionar("SITUACAO_BLOQUEANTE",
                "Situacao do Cadastro: %s (fecha a certidao de dispensa)." % situacao)
    n_ret = contexto.get("n_retificacoes")
    if isinstance(n_ret, int) and n_ret >= LIMIAR_RETIFICACOES:
        acionar("RETIFICACOES_ALTAS",
                "%d retificacoes no historico (limiar operacional: %d)." % (n_ret, LIMIAR_RETIFICACOES))

    # Deficit de reserva legal medido.
    deficit = _num(resumo.get("deficit_reserva_legal_ha"))
    if deficit is not None and deficit > 0:
        acionar("DEFICIT_RL",
                "Deficit de RL de %.4f ha (RL declarada %.4f ha; exigida %.4f ha; base EPSG:31983)." % (
                    deficit,
                    _num(resumo.get("reserva_legal_total_ha")) or 0.0,
                    _num(resumo.get("reserva_legal_exigida_ha")) or 0.0))

    # Temas ausentes: ausencia e LACUNA, nunca zero.
    ausentes = [campo for campo in ("area_consolidada_ha", "app_total_ha",
                                    "reserva_legal_total_ha", "remanescente_ha")
                if resumo.get(campo) is None]
    if ausentes:
        acionar("TEMA_AUSENTE",
                "Temas sem medicao (LACUNA): %s." % ", ".join(ausentes))

    # Sobreposicao.
    sobre = resumo.get("sobreposicao") or {}
    if sobre.get("verificada") is False:
        acionar("SOBREPOSICAO_NAO_VERIFICADA",
                "Sobreposicao nao verificada nesta rodada (LACUNA declarada).")
    else:
        total = _num(sobre.get("area_total_ha")) or _num(sobre.get("total_ha")) or 0.0
        vizinhos = sobre.get("vizinhos") or []
        if total > 0 or vizinhos:
            area_a = _num(resumo.get("area_total_ha")) or 0.0
            pct = (100.0 * total / area_a) if area_a > 0 else 0.0
            detalhe_viz = "; ".join(
                "%s: %.4f ha" % (v.get("codigo_car") or v.get("codigo") or "?",
                                 _num(v.get("area_ha")) or _num(v.get("sobreposicao_ha")) or 0.0)
                for v in vizinhos[:10])
            acionar("SOBREPOSICAO_ALERTA",
                    "Sobreposicao total de %.4f ha (%.2f%% de A) em %d vizinho(s) — alerta de revisao do IEF, sem bloqueio. %s" % (
                        total, pct, len(vizinhos), detalhe_viz))

    # Alertas do car2geom: divergencias sobem de tipo; demais passam com codigo.
    for alerta in resumo.get("alertas") or []:
        cod = (alerta.get("codigo") or "") if isinstance(alerta, dict) else str(alerta)
        msg = (alerta.get("mensagem") or "") if isinstance(alerta, dict) else ""
        if cod == "SOBREPOSICAO_NAO_VERIFICADA":
            continue  # ja acionada acima
        if "DIVERGENCIA" in cod:
            acionar("DIVERGENCIA", "%s: %s" % (cod, msg))
        elif cod:
            acionar("ALERTA_CAR2GEOM", "%s: %s" % (cod, msg))

    return itens


def gerar_fila(resumos, contextos=None):
    contextos = contextos or {}
    fila = []
    for resumo in resumos:
        fila.extend(classificar(resumo, contextos.get(resumo.get("codigo_car"))))
    fila.sort(key=lambda i: (i["severidade"], i["codigo_car"] or ""))
    return fila


def relatorio_md(fila, n_imoveis, com_contexto):
    linhas = [
        "# Fila de pendencias CAR — %s" % datetime.now().strftime("%Y-%m-%d %H:%M"),
        "",
        "Imoveis medidos: %d. Pendencias acionadas: %d. Contexto externo (situacao/retificacoes/notificacao): %s." % (
            n_imoveis, len(fila), "fornecido" if com_contexto else "NAO fornecido — tipos dependentes de contexto nao acionados (lacuna declarada)"),
        "",
        "Sobreposicao e alerta de revisao do IEF, nunca bloqueio. Fechamento so com evidencia.",
        "",
    ]
    for i, item in enumerate(fila, 1):
        linhas += [
            "## %d. [%s] %s" % (i, item["tipo"], item["codigo_car"]),
            "",
            "- Detalhe: %s" % item["detalhe"],
            "- Rota: %s" % item["rota_resolucao"],
            "- Responsavel: %s" % item["responsavel"],
            "- Evidencia de fechamento: %s" % item["evidencia_fechamento"],
            "- Estado: %s" % item["estado"],
            "",
        ]
    return "\n".join(linhas)


def _carregar_resumos(caminho):
    if os.path.isdir(caminho):
        resumos = []
        for nome in sorted(os.listdir(caminho)):
            if nome.endswith(".json"):
                with open(os.path.join(caminho, nome), encoding="utf-8") as fh:
                    dados = json.load(fh)
                if isinstance(dados, dict) and "codigo_car" in dados:
                    resumos.append(dados)
        return resumos
    with open(caminho, encoding="utf-8") as fh:
        dados = json.load(fh)
    return dados if isinstance(dados, list) else [dados]


def autoteste():
    # Fixture 100% sintetica (nenhum imovel real): codigo e numeros inventados
    # apenas para exercitar as regras de acionamento.
    sintetico = {
        "codigo_car": "MG-3138203-00000000000000000000000000000000",
        "area_total_ha": 120.0, "area_consolidada_ha": 60.0,
        "reserva_legal_total_ha": 30.0, "reserva_legal_exigida_ha": 24.0,
        "deficit_reserva_legal_ha": 0.0, "app_total_ha": 10.0,
        "remanescente_ha": 50.0,
        "sobreposicao": {"verificada": True, "area_total_ha": 15.0, "vizinhos": [
            {"codigo_car": "SINTETICO-VIZINHO-1", "area_ha": 9.0},
            {"codigo_car": "SINTETICO-VIZINHO-2", "area_ha": 6.0}]},
        "alertas": [],
    }
    deficit = {
        "codigo_car": "MG-0000000-TESTE", "area_total_ha": 50.0,
        "area_consolidada_ha": 40.0, "reserva_legal_total_ha": 6.0,
        "reserva_legal_exigida_ha": 10.0, "deficit_reserva_legal_ha": 4.0,
        "app_total_ha": None, "remanescente_ha": 10.0,
        "sobreposicao": {"verificada": False}, "alertas": [
            {"codigo": "DIVERGENCIA_AREA_TEMA", "mensagem": "area do tema diverge do demonstrativo"}],
    }
    contextos = {"MG-0000000-TESTE": {"situacao_cadastro": "Ativo", "n_retificacoes": 7,
                                      "notificacao": {"codigo": "MG-NOT-2025-000001", "prazo_dias_restantes": 30}}}
    fila = gerar_fila([sintetico, deficit], contextos)
    tipos = [i["tipo"] for i in fila]
    esperado = ["NOTIFICACAO_PRAZO", "DEFICIT_RL", "DIVERGENCIA",
                "SOBREPOSICAO_ALERTA", "TEMA_AUSENTE",
                "SOBREPOSICAO_NAO_VERIFICADA", "RETIFICACOES_ALTAS"]
    assert tipos == esperado, tipos
    assert all(i["estado"] == "acionada" for i in fila)
    print("autoteste fila_pendencias v%s: OK (%d itens)" % (VERSAO, len(fila)))
    print(relatorio_md(fila, 2, True)[:600])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fila de pendencias CAR (Estagio 3)")
    ap.add_argument("entrada", nargs="?", help="resumo JSON do car2geom ou pasta de resumos")
    ap.add_argument("--contexto", help="JSON opcional {codigo_car: contexto}")
    ap.add_argument("--saida", default=".", help="pasta de saida")
    ap.add_argument("--autoteste", action="store_true")
    args = ap.parse_args(argv)
    if args.autoteste:
        autoteste()
        return 0
    if not args.entrada:
        ap.error("informe a entrada ou use --autoteste")
    resumos = _carregar_resumos(args.entrada)
    contextos = {}
    if args.contexto:
        with open(args.contexto, encoding="utf-8") as fh:
            contextos = json.load(fh)
    fila = gerar_fila(resumos, contextos)
    os.makedirs(args.saida, exist_ok=True)
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    pj = os.path.join(args.saida, "fila-pendencias-%s.json" % carimbo)
    pm = os.path.join(args.saida, "fila-pendencias-%s.md" % carimbo)
    with open(pj, "w", encoding="utf-8") as fh:
        json.dump({"versao": VERSAO, "gerado_em": datetime.now().isoformat(timespec="seconds"),
                   "n_imoveis": len(resumos), "pendencias": fila}, fh, ensure_ascii=False, indent=2)
    with open(pm, "w", encoding="utf-8") as fh:
        fh.write(relatorio_md(fila, len(resumos), bool(contextos)))
    print("fila gerada: %d pendencias de %d imoveis -> %s ; %s" % (len(fila), len(resumos), pj, pm))
    return 0


if __name__ == "__main__":
    sys.exit(main())
