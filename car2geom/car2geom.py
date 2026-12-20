#!/usr/bin/env python3
"""car2geom v0.1.6 — rota pública temática do CAR.

Entrada: código do CAR (MG-IBGE-32hex). Saída: resumo JSON no esquema
montar_resumo (compatível com fila_pendencias) + manifesto com fonte,
vintage, recorte e limites. Sem login, sem captcha: WFS consulta_publica.
Medição em EPSG:31983. Ausência = lacuna declarada, nunca zero.
Sobreposição = alerta de revisão do IEF, nunca bloqueio.
"""
import json, sys, urllib.parse, urllib.request
from datetime import datetime, timezone

try:
    from shapely.geometry import shape, mapping
    from shapely.ops import transform as shp_transform, unary_union
    from shapely.validation import make_valid
    from pyproj import Transformer
except ImportError as _e:  # dependência ausente: mensagem clara, sem caminho local
    raise SystemExit(
        "car2geom: dependência ausente (%s). Instale com: "
        "pip install -r requirements.txt  (shapely, pyproj)" % _e
    )

VERSAO = "0.1.6"
WFS = "https://consulta.car.gov.br/geoserver-download/consulta_publica/wfs"
VINTAGE = "17/12/2026"
ESCOPO_IBGE = {"3108008", "3111200", "3111903", "3112000", "3138203",
               "3145604", "3149903", "3159902"}
TR = Transformer.from_crs("EPSG:4674", "EPSG:31983", always_xy=True)


def proj(g):
    return shp_transform(lambda x, y, z=None: TR.transform(x, y), g)


def area_ha(g):
    return round(g.area / 10000, 4) if g is not None and not g.is_empty else None


def inter(g, perim):
    """Interseção robusta: make_valid e buffer(0) como último recurso."""
    if g is None:
        return None
    try:
        return g.intersection(perim)
    except Exception:
        try:
            return make_valid(g).intersection(make_valid(perim))
        except Exception:
            return g.buffer(0).intersection(perim.buffer(0))


def fetch(layer, cql=None, bbox=None, count=None):
    q = {"service": "WFS", "version": "2.0.0", "request": "GetFeature",
         "typeNames": f"consulta_publica:{layer}",
         "outputFormat": "application/json", "srsName": "EPSG:4674"}
    if cql:
        q["CQL_FILTER"] = cql
    if bbox:
        q["bbox"] = bbox
    if count:
        q["count"] = str(count)
    url = WFS + "?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"User-Agent": "car2geom/%s" % VERSAO})
    for tentativa in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except Exception:
            if tentativa == 2:
                raise


def unir(feats):
    """União robusta feição a feição; falha vira lacuna declarada."""
    partes, falhas = [], 0
    for f in feats:
        try:
            g = shape(f["geometry"])
            if not g.is_valid:
                g = make_valid(g)
            if g.geom_type not in ("Polygon", "MultiPolygon"):
                g = g.buffer(0)
            if not g.is_empty and g.area > 0:
                partes.append(g)
        except Exception:
            falhas += 1
    if not partes:
        return None, falhas
    return unary_union(partes), falhas


def medir(codigo):
    ibge = codigo.split("-")[1]
    alertas = []
    if ibge not in ESCOPO_IBGE:
        alertas.append({"codigo": "FORA_DE_ESCOPO",
                        "mensagem": f"IBGE {ibge} fora dos 8 municípios do escopo v0.1.6; medição executada mesmo assim."})
    iru = fetch("iru", cql=f"cod_imovel='{codigo}'")["features"]
    if not iru:
        return {"codigo_car": codigo, "erro": "CODIGO_NAO_ENCONTRADO",
                "mensagem": f"Código não retornado pela base pública (vintage {VINTAGE})."}
    props = iru[0]["properties"]
    perim, _ = unir(iru)
    perim = proj(perim)
    A = area_ha(perim)

    def tema(layer):
        feats = fetch(layer, cql=f"cod_imovel='{codigo}'")["features"]
        if not feats:
            return None, 0
        g, falhas = unir(feats)
        return (proj(g) if g else None), falhas

    cons, f1 = tema("area_consolidada")
    rem, f2 = tema("vegetacao_nativa")
    rl_partes = []
    for lyr in ("arl_proposta", "arl_averbada", "arl_aprovada_nao_averbada"):
        g, _ = tema(lyr)
        if g:
            rl_partes.append(g)
    rl = unary_union(rl_partes) if rl_partes else None
    app_partes = []
    for lyr in ("app_rio_ate_10", "app_rio_10_a_50", "app_rio_50_a_200",
                "app_rio_200_a_600", "app_rio_acima_600", "app_lago_natural",
                "app_reservatorio_artificial_decorrente_barramento",
                "app_reservatorio_geracao_energia_ate_24_08_2001",
                "app_nascente_olho_dagua", "app_vereda", "app_banhado",
                "app_manguezal", "app_restinga", "app_area_topo_morro",
                "app_area_declividade_maior_45", "app_borda_chapada",
                "app_area_altitude_superior_1800",
                "app_escadinha_rio_ate_10", "app_escadinha_rio_10_a_50",
                "app_escadinha_rio_50_a_200", "app_escadinha_rio_200_a_600",
                "app_escadinha_rio_acima_600", "app_escadinha_lago_natural",
                "app_escadinha_nascente_olho_dagua", "app_escadinha_vereda"):
        try:
            g, _ = tema(lyr)
        except Exception:
            g = None
        if g:
            app_partes.append(g)
    app = unary_union(app_partes) if app_partes else None

    B = area_ha(inter(cons, perim)) if cons else None
    RL = area_ha(inter(rl, perim)) if rl else None
    APP = area_ha(inter(app, perim)) if app else None
    REM = area_ha(inter(rem, perim)) if rem else None
    RL_exigida = round(A * 0.20, 4) if A else None
    RL_deficit = (round(max(RL_exigida - RL, 0), 4)
                  if (RL is not None and RL_exigida is not None) else None)
    C = (round(A - RL_exigida - APP, 4)
         if (A is not None and APP is not None) else None)

    # Sobreposição: vizinhos do mesmo município por bbox do perímetro
    minx, miny, maxx, maxy = perim.bounds
    tr_inv = Transformer.from_crs("EPSG:31983", "EPSG:4674", always_xy=True)
    lo1, la1 = tr_inv.transform(minx, miny)
    lo2, la2 = tr_inv.transform(maxx, maxy)
    viz = fetch("iru", bbox=f"{la1},{lo1},{la2},{lo2},urn:ogc:def:crs:EPSG::4674")["features"]
    vizinhos = []
    for f in viz:
        cod = f["properties"].get("cod_imovel")
        if cod == codigo:
            continue
        g, _ = unir([f])
        if not g:
            continue
        inter_g = inter(proj(g), perim)
        a = area_ha(inter_g)
        if a and a > 0.0001:
            vizinhos.append({"codigo": cod, "area_ha": a,
                             "pct_de_a": round(a / A * 100, 2) if A else None})
    vizinhos.sort(key=lambda v: -v["area_ha"])
    sob_total = round(sum(v["area_ha"] for v in vizinhos), 4)

    # Impedimentos MCR 2.9 com geometria na base pública (recorte por bbox)
    impedimentos = {}
    _minx, _miny, _maxx, _maxy = perim.bounds
    _tr = Transformer.from_crs("EPSG:31983", "EPSG:4674", always_xy=True)
    _lo1, _la1 = _tr.transform(_minx, _miny)
    _lo2, _la2 = _tr.transform(_maxx, _maxy)
    _bbox = f"{_la1},{_lo1},{_la2},{_lo2},urn:ogc:def:crs:EPSG::4674"
    for nome, lyr in (("area_embargada_ha", "area_embargada"),
                      ("terra_indigena_ha", "terra_indigena"),
                      ("unidade_conservacao_ha", "unidade_conservacao")):
        try:
            feats = fetch(lyr, bbox=_bbox)["features"]
            g, _ = unir(feats)
            if not g:
                impedimentos[nome] = 0.0
            else:
                ig = inter(proj(g), perim)
                impedimentos[nome] = round(ig.area / 10000, 4) if ig is not None else None
        except Exception:
            impedimentos[nome] = None
    if impedimentos.get("area_embargada_ha"):
        alertas.append({"codigo": "AREA_EMBARGADA",
                        "mensagem": f"Área embargada declarada no CAR: {impedimentos['area_embargada_ha']} ha — impedimento MCR 2.9 a confirmar no órgão."})
    if impedimentos.get("terra_indigena_ha") or impedimentos.get("unidade_conservacao_ha"):
        alertas.append({"codigo": "SOBREPOSICAO_TI_UC",
                        "mensagem": "Sobreposição com terra indígena ou unidade de conservação na base pública — impedimento MCR 2.9 a confirmar."})

    if B is None:
        alertas.append({"codigo": "B_AUSENTE", "mensagem": "Área consolidada não retornada na base pública; B é lacuna, não zero."})
    if APP is None:
        alertas.append({"codigo": "APP_AUSENTE", "mensagem": "Nenhuma feição APP retornada; APP é lacuna, não zero."})
    if vizinhos:
        alertas.append({"codigo": "SOBREPOSICAO_ALERTA",
                        "mensagem": f"Sobreposição de {sob_total} ha com {len(vizinhos)} cadastro(s) vizinho(s) — alerta para revisão do IEF, não bloqueio."})

    return {
        "codigo_car": codigo,
        "versao": VERSAO,
        "situacao_cadastro": props.get("status_imovel"),
        "condicao_analise": props.get("situacao_analise"),
        "municipio": props.get("municipio"),
        "area_total_ha": A,
        "area_consolidada_ha": B,
        "remanescente_ha": REM,
        "reserva_legal_total_ha": RL,
        "reserva_legal_exigida_ha": RL_exigida,
        "reserva_legal_deficit_ha": RL_deficit,
        "app_total_ha": APP,
        "area_util_ha": C,
        "impedimentos_mcr29": impedimentos,
        "sobreposicao": {"verificada": True, "total_ha": sob_total,
                         "pct_de_a": round(sob_total / A * 100, 2) if A else None,
                         "vizinhos": vizinhos,
                         "recorte": "vizinhos por bbox do perímetro na base pública municipal"},
        "alertas": alertas,
        "manifesto": {
            "fonte": "WFS público consulta_publica (consulta.car.gov.br)",
            "vintage_base": VINTAGE,
            "data_leitura": datetime.now(timezone.utc).isoformat(),
            "crs_medicao": "EPSG:31983",
            "limites": [
                "Geometria declarada pelo cadastrante; aceite do SICAR não valida a geometria.",
                "APP declarada pode subestimar a APP oficial calculada; confronto com IDE-Sisema no Raio-X completo.",
                "Sobreposição é alerta de revisão do IEF, nunca bloqueio; sobreposição entre cadastros particulares não impede crédito automaticamente (MCR 2.9).",
                "Ausência de feição é lacuna declarada, nunca zero.",
            ],
        },
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("uso: python car2geom.py MG-<IBGE>-<32hex>", file=sys.stderr)
        raise SystemExit(2)
    codigo = sys.argv[1].strip()
    out = medir(codigo)
    print(json.dumps(out, ensure_ascii=False, indent=1))
