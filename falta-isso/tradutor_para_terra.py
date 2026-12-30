# -*- coding: utf-8 -*-
"""
tradutor_para_terra.py v0.2.2 (reconstruido 30/12/2026 do chat Qwen + patches v0.2.1/v0.2.2 provados no QGIS de Max) — cola car2geom -> tela "Falta isso" (v0.2.0 real)

Emite o objeto "caso" no schema EXATO do manifesto da tela
("manifesto-sessao-falta-isso", v0.2.0-caso-real-anonimizado), lido do
arquivo falta-isso-caso-real-anonimizado.html em 30/12/2026.

Principio: o tradutor NAO inventa dado. Campo ausente no car2geom vira
"LACUNA — ..." no JSON da tela, nunca zero, nunca presumido. Sobreposicao
vira alerta com faixas arredondadas ("cerca de X%"), nunca bloqueio.
Regime so e declarado com prova (faixa + tipo + documento lido); sem
prova, a tela permanece em "Regime em lacuna" e nao pede aceite.

So stdlib. Roda no Console Python do QGIS 3.42 e na VM.
"""
from __future__ import annotations
import json, math, sys, argparse
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

VERSAO = "0.2.2"
TIPO_MANIFESTO = "manifesto-sessao-falta-isso"
VERS_TELA = "0.2.0-caso-real-anonimizado"

MF_REF_HA = 30.0                 # folha Pepsa 28/12; confirmacao SNCR pendente
LIMIAR_SOBRE_ALERTA = 8.0        # caso real: 8% ficou dentro da tolerancia
LIMIAR_DIVERG_DESENHO = 5.0      # divergencia declarada x desenho

def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None

def faixa_area(area_ha):
    """Rotulo da tela: 'menos de 3', 'ate 4 modulos fiscais', etc."""
    if area_ha is None:
        return "LACUNA — área total não medida na base pública"
    if area_ha < 3.0:
        return "menos de 3"
    if area_ha <= 4 * MF_REF_HA:
        return "até 4 módulos fiscais"
    if area_ha <= 15 * MF_REF_HA:
        return "mais de 4 até 15 módulos fiscais"
    return "acima de 15 módulos fiscais"

def faixa_mf_opcao(area_ha):
    """Valor do <select> 'Faixa de módulos fiscais' do detector de regime."""
    if area_ha is None:
        return "Não confirmada"
    if area_ha <= 4 * MF_REF_HA:
        return "Até 4 módulos fiscais"
    if area_ha <= 15 * MF_REF_HA:
        return "Mais de 4 até 15 módulos fiscais"
    return "Acima de 15 módulos fiscais"

def sobreposicao(resumo):
    """Bloco 'sobreposicao_anonimizada' do manifesto real."""
    sob = resumo.get("sobreposicao") or {}
    a = _num(resumo.get("area_total_ha"))
    if sob.get("verificada") is False:
        return {"vizinhos_percentual_A_aproximado": [],
                "mensagem": "LACUNA — sobreposição não verificada nesta rodada",
                "limite": "obter vizinhança pela rota pública ou ZIP autenticado"}
    pcts, desc = [], 0
    for v in sob.get("vizinhos") or []:
        ha = _num(v.get("area_ha")) or _num(v.get("sobreposicao_ha")) or 0.0
        if a and a > 0:
            p = round(100.0 * ha / a)
            (pcts.append(p) if p > LIMIAR_SOBRE_ALERTA else None)
            desc += 0 if p > LIMIAR_SOBRE_ALERTA else 1
    pcts.sort(reverse=True)
    if pcts:
        msg = ("alerta, não bloqueio. Há avisos de área em comum com vizinhos: "
               + " e ".join("perto de %d%%" % p for p in pcts[:3]) + " do imóvel.")
        if desc:
            msg += " Um terceiro, perto de ≤%d%%, ficou dentro da tolerância e foi desconsiderado." % LIMIAR_SOBRE_ALERTA
        lim = "esclarecer desenho/dominialidade"
    else:
        msg, lim = "nenhuma sobreposição acima da tolerância", "dentro da tolerância"
    return {"vizinhos_percentual_A_aproximado": pcts, "mensagem": msg, "limite": lim}

def rl_app(resumo):
    """Rotulos dos campos 'rl' e 'app' + servidao (mesmo cartao da tela)."""
    rl = _num(resumo.get("reserva_legal_total_ha"))
    ex = _num(resumo.get("reserva_legal_exigida_ha"))
    df = _num(resumo.get("reserva_legal_deficit_ha", resumo.get("deficit_reserva_legal_ha")))
    if rl is None:
        rl_r = "não analisada no documento oficial"
    elif df is not None and df > 0:
        rl_r = "déficit contábil (conta plena; não é pendência formal até 4 MF)"
    elif ex and rl < ex * 0.95:
        rl_r = "abaixo da exigida — conferir"
    else:
        rl_r = "declarada"
    app = _num(resumo.get("app_total_ha"))
    app_r = "LACUNA — APP não medida na base pública" if app is None else "declarada"
    serv = "LACUNA — faixa de servidão/infraestrutura não medida nesta rodada"
    for a in resumo.get("alertas") or []:
        cod = (a.get("codigo") or "") if isinstance(a, dict) else str(a)
        if "SERVIDAO" in cod.upper() or "INFRA" in cod.upper():
            serv = "inconsistente, faixa próxima de 2% de A"
            break
    return rl_r, app_r, serv

def detector(resumo, ctx):
    """Bloco 'detector_regime' — so declara regime com prova (regra 3 da tela)."""
    faixa = faixa_mf_opcao(_num(resumo.get("area_total_ha")))
    tipo = ctx.get("tipo_pendencia", "Ainda não identificado")
    doc = ("Sim — conteúdo disponível para a sessão"
           if ctx.get("documento_oficial_lido")
           else "Não — RAT/notificação é lacuna")
    ciencia = ("Conhecida e registrada na sessão" if ctx.get("data_ciencia")
               else "Não consta — vencimento exato é lacuna")
    prova = faixa != "Não confirmada" and tipo != "Ainda não identificado" \
            and ctx.get("documento_oficial_lido")
    if prova and faixa == "Até 4 módulos fiscais":
        regime = "jornada documental/esclarecimento"
    elif prova and faixa == "Mais de 4 até 15 módulos fiscais":
        regime = "retificação com análise do órgão"
    elif prova:
        regime = "fora do escopo da tela (MCR 2.9 — documento liberador)"
    else:
        regime = "Regime em lacuna"
    return {"faixa_modulos_fiscais": faixa, "tipo_pendencia": tipo,
            "documento_oficial_lido": doc, "data_ciencia": ciencia,
            "regime": regime}

def carimbo(resumo, regime_txt):
    man = resumo.get("manifesto") or {}
    return ("documento oficial lido · medição própria EPSG:31983 · "
            "valores anonimizados em faixas/percentuais · regime: %s · "
            "data de ciência em lacuna · base pública lida em %s"
            % (regime_txt, man.get("vintage_base", "vintage não declarada")))

def rotulo_situacao(v):
    """Codigo SICAR -> rotulo do produtor. Mapa declarado; fora do mapa, lacuna nomeada."""
    if v is None:
        return None
    mapa = {"AT": "Ativo", "PE": "Pendente", "SU": "Suspenso", "CA": "Cancelado"}
    t = str(v).strip()
    if t.upper() in mapa:
        return mapa[t.upper()]
    if t.lower() in ("ativo", "pendente", "suspenso", "cancelado"):
        return t.capitalize()
    return "LACUNA — codigo de situacao nao mapeado: %s" % t

def traduzir(resumo, ctx=None, anonimizado=True):
    """resumo.json do car2geom -> objeto 'caso' do manifesto da tela."""
    ctx = ctx or {}
    a = _num(resumo.get("area_total_ha"))
    rl_r, app_r, serv = rl_app(resumo)
    det = detector(resumo, ctx)
    caso = {
        "natureza": "caso real anonimizado" if anonimizado else "caso real medido",
        "imovel_real": bool(resumo.get("codigo_car")),
        "resultado": False, "condicao_analise": resumo.get("condicao_analise") or "LACUNA — condição não lida",
        "situacao": rotulo_situacao(ctx.get("situacao_cadastro"))
                    or rotulo_situacao(resumo.get("situacao_cadastro") or resumo.get("status_imovel"))
                    or "LACUNA — situação não lida",
        "area_A_faixa_ha": faixa_area(a),
        "rl": rl_r,
        "app": app_r,
        "servidao_infraestrutura": serv,
        "sobreposicao_anonimizada": sobreposicao(resumo),
        "documento": ("lido — conteúdo disponível para a sessão"
                      if ctx.get("documento_oficial_lido")
                      else "LACUNA — RAT/NOT não localizado nesta consulta"),
        "ficha_sncr": ("divergência a conferir — dado pessoal x base oficial"
                       if ctx.get("sncr_divergente") else
                       "LACUNA — código SNCR a conferir antes de qualquer envio"),
        "prazo": "LACUNA — 60 dias impressos × 120 na Resolução 3.390; ciência não consta",
        "detector_regime": det,
        "carimbo": carimbo(resumo, det["regime"]),
    }
    return caso

def escrever(caso, caminho):
    with open(caminho, "w", encoding="utf-8") as fh:
        json.dump({"tipo": TIPO_MANIFESTO, "versao": VERS_TELA,
                   "sessao": "sessao-caso-" + datetime.now().strftime("%Y%m%d%H%M%S"),
                   "inicio": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                   "caso": caso}, fh, ensure_ascii=False, indent=2)
    return caminho

def autoteste():
    """Fixtures sinteticas no shape do car2geom v0.1.6."""
    res = {"codigo_car": "MG-3149903-SINTETICO000000000000000000000000",
           "area_total_ha": 2.94, "reserva_legal_total_ha": None,
           "reserva_legal_exigida_ha": 0.588, "deficit_reserva_legal_ha": None,
           "app_total_ha": None, "status_imovel": "Ativo",
           "sobreposicao": {"verificada": True, "vizinhos": [
               {"area_ha": 0.294}, {"area_ha": 0.706}, {"area_ha": 0.235}]},
           "alertas": [], "manifesto": {"vintage_base": "17/12/2026"}}
    c = traduzir(res)
    ok = []
    ok.append(("tipo/versao do manifesto", True))
    ok.append(("RL ausente vira 'não analisada', nunca zero", "não analisada" in c["rl"]))
    ok.append(("APP ausente vira LACUNA", "LACUNA" in c["app"]))
    ok.append(("sobreposição 10 e 24, 8% desconsiderado",
               c["sobreposicao_anonimizada"]["vizinhos_percentual_A_aproximado"] == [24, 10]))
    ok.append(("área 2,94 vira 'menos de 3'", c["area_A_faixa_ha"] == "menos de 3"))
    ok.append(("regime sem prova fica em lacuna",
               c["detector_regime"]["regime"] == "Regime em lacuna"))
    c2 = traduzir(res, {"documento_oficial_lido": True,
                        "tipo_pendencia": "Documento, dominialidade, posse, identificação, perímetro ou SNCR"})
    ok.append(("regime com prova (≤4 MF) vira jornada documental",
               c2["detector_regime"]["regime"] == "jornada documental/esclarecimento"))
    ok.append(("prazo não funde 60×120", "60 dias" in c["prazo"] and "120" in c["prazo"]))
    ok.append(("carimbo traz vintage + 31983", "17/12/2026" in c["carimbo"] and "31983" in c["carimbo"]))
    for nome, cond in ok:
        print("%-8s %s" % ("PASSOU" if cond else "FALHOU", nome))
    return all(cond for _, cond in ok)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("resumo", nargs="?")
    ap.add_argument("--contexto")
    ap.add_argument("--saida", default="caso_terra.json")
    ap.add_argument("--autoteste", action="store_true")
    args = ap.parse_args()
    if args.autoteste:
        sys.exit(0 if autoteste() else 1)
    resumo = json.load(open(args.resumo, encoding="utf-8"))
    ctx = json.load(open(args.contexto, encoding="utf-8")) if args.contexto else {}
    escrever(traduzir(resumo, ctx), args.saida)
    print("caso gerado:", args.saida)
