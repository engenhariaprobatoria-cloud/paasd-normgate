# -*- coding: utf-8 -*-
"""NormGate (porte MCP) — motor de regras com lastro normativo.

Porte do normgate_core.py do plugin QGIS PAASD NormGate (v0.2.2) para
Python com shapely, sem QGIS. Os princípios são os mesmos:

1. A norma é dado estruturado (normpack JSON), nunca memória do modelo.
2. Toda regra carrega artigo + evidência colada; toda medição devolve
   manifesto com base de área, camada, CRS, método e limite.
3. Lacuna nunca vira padrão silencioso: vira LACUNA declarada.
4. Faixa normativa indefinida (15–30 m) é medida nos dois extremos e
   devolvida como PARCIAL, aguardando a decisão competente (CODEMA).

Status possíveis: VERIFICADO | PARCIAL | LACUNA.
Toda medição é feita em EPSG:31983 (SIRGAS 2000 / UTM 23S).
"""
import json
import os
import unicodedata

from shapely.geometry import shape as _shape
from shapely.ops import unary_union
from shapely import wkt as _wkt
from shapely.validation import make_valid as _make_valid

VERSAO = "0.1.0-mcp"
CRS_MEDICAO = "EPSG:31983"
AQUI = os.path.dirname(os.path.abspath(__file__))


def carregar_normpack(caminho=None):
    caminho = caminho or os.path.join(AQUI, "normpack_saa.json")
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def regra(pack, regra_id):
    for r in pack["regras"]:
        if r["id"] == regra_id:
            return r
    raise KeyError("regra não encontrada: " + regra_id)


def _normalizar(nome):
    """Normaliza nome de curso p/ casar com o normpack (idêntico ao core)."""
    s = unicodedata.normalize("NFKD", (nome or "").strip().lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    for prefixo in ("corrego ", "ribeirao ", "rio ", "da ", "do ", "de "):
        if s.startswith(prefixo):
            s = s[len(prefixo):]
    return s.strip()


def largura_app(pack, nome_curso):
    """(largura_m, status, nota) — idêntico ao normgate_core."""
    r = regra(pack, "APP-CURSO")
    alvo = _normalizar(nome_curso)
    faixa = r.get("faixa_indefinida", {})
    if alvo in {_normalizar(c) for c in faixa.get("cursos", [])}:
        return faixa["min_m"], "PARCIAL", faixa["nota"]
    for nome_regra, largura in r["larguras_m"].items():
        if _normalizar(nome_regra) == alvo:
            return largura, "VERIFICADO", r["evidencia"]
    return None, "LACUNA", r["curso_sem_regra"]["nota"]


def _reprojetar(geom, crs_entrada):
    """Reprojeta geometria shapely para EPSG:31983 quando necessário."""
    crs = (crs_entrada or CRS_MEDICAO).upper().replace(" ", "")
    if crs in ("EPSG:31983", "31983"):
        return geom, False
    from pyproj import Transformer
    from shapely.ops import transform as _transform
    tr = Transformer.from_crs(crs, CRS_MEDICAO, always_xy=True)
    return _transform(tr.transform, geom), True


def _ler_geom(wkt_texto, crs_entrada):
    g = _wkt.loads(wkt_texto)
    g, reprojetada = _reprojetar(g, crs_entrada)
    if not g.is_valid:
        g = _make_valid(g)
    return g, reprojetada


def _base_resposta(pack, r, status):
    fonte = next((f["nome"] for f in pack.get("fontes", []) if f["id"] == r.get("fonte")), r.get("fonte"))
    return {
        "ferramenta": "normgate_check",
        "normpack": {"municipio": pack.get("municipio"), "versao": pack.get("versao")},
        "regra": r["id"],
        "tema": r.get("tema"),
        "artigo": r["artigo"],
        "fonte_normativa": fonte,
        "evidencia_legal": r["evidencia"],
        "status": status,
        "crs_medicao": CRS_MEDICAO,
    }


def _lacuna(pack, r, falta, como_resolver):
    resp = _base_resposta(pack, r, "LACUNA")
    resp["lacuna"] = {"evidencia_que_falta": falta, "como_resolver": como_resolver}
    resp["metodo"] = "nenhuma medição executada: sem a camada/regra necessária, " \
                     "o motor declara a lacuna em vez de aplicar padrão silencioso"
    resp["limite"] = "resultado não utilizável como opinião até a lacuna ser fechada"
    return resp


# ---------------------------------------------------------------------------
# APP-CURSO
# ---------------------------------------------------------------------------

def _mapa_cocursodag(hidro):
    """cocursodag → nome do curso (herança por prefixo mais longo, como no core)."""
    mapa = {}
    for h in hidro:
        nome = (h.get("nome") or "").strip()
        codigo = str(h.get("cocursodag") or "").strip()
        if nome and codigo and codigo not in mapa:
            mapa[codigo] = nome
    return mapa


def _curso_por_codigo(codigo, mapa):
    if not codigo:
        return ""
    if codigo in mapa:
        return mapa[codigo]
    candidatos = [c for c in mapa if codigo.startswith(c)]
    return mapa[max(candidatos, key=len)] if candidatos else ""


def _area_buffer_intersect(gleba, linhas, largura_m):
    """Buffer dissolvido (resolution=8, como SEGMENTS=8 do QGIS) ∩ gleba."""
    if not linhas:
        return 0.0, {"feicoes_curso": 0, "area_buffer_m2": 0.0,
                     "area_intersecao_m2": 0.0, "erro": "nenhuma feição do curso"}
    buf = unary_union([ln.buffer(float(largura_m), resolution=8) for ln in linhas])
    inter = buf.intersection(gleba)
    diag = {"feicoes_curso": len(linhas),
            "area_buffer_m2": round(buf.area, 2),
            "area_intersecao_m2": round(inter.area, 2),
            "erro": None}
    if inter.area == 0 and buf.area > 0:
        diag["distancia_min_m"] = round(buf.distance(gleba), 2)
        diag["erro"] = ("curso não alcança a gleba — distância mínima buffer×gleba: "
                        "%s m (zero verdadeiro, não falha)" % diag["distancia_min_m"])
    return inter.area, diag


def verificar_app_curso(pack, gleba_wkt, hidro, crs_entrada=CRS_MEDICAO):
    r = regra(pack, "APP-CURSO")
    if not gleba_wkt:
        return _lacuna(pack, r, "geometria da gleba (gleba_wkt)",
                       "apresentar o polígono da gleba em WKT, EPSG:31983 ou com crs_entrada declarado")
    if not hidro:
        return _lacuna(pack, r, "camada de hidrografia (hidro: nome + WKT por trecho)",
                       "apresentar a hidrografia (ex.: BHO/ANA) com nome do curso por trecho; "
                       "sem ela não há APP a medir e nenhum buffer padrão é aplicado")
    gleba, reproj = _ler_geom(gleba_wkt, crs_entrada)
    mapa = _mapa_cocursodag(hidro)
    por_curso = {}
    codigos_sem_curso = set()
    for h in hidro:
        nome = (h.get("nome") or "").strip()
        codigo = str(h.get("cocursodag") or "").strip()
        nome_efetivo = nome or _curso_por_codigo(codigo, mapa)
        if not nome_efetivo:
            if codigo:
                codigos_sem_curso.add(codigo)
            continue
        linha, _ = _ler_geom(h["wkt"], crs_entrada)
        por_curso.setdefault(nome_efetivo, []).append(linha)

    cursos, lacunas = [], []
    total_verificado = parcial_min = parcial_max = 0.0
    for nome in sorted(por_curso):
        largura, status, nota = largura_app(pack, nome)
        if status == "LACUNA":
            lacunas.append({"curso": nome, "nota": nota,
                            "como_resolver": "incluir a regra do curso no normpack com artigo e "
                                             "evidência, ou apresentar a decisão competente sobre a largura"})
            continue
        area, diag = _area_buffer_intersect(gleba, por_curso[nome], largura)
        item = {"curso": nome, "largura_m": largura, "status": status,
                "area_m2": round(area, 2), "nota": nota, "diagnostico": diag}
        if status == "PARCIAL":
            area_max, diag_max = _area_buffer_intersect(
                gleba, por_curso[nome], r["faixa_indefinida"]["max_m"])
            item["area_max_m2"] = round(area_max, 2)
            item["diagnostico_max"] = diag_max
            parcial_min += area
            parcial_max += area_max
        else:
            total_verificado += area
        cursos.append(item)
    for codigo in sorted(codigos_sem_curso):
        lacunas.append({"curso": "(cocursodag %s sem curso resolvido)" % codigo,
                        "nota": r["curso_sem_regra"]["nota"],
                        "como_resolver": "identificar o curso do trecho (nome/cocursodag) na camada de hidrografia"})

    if lacunas and not cursos:
        status_geral = "LACUNA"
    elif lacunas or parcial_min > 0 or parcial_max > 0:
        status_geral = "PARCIAL"
    else:
        status_geral = "VERIFICADO"

    resp = _base_resposta(pack, r, status_geral)
    resp.update({
        "base_area": {"gleba_m2": round(gleba.area, 2),
                      "camada_gleba": "gleba_wkt (entrada da chamada)",
                      "camada_hidro": "hidro (entrada da chamada, %d trechos)" % len(hidro),
                      "reprojetado_para_31983": reproj},
        "metodo": "buffer por curso com a largura do normpack (dissolvido, resolution=8) "
                  "intersectado com a gleba; faixa 15–30 m medida nos dois extremos; "
                  "trechos de cabeceira herdam o curso por prefixo de cocursodag",
        "cursos": cursos,
        "lacunas": lacunas,
        "total_verificado_m2": round(total_verificado, 2),
        "parcial_min_m2": round(parcial_min, 2),
        "parcial_max_m2": round(parcial_max, 2),
        "limite": "APP medida sobre a hidrografia apresentada; a largura PARCIAL aguarda "
                  "decisão do CODEMA; curso sem regra no normpack não recebe largura presumida",
        "gabarito_referencia": pack.get("gabaritos", {}),
    })
    return resp


# ---------------------------------------------------------------------------
# Regras percentuais e de declividade
# ---------------------------------------------------------------------------

def verificar_percentual(pack, regra_id, gleba_wkt, tema_wkt, crs_entrada=CRS_MEDICAO):
    r = regra(pack, regra_id)
    if not gleba_wkt:
        return _lacuna(pack, r, "geometria da gleba (gleba_wkt)",
                       "apresentar o polígono da gleba em WKT")
    if not tema_wkt:
        return _lacuna(pack, r, "camada do tema (%s)" % r.get("tema"),
                       "apresentar o polígono do tema em WKT; sem a camada, o percentual não é presumido")
    gleba, reproj = _ler_geom(gleba_wkt, crs_entrada)
    tema, _ = _ler_geom(tema_wkt, crs_entrada)
    area_gleba = gleba.area
    area_tema = tema.intersection(gleba).area
    pct = round(100.0 * area_tema / area_gleba, 2) if area_gleba else 0.0
    exigido = round(area_gleba * r["minimo_pct"] / 100.0, 2)
    atende = pct >= r["minimo_pct"]
    resp = _base_resposta(pack, r, "VERIFICADO")
    resp.update({
        "base_area": {"gleba_m2": round(area_gleba, 2), "camada_tema": "tema_wkt (entrada da chamada)",
                      "reprojetado_para_31983": reproj},
        "metodo": "área do tema dentro da gleba (interseção) ÷ área da gleba, em EPSG:31983",
        "area_tema_m2": round(area_tema, 2), "pct_gleba": pct,
        "minimo_pct": r["minimo_pct"], "exigido_m2": exigido, "atende": atende,
        "deficit_m2": 0.0 if atende else round(exigido - area_tema, 2),
        "limite": "percentual sobre a gleba apresentada; a gleba é a base declarada da chamada",
    })
    return resp


def verificar_declividade_equipamentos(pack, equipamentos_wkt, classes_declividade,
                                       crs_entrada=CRS_MEDICAO):
    r = regra(pack, "EQUIP-DECLIVIDADE")
    if not equipamentos_wkt or not classes_declividade:
        falta = []
        if not equipamentos_wkt:
            falta.append("polígonos das áreas de equipamento (equipamentos_wkt)")
        if not classes_declividade:
            falta.append("polígonos classificados de declividade (classes_declividade)")
        return _lacuna(pack, r, "; ".join(falta),
                       "apresentar equipamentos e classes de declividade (ex.: saída do geozonal_declivity "
                       "vetorizada); sem as camadas, o art. 9º, V não é presumido")
    equip, reproj = _ler_geom(equipamentos_wkt, crs_entrada)
    area_equip = equip.area
    area_le15 = 0.0
    classes_lidas = []
    for c in classes_declividade:
        rotulo = str(c.get("classe") or "").replace(" ", "")
        classes_lidas.append(rotulo)
        if rotulo.startswith("0-15") or rotulo.startswith("0–15"):
            g, _ = _ler_geom(c["wkt"], crs_entrada)
            area_le15 += g.intersection(equip).area
    if not any(x.startswith("0-15") or x.startswith("0–15") for x in classes_lidas):
        return _lacuna(pack, r, "classe de declividade 0–15% entre as classes apresentadas",
                       "apresentar a classificação com a faixa 0–15% identificável")
    area_le15 = round(area_le15, 2)
    exigido = round(area_equip * r["minimo_pct_superficie"] / 100.0, 2)
    pct = round(100.0 * area_le15 / area_equip, 2) if area_equip else 0.0
    atende = area_le15 >= exigido
    resp = _base_resposta(pack, r, "VERIFICADO")
    resp.update({
        "base_area": {"equipamentos_m2": round(area_equip, 2),
                      "camadas": "equipamentos_wkt + classes_declividade (entradas da chamada)",
                      "reprojetado_para_31983": reproj},
        "metodo": "superfície dos equipamentos com declividade ≤15% (interseção com a classe 0–15) "
                  "÷ superfície total dos equipamentos, em EPSG:31983",
        "area_equipamentos_m2": round(area_equip, 2), "area_le15_m2": area_le15,
        "pct_superficie": pct, "exigido_m2": exigido, "atende": atende,
        "deficit_m2": 0.0 if atende else round(exigido - area_le15, 2),
        "limite": "a classe 0–15 vem da classificação apresentada; a qualidade do DEM/classificação "
                  "é responsabilidade da camada de entrada",
        "gabarito_referencia": pack.get("gabaritos", {}),
    })
    return resp


def verificar_declividade_gleba(pack, areas_por_faixa):
    """DECLIVIDADE-GLEBA a partir das áreas por faixa (ex.: saída do geozonal).

    areas_por_faixa: {"0-15": m2, "15-30": m2, "30-35": m2, "35-45": m2, "45+": m2}
    """
    r = regra(pack, "DECLIVIDADE-GLEBA")
    if not areas_por_faixa:
        return _lacuna(pack, r, "áreas por faixa de declividade da gleba (areas_por_faixa)",
                       "medir as faixas com geozonal_declivity sobre o DEM da gleba e apresentar as áreas")
    total = sum(float(v) for v in areas_por_faixa.values())
    acima35 = sum(float(v) for k, v in areas_por_faixa.items()
                   if k.replace(" ", "") in ("35-45", "45+", ">35", "acima-35"))
    faixa3035 = float(areas_por_faixa.get("30-35", 0.0))
    if acima35 > 0:
        status, atende = "VERIFICADO", False
        nota = "há superfície acima de 35%% (%.2f m²): sem exceção no Anexo VI, item 7" % acima35
    elif faixa3035 > 0:
        status, atende = "PARCIAL", None
        nota = ("superfície de 30–35%% (%.2f m²) só com laudo geotécnico + ART — "
                "documento a apresentar" % faixa3035)
    else:
        status, atende = "VERIFICADO", True
        nota = "toda a superfície até 30%"
    resp = _base_resposta(pack, r, status)
    resp.update({
        "base_area": {"gleba_m2": round(total, 2), "camada": "areas_por_faixa (entrada da chamada)"},
        "metodo": "leitura das faixas do Anexo VI, item 7 sobre as áreas apresentadas",
        "areas_por_faixa_m2": {k: round(float(v), 2) for k, v in areas_por_faixa.items()},
        "area_30_35_m2": round(faixa3035, 2), "area_acima_35_m2": round(acima35, 2),
        "atende": atende, "nota": nota,
        "limite": "as áreas por faixa vêm da medição apresentada (DEM e método declarados na chamada de origem)",
    })
    return resp


def normgate_check(args):
    pack = carregar_normpack(args.get("normpack_path"))
    regra_id = args.get("regra_id")
    if not regra_id:
        return {"ferramenta": "normgate_check", "status": "LACUNA",
                "lacuna": {"evidencia_que_falta": "regra_id",
                           "como_resolver": "informar uma regra do normpack: " +
                                            ", ".join(r["id"] for r in pack["regras"])},
                "crs_medicao": CRS_MEDICAO}
    try:
        r = regra(pack, regra_id)
    except KeyError:
        return {"ferramenta": "normgate_check", "status": "LACUNA",
                "lacuna": {"evidencia_que_falta": "regra '%s' não existe no normpack SAA v%s"
                                                  % (regra_id, pack.get("versao")),
                           "como_resolver": "usar uma regra existente ou incluir a regra no normpack "
                                            "com artigo e evidência colados"},
                "regras_disponiveis": [x["id"] for x in pack["regras"]],
                "crs_medicao": CRS_MEDICAO}
    crs = args.get("crs_entrada", CRS_MEDICAO)
    if regra_id == "APP-CURSO":
        return verificar_app_curso(pack, args.get("gleba_wkt"), args.get("hidro"), crs)
    if r.get("tipo") == "percentual_minimo":
        return verificar_percentual(pack, regra_id, args.get("gleba_wkt"), args.get("tema_wkt"), crs)
    if regra_id == "EQUIP-DECLIVIDADE":
        return verificar_declividade_equipamentos(
            pack, args.get("equipamentos_wkt"), args.get("classes_declividade"), crs)
    if regra_id == "DECLIVIDADE-GLEBA":
        return verificar_declividade_gleba(pack, args.get("areas_por_faixa"))
    return _lacuna(pack, r, "tipo de regra sem avaliador neste pacote: %s" % r.get("tipo"),
                   "implementar o avaliador da regra com artigo e evidência")
