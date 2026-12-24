# -*- coding: utf-8 -*-
"""PAASD NormGate — motor de regras com lastro normativo (MVP v0.1.0).

Princípios (o oposto do agente genérico testado em 12/12/2026):
1. A norma é dado estruturado (normpack JSON), nunca memória do modelo.
2. Toda regra carrega artigo + evidência colada; toda medição devolve manifesto.
3. Lacuna nunca vira padrão silencioso: vira LACUNA declarada.
4. Faixa normativa indefinida (ex.: 15–30 m) é medida nos dois extremos
   e devolvida como PARCIAL, aguardando a decisão competente.
"""
import json
import os

VERSAO = "0.2.6"
AQUI = os.path.dirname(os.path.abspath(__file__))


# Pacotes normativos incluídos no plugin: município -> arquivo.
# O motor é o mesmo; muda o pacote (norma como dado).
NORMPACKS = {
    "saa": "normpack_saa.json",          # Santo Antônio do Amparo/MG
    "perdoes": "normpack_perdoes.json",  # Perdões/MG
}


def municipios_disponiveis():
    """Chaves dos municípios com normpack incluído."""
    return sorted(NORMPACKS)


def carregar_normpack(caminho=None, municipio="saa"):
    """Carrega um normpack pelo município ('saa' ou 'perdoes').

    Um caminho explícito tem precedência sobre o município.
    Município desconhecido levanta ValueError (nunca padrão silencioso).
    """
    if caminho is None:
        if municipio not in NORMPACKS:
            raise ValueError(
                "municipio sem normpack: %r (disponiveis: %s)"
                % (municipio, ", ".join(municipios_disponiveis())))
        caminho = os.path.join(AQUI, NORMPACKS[municipio])
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def regra(pack, regra_id):
    for r in pack["regras"]:
        if r["id"] == regra_id:
            return r
    raise KeyError("regra não encontrada: " + regra_id)


def _normalizar(nome):
    """Normaliza nome de curso p/ casar com o normpack: minúsculas, sem
    acento, sem prefixos ('córrego', 'ribeirão', 'rio') e sem artigos."""
    import unicodedata
    s = unicodedata.normalize("NFKD", (nome or "").strip().lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    for prefixo in ("corrego ", "ribeirao ", "rio ", "da ", "do ", "de "):
        if s.startswith(prefixo):
            s = s[len(prefixo):]
    return s.strip()


def largura_app(pack, nome_curso):
    """Devolve (largura_m, status, nota) para um curso d'água.

    status: VERIFICADO (largura única na norma), PARCIAL (faixa 15–30 m
    pendente de decisão — mede-se o mínimo e reporta-se o máximo),
    LACUNA (curso sem regra no pacote — proibido padrão silencioso).
    O casamento de nomes é normalizado: 'Córrego José Resende' casa com
    a regra 'José Resende'; 'Córrego da Laranjeira' com 'Laranjeira'.
    """
    r = regra(pack, "APP-CURSO")
    alvo = _normalizar(nome_curso)
    faixa = r.get("faixa_indefinida", {})
    if alvo in {_normalizar(c) for c in faixa.get("cursos", [])}:
        return faixa["min_m"], "PARCIAL", faixa["nota"]
    for nome_regra, largura in r["larguras_m"].items():
        if _normalizar(nome_regra) == alvo:
            return largura, "VERIFICADO", r["evidencia"]
    return None, "LACUNA", r["curso_sem_regra"]["nota"]


def medir_app(gleba_layer, hidro_layer, pack):
    """Mede a APP dentro da gleba, curso a curso, com dissolve por largura.

    Retorna manifesto dict: por curso (largura, status, área m²), total
    VERIFICADO, total PARCIAL nos dois extremos, lacunas e gabarito.
    Requer QGIS (processing). Fora do QGIS, levanta RuntimeError.
    """
    try:
        import processing
        from qgis.core import QgsVectorLayer, QgsFeature
    except ImportError as e:
        raise RuntimeError("medir_app requer o ambiente QGIS") from e

    r = regra(pack, "APP-CURSO")
    manifesto = {"regra": "APP-CURSO", "artigo": r["artigo"], "evidencia": r["evidencia"],
                 "cursos": [], "lacunas": [], "total_verificado_m2": 0.0,
                 "parcial_min_m2": 0.0, "parcial_max_m2": 0.0}

    # Diagnóstico da gleba + reprojeção se o CRS diferir do da hidrografia
    # (interseção entre CRS distintos devolve vazio sem erro — 12/12/2026).
    gleba = gleba_layer
    manifesto["gleba"] = {"camada": gleba.name(), "crs": gleba.crs().authid(),
                          "feicoes": gleba.featureCount(),
                          "area_m2": round(sum(f.geometry().area() for f in gleba.getFeatures()), 2)}
    if gleba.crs() != hidro_layer.crs():
        gleba = processing.run("native:reprojectlayer", {
            "INPUT": gleba, "TARGET_CRS": hidro_layer.crs(),
            "OUTPUT": "memory:"})["OUTPUT"]
        manifesto["gleba"]["reprojetada_para"] = hidro_layer.crs().authid()
        manifesto["gleba"]["area_apos_reprojecao_m2"] = round(
            sum(f.geometry().area() for f in gleba.getFeatures()), 2)

    nomes = sorted({(f["noriocomp"] or "").strip() for f in hidro_layer.getFeatures()})
    mapa = _mapa_cocursodag(hidro_layer)
    codigos_sem_curso = sorted({str(f["cocursodag"] or "").strip()
                                for f in hidro_layer.getFeatures()
                                if not (f["noriocomp"] or "").strip()
                                and not _curso_por_codigo(str(f["cocursodag"] or "").strip(), mapa)})
    manifesto["codigos_sem_curso"] = codigos_sem_curso
    for nome in nomes:
        largura, status, nota = largura_app(pack, nome)
        if status == "LACUNA":
            if nome or codigos_sem_curso:
                manifesto["lacunas"].append({"curso": nome or "(sem nome)", "nota": nota})
            continue
        area, diag = _area_buffer_intersect(gleba, hidro_layer, nome, largura, processing, adicionar_ao_projeto=True)
        item = {"curso": nome, "largura_m": largura, "status": status,
                "area_m2": round(area, 2), "nota": nota, "diagnostico": diag}
        if status == "PARCIAL":
            area_max, diag_max = _area_buffer_intersect(
                gleba, hidro_layer, nome, r["faixa_indefinida"]["max_m"], processing)
            item["area_max_m2"] = round(area_max, 2)
            item["diagnostico_max"] = diag_max
            manifesto["parcial_min_m2"] += area
            manifesto["parcial_max_m2"] += area_max
        else:
            manifesto["total_verificado_m2"] += area
        manifesto["cursos"].append(item)

    manifesto["total_verificado_m2"] = round(manifesto["total_verificado_m2"], 2)
    manifesto["parcial_min_m2"] = round(manifesto["parcial_min_m2"], 2)
    manifesto["parcial_max_m2"] = round(manifesto["parcial_max_m2"], 2)
    manifesto["gabarito"] = pack.get("gabaritos", {})
    return manifesto


def _mapa_cocursodag(hidro_layer):
    """cocursodag → nome do curso, a partir dos trechos nomeados.

    Na BHO, trechos de cabeceira vêm com noriocomp vazio e cocursodag
    próprio de tributário (ex.: 8689448682), mas a ottocodificação é
    hierárquica: o código do tributário carrega o código do curso
    principal como prefixo (868944 = Ribeirão do Amparo). A herança é
    por prefixo mais longo. Sem ela, a APP dentro da gleba — que vem
    dos trechos de cabeceira — cai em LACUNA (diagnóstico 12/12/2026:
    os trechos nomeados não cruzam a gleba do caso real de conferência).
    """
    mapa = {}
    for f in hidro_layer.getFeatures():
        nome = (f["noriocomp"] or "").strip()
        codigo = str(f["cocursodag"] or "").strip()
        if nome and codigo and codigo not in mapa:
            mapa[codigo] = nome
    return mapa


def _curso_por_codigo(codigo, mapa):
    """Nome do curso para um cocursodag: exato ou prefixo mais longo."""
    if not codigo:
        return ""
    if codigo in mapa:
        return mapa[codigo]
    candidatos = [c for c in mapa if codigo.startswith(c)]
    if candidatos:
        return mapa[max(candidatos, key=len)]
    return ""


def _filtrar_curso(hidro_layer, nome_curso):
    """Camada em memória só com as feições do curso (filtro em Python,
    sem expressão — extractbyexpression devolveu vazio em 12/12/2026).
    Inclui trechos sem nome cujo cocursodag pertence ao curso."""
    from qgis.core import QgsVectorLayer, QgsFeature

    uri = "LineString?crs=%s" % hidro_layer.crs().authid()
    for campo in hidro_layer.fields():
        uri += "&field=%s:%s" % (campo.name(), "string")
    filtrado = QgsVectorLayer(uri, "curso_tmp", "memory")
    prov = filtrado.dataProvider()
    mapa = _mapa_cocursodag(hidro_layer)
    alvo = _normalizar(nome_curso)
    novas = []
    herdados = 0
    for f in hidro_layer.getFeatures():
        nome_f = (f["noriocomp"] or "").strip()
        codigo = str(f["cocursodag"] or "").strip()
        nome_efetivo = nome_f or _curso_por_codigo(codigo, mapa)
        if _normalizar(nome_efetivo) == alvo:
            if not nome_f:
                herdados += 1
            nf = QgsFeature(filtrado.fields())
            nf.setGeometry(f.geometry())
            nf.setAttributes(f.attributes())
            novas.append(nf)
    prov.addFeatures(novas)
    filtrado.updateExtents()
    return filtrado, herdados


def _area_buffer_intersect(gleba_layer, hidro_layer, nome_curso, largura_m, processing, adicionar_ao_projeto=False):
    """Buffer dissolvido do curso ∩ gleba → (área m², diagnóstico).

    Diagnóstico nunca é silencioso: devolve contagem de feições do curso,
    área do buffer e área da interseção; interseção vazia com buffer
    não-vazio vira erro declarado, não 0.00 mudo.
    """
    from qgis.core import QgsProject

    filtrado, herdados = _filtrar_curso(hidro_layer, nome_curso)
    diag = {"feicoes_curso": filtrado.featureCount(), "trechos_herdados_cocursodag": herdados, "area_buffer_m2": 0.0,
            "area_intersecao_m2": 0.0, "erro": None}
    if diag["feicoes_curso"] == 0:
        diag["erro"] = "nenhuma feição com noriocomp correspondente"
        return 0.0, diag
    buf = processing.run("native:buffer", {
        "INPUT": filtrado, "DISTANCE": float(largura_m), "SEGMENTS": 8,
        "DISSOLVE": True, "OUTPUT": "memory:"})["OUTPUT"]
    diag["area_buffer_m2"] = round(sum(f.geometry().area() for f in buf.getFeatures()), 2)

    # Interseção manual via QgsGeometry (native:intersection devolveu vazio
    # em 12/12/2026 mesmo com CRS e gleba corretos). makeValid nos dois lados.
    from qgis.core import QgsVectorLayer, QgsFeature, QgsProject

    gleba_geoms = [f.geometry().makeValid() for f in gleba_layer.getFeatures()]
    if gleba_geoms:
        bb = gleba_geoms[0].boundingBox()
        diag["bbox_gleba"] = [round(bb.xMinimum(), 1), round(bb.yMinimum(), 1),
                              round(bb.xMaximum(), 1), round(bb.yMaximum(), 1)]
    buf_geoms = [f.geometry() for f in buf.getFeatures()]
    if buf_geoms:
        bb = buf_geoms[0].boundingBox()
        diag["bbox_buffer"] = [round(bb.xMinimum(), 1), round(bb.yMinimum(), 1),
                               round(bb.xMaximum(), 1), round(bb.yMaximum(), 1)]
        diag["tipo_buffer"] = buf_geoms[0].wkbType()
        diag["bboxes_se_tocam"] = any(
            b.boundingBox().intersects(g.boundingBox()) for b in buf_geoms for g in gleba_geoms)
    inter_uri = "MultiPolygon?crs=%s&field=curso:string&field=largura_m:double&field=area_m2:double" % gleba_layer.crs().authid()
    inter = QgsVectorLayer(inter_uri, "inter_tmp", "memory")
    prov = inter.dataProvider()
    novas = []
    for bf in buf.getFeatures():
        bg = bf.geometry().makeValid()
        for gg in gleba_geoms:
            if not bg.boundingBox().intersects(gg.boundingBox()):
                continue
            pedaco = bg.intersection(gg)
            if pedaco and not pedaco.isEmpty() and pedaco.area() > 0:
                nf = QgsFeature(inter.fields())
                nf.setGeometry(pedaco)
                nf.setAttributes([nome_curso, float(largura_m), round(pedaco.area(), 2)])
                novas.append(nf)
    prov.addFeatures(novas)
    inter.updateExtents()
    diag["feicoes_intersecao"] = len(novas)
    diag["area_intersecao_m2"] = round(sum(f.geometry().area() for f in inter.getFeatures()), 2)
    if diag["area_intersecao_m2"] == 0 and diag["area_buffer_m2"] > 0:
        distancias = [b.distance(g) for b in buf_geoms for g in gleba_geoms]
        diag["distancia_min_m"] = round(min(distancias), 2) if distancias else None
        diag["erro"] = ("curso não alcança a gleba — distância mínima buffer×gleba: "
                        "%s m (zero verdadeiro, não falha)" % diag["distancia_min_m"])
    if adicionar_ao_projeto and diag["feicoes_intersecao"] > 0:
        inter.setName("NormGate APP %s %dm" % (nome_curso, largura_m))
        QgsProject.instance().addMapLayer(inter)
    return diag["area_intersecao_m2"], diag


def relatorio_md(manifesto, pack):
    """Relatório assinável: número + artigo + evidência + status."""
    g = manifesto.get("gleba", {})
    linhas = [
        "# NormGate — %s" % pack["municipio"],
        "",
        "Gleba: camada '%s' (%s, %s feições, %.2f m²)%s" % (
            g.get("camada", "?"), g.get("crs", "?"), g.get("feicoes", "?"), g.get("area_m2", 0),
            (" — reprojetada para " + g["reprojetada_para"]) if g.get("reprojetada_para") else ""),
        "",
        "## APP de curso d'água (%s)" % manifesto["artigo"],
        "",
        "> %s" % manifesto["evidencia"],
        "",
    ]
    for c in manifesto["cursos"]:
        linhas.append("- **%s** — %s m (%s): **%.2f m²**" % (
            c["curso"], c["largura_m"], c["status"], c["area_m2"]))
        d = c.get("diagnostico", {})
        linhas.append("  - diagnóstico: %s feições do curso; buffer %.2f m²; interseção %.2f m²%s" % (
            str(d.get("feicoes_curso", "?")) + " (+" + str(d.get("trechos_herdados_cocursodag", 0)) + " herdados por cocursodag)", d.get("area_buffer_m2", 0), d.get("area_intersecao_m2", 0),
            ("; " + d["erro"]) if d.get("erro") else ""))
        if d.get("bbox_buffer"):
            linhas.append("  - bbox buffer %s × bbox gleba %s; bboxes se tocam: %s" % (
                d["bbox_buffer"], d.get("bbox_gleba"), d.get("bboxes_se_tocam")))
        if c["status"] == "PARCIAL":
            linhas.append("  - no extremo de 30 m: %.2f m² — %s" % (c["area_max_m2"], c["nota"]))
    for l in manifesto["lacunas"]:
        linhas.append("- **%s** — LACUNA: %s" % (l["curso"], l["nota"]))
    if manifesto.get("codigos_sem_curso"):
        linhas.append("- cocursodag sem curso resolvido: %s" % ", ".join(manifesto["codigos_sem_curso"]))
    linhas += [
        "",
        "Total VERIFICADO: **%.2f m²** · PARCIAL: %.2f–%.2f m² (aguarda decisão competente)"
        % (manifesto["total_verificado_m2"], manifesto["parcial_min_m2"], manifesto["parcial_max_m2"]),
        "",
    ]
    gabarito = manifesto.get("gabarito", {})
    if "app_15m_m2" in gabarito and "app_30m_m2" in gabarito:
        linhas.append(
            "Gabarito de conferência (caso real de loteamento, 6,4629 ha): "
            "15 m = %.2f m²; 30 m = %.2f m²."
            % (gabarito["app_15m_m2"], gabarito["app_30m_m2"]))
    elif gabarito.get("status"):
        linhas.append("Gabarito de conferência: " + gabarito["status"])
    return "\n".join(linhas)


def autoteste():
    """Autoteste sem QGIS: classifica larguras contra o normpack."""
    pack = carregar_normpack()
    casos = [
        ("Ribeirão do Amparo", 30, "VERIFICADO"),
        ("José Resende", 15, "PARCIAL"),
        ("Córrego José Resende", 15, "PARCIAL"),
        ("Córrego da Laranjeira", 15, "PARCIAL"),
        ("Córrego Desconhecido", None, "LACUNA"),
        ("", None, "LACUNA"),
    ]
    falhas = 0
    for nome, largura_esperada, status_esperado in casos:
        largura, status, _ = largura_app(pack, nome)
        ok = (largura == largura_esperada and status == status_esperado)
        falhas += 0 if ok else 1
        print("%-24s largura=%s status=%s %s" % (nome or "(vazio)", largura, status, "OK" if ok else "FALHA"))
    pack_perdoes = carregar_normpack(municipio="perdoes")
    largura, status, _ = largura_app(pack_perdoes, "Curso sem largura cadastrada")
    ok = (largura is None and status == "LACUNA" and len(pack_perdoes["regras"]) == 32)
    falhas += 0 if ok else 1
    print("%-24s largura=%s status=%s %s" % ("Perdões (pacote)", largura, status, "OK" if ok else "FALHA"))
    try:
        carregar_normpack(municipio="desconhecido")
        falhas += 1
        print("município desconhecido     FALHA (não levantou erro)")
    except ValueError:
        print("município desconhecido     erro nomeado OK")
    print("autoteste:", "APROVADO" if falhas == 0 else "%d falhas" % falhas)
    return falhas == 0


if __name__ == "__main__":
    autoteste()


# ---------------------------------------------------------------------------
# Regras percentuais e de declividade (v0.2.0)
# ---------------------------------------------------------------------------

def _area_dentro(layer, gleba_geoms):
    """Área total das feições da camada dentro da gleba (m²)."""
    total = 0.0
    for f in layer.getFeatures():
        g = f.geometry().makeValid()
        for gg in gleba_geoms:
            if g.boundingBox().intersects(gg.boundingBox()):
                pedaco = g.intersection(gg)
                if pedaco and not pedaco.isEmpty():
                    total += pedaco.area()
    return round(total, 2)


def verificar_percentual(pack, regra_id, gleba_layer, camada_tema):
    """Regra de percentual mínimo sobre a gleba (art. 8º, 9º II, 9º IV)."""
    r = regra(pack, regra_id)
    gleba_geoms = [f.geometry().makeValid() for f in gleba_layer.getFeatures()]
    area_gleba = sum(g.area() for g in gleba_geoms)
    if camada_tema is None:
        return {"regra": regra_id, "artigo": r["artigo"], "evidencia": r["evidencia"],
                "status": "LACUNA", "nota": "camada do tema não carregada no projeto"}
    area_tema = _area_dentro(camada_tema, gleba_geoms)
    pct = round(100.0 * area_tema / area_gleba, 2) if area_gleba else 0.0
    exigido = round(area_gleba * r["minimo_pct"] / 100.0, 2)
    atende = pct >= r["minimo_pct"]
    return {"regra": regra_id, "artigo": r["artigo"], "evidencia": r["evidencia"],
            "status": "VERIFICADO", "area_tema_m2": area_tema, "pct_gleba": pct,
            "minimo_pct": r["minimo_pct"], "exigido_m2": exigido,
            "atende": atende,
            "deficit_m2": 0.0 if atende else round(exigido - area_tema, 2)}


def verificar_declividade_equipamentos(pack, gleba_layer, camada_equip, camada_decliv):
    """Art. 9º, V: ≥15% da superfície de cada área de equipamento com
    declividade ≤15%. camada_decliv: polígonos classificados com campo
    'classe'/'faixa'/'declividade' (ex.: '0-15', '15-30')."""
    r = regra(pack, "EQUIP-DECLIVIDADE")
    base = {"regra": "EQUIP-DECLIVIDADE", "artigo": r["artigo"], "evidencia": r["evidencia"]}
    if camada_equip is None or camada_decliv is None:
        base.update({"status": "LACUNA",
                     "nota": "camada de equipamentos e/ou de declividade não carregada"})
        return base
    campo = None
    for candidato in ("classe", "faixa", "declividade", "classe_declividade"):
        if camada_decliv.fields().indexOf(candidato) >= 0:
            campo = candidato
            break
    if campo is None:
        base.update({"status": "LACUNA",
                     "nota": "camada de declividade sem campo de classe reconhecido"})
        return base
    equip_geoms = [f.geometry().makeValid() for f in camada_equip.getFeatures()]
    area_equip = sum(g.area() for g in equip_geoms)
    area_le15 = 0.0
    for f in camada_decliv.getFeatures():
        rotulo = str(f[campo] or "").replace(" ", "")
        if rotulo.startswith("0-15") or rotulo.startswith("0–15"):
            g = f.geometry().makeValid()
            for eg in equip_geoms:
                if g.boundingBox().intersects(eg.boundingBox()):
                    pedaco = g.intersection(eg)
                    if pedaco and not pedaco.isEmpty():
                        area_le15 += pedaco.area()
    area_le15 = round(area_le15, 2)
    exigido = round(area_equip * r["minimo_pct_superficie"] / 100.0, 2)
    pct = round(100.0 * area_le15 / area_equip, 2) if area_equip else 0.0
    atende = area_le15 >= exigido
    base.update({"status": "VERIFICADO", "area_equipamentos_m2": round(area_equip, 2),
                 "area_le15_m2": area_le15, "pct_superficie": pct,
                 "exigido_m2": exigido, "atende": atende,
                 "deficit_m2": 0.0 if atende else round(exigido - area_le15, 2)})
    return base


def relatorio_regras_md(resultados):
    linhas = ["", "## Demais regras do norm gate", ""]
    for res in resultados:
        linhas.append("### %s (%s) — %s" % (res["regra"], res["artigo"], res["status"]))
        linhas.append("> %s" % res["evidencia"])
        if res["status"] == "LACUNA":
            linhas.append("- LACUNA: %s" % res["nota"])
        elif "pct_gleba" in res:
            linhas.append("- área do tema: %.2f m² (%.2f%% da gleba); exigido %.2f m² (%s%%) → **%s**%s" % (
                res["area_tema_m2"], res["pct_gleba"], res["exigido_m2"], res["minimo_pct"],
                "ATENDE" if res["atende"] else "NÃO ATENDE",
                "" if res["atende"] else "; déficit %.2f m²" % res["deficit_m2"]))
        else:
            linhas.append("- equipamentos: %.2f m²; ≤15%%: %.2f m² (%.2f%% da superfície); exigido %.2f m² → **%s**%s" % (
                res["area_equipamentos_m2"], res["area_le15_m2"], res["pct_superficie"],
                res["exigido_m2"], "ATENDE" if res["atende"] else "NÃO ATENDE",
                "" if res["atende"] else "; déficit %.2f m²" % res["deficit_m2"]))
        linhas.append("")
    return "\n".join(linhas)
