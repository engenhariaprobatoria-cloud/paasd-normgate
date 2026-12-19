# -*- coding: utf-8 -*-
"""Ferramentas MCP car2geom_measure e geozonal_declivity.

car2geom_measure: tríade A/B/C + sobreposição por vizinho e total,
usando o motor do car2geom v0.1.5 (vendorizado em car2geom.py).
Sobreposição é medida e reportada como alerta — nunca bloqueio
(decisão de 06/12/2026: não há base legal para travar por percentual;
a revisão é do IEF e o aceite do SICAR não valida a geometria).

geozonal_declivity: classes de declividade sobre DEM, usando
declive()/classes() do geozonal v1.2.3 (vendorizado em geozonal.py).
Sem DEM, devolve LACUNA declarada — nunca DEM sintético silencioso.

Toda medição em EPSG:31983, com base de área, camada, método e limite.
"""
import os

from . import car2geom as _c2g
from . import geozonal as _gz

CRS_MEDICAO = "EPSG:31983"


def _geom_de_wkt(wkt_texto, crs_entrada):
    epsg = 31983
    crs = str(crs_entrada or CRS_MEDICAO).upper().replace("EPSG:", "").strip()
    try:
        epsg = int(crs)
    except ValueError:
        epsg = 31983
    g = _c2g.Geometria.de_wkt(wkt_texto, epsg=epsg)
    if epsg != _c2g.EPSG_DESTINO:
        g = g.reprojetar(_c2g.EPSG_DESTINO)
    return g


def car2geom_measure(args):
    crs = args.get("crs_entrada", CRS_MEDICAO)
    base = {"ferramenta": "car2geom_measure", "crs_medicao": CRS_MEDICAO,
            "motor_geometria": _c2g.motor_ativo(), "car2geom_versao": _c2g.VERSAO}

    temas = []
    perimetro = None
    origem = None
    if args.get("zip_path"):
        if not os.path.exists(args["zip_path"]):
            base.update({"status": "LACUNA",
                         "lacuna": {"evidencia_que_falta": "ZIP de feições do SICAR em %s" % args["zip_path"],
                                    "como_resolver": "apresentar o ZIP de feições baixado do SICAR "
                                                     "(GeoJSON dentro do ZIP é lido sem GDAL)"}})
            return base
        registros = _c2g.carregar_zip_sicar(args["zip_path"])
        for reg in registros:
            if reg.get("classe") == "perimetro" and perimetro is None:
                perimetro = reg["geometria"].reprojetar(_c2g.EPSG_DESTINO)
            else:
                temas.append(reg)
        origem = "ZIP de feições do SICAR (modo offline)"
    if args.get("perimetro_wkt"):
        perimetro = _geom_de_wkt(args["perimetro_wkt"], crs)
        origem = "WKT apresentado na chamada"
    for t in args.get("temas") or []:
        temas.append({
            "tema": t.get("tema"), "classe": _c2g._classificar_tema(t.get("tema") or ""),
            "area_declarada_ha": t.get("area_declarada_ha"),
            "camada": t.get("camada") or "temas (entrada da chamada)",
            "geometria": _geom_de_wkt(t["wkt"], crs),
        })

    if perimetro is None:
        base.update({"status": "LACUNA",
                     "lacuna": {"evidencia_que_falta": "perímetro do imóvel (perimetro_wkt ou zip_path)",
                                "como_resolver": "apresentar o perímetro do CAR em WKT ou o ZIP de feições do SICAR"}})
        return base

    triade, temas_medidos, alertas = _c2g.medir_triade(perimetro, temas)

    vizinhos = []
    for v in args.get("vizinhos") or []:
        vizinhos.append((v.get("codigo_car"), _geom_de_wkt(v["wkt"], crs), v.get("propriedades") or {}))
    if vizinhos:
        sobreposicao = _c2g._medir_sobreposicao(perimetro, vizinhos)
        for reg in sobreposicao.get("vizinhos", []):
            reg.pop("geometria_interseccao", None)
    else:
        sobreposicao = {"verificada": False,
                        "motivo": "nenhum vizinho apresentado na chamada (vizinhos vazio) — "
                                  "sobreposição não verificada, não presumida zero",
                        "total_ha": None, "total_pct_A": None, "vizinhos": []}

    b_ausente = any(a.get("codigo") == "B_AUSENTE" for a in alertas)
    status = "PARCIAL" if (b_ausente or not sobreposicao.get("verificada")) else "VERIFICADO"

    base.update({
        "status": status,
        "base_area": {"A_ha": triade.get("area_total_ha"), "origem_perimetro": origem,
                      "camadas_temas": [t.get("camada") for t in temas]},
        "metodo": "tríade do car2geom v0.1.5: A = área do perímetro em EPSG:31983; "
                  "B = área consolidada declarada (tema); C = A − RL legal (20% de A) − APP; "
                  "sobreposição = interseção geométrica por vizinho",
        "triade": triade,
        "temas_medidos": temas_medidos,
        "sobreposicao": sobreposicao,
        "alertas": alertas,
        "regra_sobreposicao": "sobreposição é medida e reportada por vizinho e no total "
                              "(ha e % de A) como alerta para revisão do IEF — nunca bloqueio da análise",
        "limite": "B e C dependem dos temas apresentados; tema ausente não é inventado "
                  "(B ausente vira B=null com alerta, C segue calculado)",
    })
    return base


def geozonal_declivity(args):
    base = {"ferramenta": "geozonal_declivity", "crs_medicao": CRS_MEDICAO,
            "geozonal_versao": _gz.VERSAO}
    dem = args.get("dem")
    if dem is None:
        base.update({"status": "LACUNA",
                     "lacuna": {"evidencia_que_falta": "modelo digital de elevação (dem: grade de cotas)",
                                "como_resolver": "apresentar o DEM (grade numérica + tamanho do pixel em metros, "
                                                 "EPSG:31983); sem DEM não há declividade e nenhum DEM "
                                                 "sintético é substituído em silêncio"}})
        return base
    import numpy as np
    from shapely import wkt as _wkt
    from shapely.geometry import Point

    dem_arr = np.array(dem, dtype="float64")
    if dem_arr.ndim != 2 or dem_arr.size == 0:
        base.update({"status": "LACUNA",
                     "lacuna": {"evidencia_que_falta": "dem como grade 2D não vazia",
                                "como_resolver": "apresentar dem como lista de linhas de cotas"}})
        return base
    pixel = float(args.get("pixel_m") or 0)
    if pixel <= 0:
        base.update({"status": "LACUNA",
                     "lacuna": {"evidencia_que_falta": "tamanho do pixel em metros (pixel_m)",
                                "como_resolver": "informar pixel_m do DEM; sem ele a declividade não tem escala"}})
        return base
    origem_x = float(args.get("origem_x") or 0.0)
    origem_y = float(args.get("origem_y") or 0.0)
    altura, largura = dem_arr.shape
    grade = _gz.Grade(dem=dem_arr, x0=origem_x, y1=origem_y, dx=pixel, dy=-pixel,
                      epsg=31983, fonte="dem (entrada da chamada MCP)")

    # Máscara: centro de pixel dentro do polígono (ou grade inteira sem polígono).
    mascara_arr = np.ones(dem_arr.shape, dtype=bool)
    area_vetorial = None
    if args.get("poligono_wkt"):
        pol = _wkt.loads(args["poligono_wkt"])
        xs = origem_x + (np.arange(largura) + 0.5) * pixel
        ys = origem_y - (np.arange(altura) + 0.5) * pixel
        xx, yy = np.meshgrid(xs, ys)
        from shapely import contains_xy
        mascara_arr = contains_xy(pol, xx, yy)
        area_vetorial = round(pol.area, 2)
    n_masc = int(mascara_arr.sum())
    if n_masc == 0:
        base.update({"status": "LACUNA",
                     "lacuna": {"evidencia_que_falta": "polígono com interseção sobre a grade do DEM",
                                "como_resolver": "conferir poligono_wkt, origem_x/origem_y e pixel_m (EPSG:31983)"}})
        return base
    area_raster = n_masc * pixel * pixel
    area_vet = area_vetorial if area_vetorial is not None else area_raster
    resultado_mascara = _gz.ResultadoMascara(
        mascara=mascara_arr, n_px=n_masc,
        area_raster=area_raster, area_vetorial=area_vet,
        erro_rel=abs(area_raster - area_vet) / area_vet if area_vet else 0.0,
        erro_m2=abs(area_raster - area_vet),
        janela=(0, largura - 1, 0, altura - 1),
        motor="centro-de-pixel (shapely contains_xy)", segundos=0.0, epsg=31983)
    sigma = float(args["sigma_m"]) if args.get("sigma_m") is not None else 3.0
    res_declive = _gz.declive(grade, sigma=sigma, mascara=resultado_mascara)
    cortes = tuple(float(c) for c in (args.get("cortes_pct") or [15.0, 30.0, 35.0]))
    res_classes = _gz.classes(res_declive.campo, resultado_mascara, grade, cortes=cortes)

    cobertura = res_classes.cobertura
    status = "VERIFICADO" if cobertura >= 0.999 else "PARCIAL"
    base.update({
        "status": status,
        "base_area": {"area_mascara_m2": round(res_classes.area_mascara, 2),
                      "area_vetorial_m2": area_vetorial,
                      "pixel_m": pixel, "grade_px": [int(largura), int(altura)],
                      "camada": "dem + poligono_wkt (entradas da chamada)"},
        "metodo": "geozonal v1.2.3: filtro gaussiano (sigma %.1f m) + gradiente por eixo; "
                  "classes por centro de pixel dentro da máscara; cobertura conferida contra a máscara" % sigma,
        "declividade": {"mediana_pct": round(res_declive.mediana, 2),
                        "p90_pct": round(res_declive.p90, 2),
                        "min_pct": round(res_declive.minimo, 2),
                        "max_pct": round(res_declive.maximo, 2)},
        "classes": {"areas_m2": {k: round(v, 2) for k, v in res_classes.areas.items()},
                    "percentuais": {k: round(v, 2) for k, v in res_classes.percentuais.items()},
                    "cortes_pct": list(cortes)},
        "cobertura": round(cobertura, 4),
        "area_sem_dado_m2": round(res_classes.area_sem_dado, 2),
        "limite": "declividade é função do DEM e do sigma apresentados; pixel grande suaviza o relevo "
                  "(sigma em metros deve ser lido com o pixel_m)",
        "evidencia_legal_relacionada": "LC 2.007/2021, art. 9º, V (≥15% da superfície de cada equipamento "
                                       "com declividade ≤15%) e art. 4º, VII + Anexo VI, item 7 (30–35% só com "
                                       "laudo geotécnico + ART; acima de 35% sem exceção) — avaliação normativa "
                                       "pela ferramenta normgate_check",
    })
    return base
