# -*- coding: utf-8 -*-
"""Testes do pacote PAASD MCP.

Critérios cobertos:
(a) NormGate reproduz o gabarito da APP do Ribeirão do Amparo dentro da
    tolerância aceita (Δ ≤ 0,5% contra 9.651,43 m²), com status e artigo —
    fixture real local (gleba DEC-001 + hidrografia BHO) quando disponível
    em PAASD_GABARITO_DIR ou no caminho padrão do workspace; fixture
    sintética com valor analítico exato sempre roda.
(b) Chamada sem a camada necessária devolve LACUNA declarada, sem padrão
    silencioso (APP sem hidrografia; curso sem regra; geozonal sem DEM).
(c) car2geom reporta sobreposição por vizinho e no total (ha e % de A),
    sem bloquear — fixture sintética.
(d) Art. 9º, V reproduz o gabarito público (déficit 296,14 m²).
(e) Protocolo MCP: initialize → tools/list → tools/call via stdio.

Nenhuma geometria de cliente entra no pacote: a fixture real do gabarito
é lida do disco local de quem testa e nunca é copiada para o pacote.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from paasd_mcp.normgate import normgate_check
from paasd_mcp.tools import car2geom_measure, geozonal_declivity

FALHAS = []


def checar(nome, condicao, detalhe=""):
    print("%-58s %s %s" % (nome, "OK" if condicao else "FALHA", detalhe))
    if not condicao:
        FALHAS.append(nome)


# --- (a1) APP sintética com valor analítico exato ---------------------------
# Gleba 200×100 m; Ribeirão do Amparo (30 m) atravessa a gleba de lado a
# lado na horizontal: buffer ∩ gleba = 200 × 60 = 12.000,00 m² exatos.
gleba = "POLYGON((0 0, 200 0, 200 100, 0 100, 0 0))"
rio = "LINESTRING(-50 50, 250 50)"
r = normgate_check({"regra_id": "APP-CURSO", "gleba_wkt": gleba,
                    "hidro": [{"nome": "Ribeirão do Amparo", "wkt": rio}]})
checar("APP sintética: status VERIFICADO", r["status"] == "VERIFICADO", r["status"])
checar("APP sintética: artigo citado", r["artigo"] == "Art. 6º", r["artigo"])
checar("APP sintética: área 12.000,00 m²",
       abs(r["total_verificado_m2"] - 12000.0) < 0.5, str(r["total_verificado_m2"]))

# --- (a2) Gabarito real Ecoville (local, fora do pacote) --------------------
gabarito_dir = os.environ.get(
    "PAASD_GABARITO_DIR",
    os.path.expanduser("~/workspace/your_files/normas_saa"))
gleba_path = os.path.join(gabarito_dir, "gleba_dec001_31983.geojson")
hidro_path = os.path.join(gabarito_dir, "hidro_bho_ecoville_31983.geojson")
if os.path.exists(gleba_path) and os.path.exists(hidro_path):
    from shapely.geometry import shape
    g = json.load(open(gleba_path, encoding="utf-8"))
    gleba_wkt = shape(g["features"][0]["geometry"]).wkt
    h = json.load(open(hidro_path, encoding="utf-8"))
    hidro = [{"nome": f["properties"].get("noriocomp") or "",
              "cocursodag": str(f["properties"].get("cocursodag") or ""),
              "wkt": shape(f["geometry"]).wkt} for f in h["features"]]
    r = normgate_check({"regra_id": "APP-CURSO", "gleba_wkt": gleba_wkt, "hidro": hidro})
    app_ribeirao = next((c for c in r["cursos"] if "Amparo" in c["curso"]), None)
    gabarito = 9651.43
    medido = app_ribeirao["area_m2"] if app_ribeirao else None
    delta = abs(medido - gabarito) / gabarito * 100 if medido else None
    checar("Gabarito APP Ribeirão: curso encontrado VERIFICADO",
           app_ribeirao is not None and app_ribeirao["status"] == "VERIFICADO",
           str(app_ribeirao and app_ribeirao["status"]))
    checar("Gabarito APP Ribeirão: Δ ≤ 0,5% de 9.651,43 m²",
           delta is not None and delta <= 0.5,
           "medido=%s Δ=%s%%" % (medido, round(delta, 3) if delta is not None else None))
    print("    (referência do plugin QGIS: 9.648,19 m²; gabarito de medição: 9.651,43 m²)")
else:
    print("Gabarito real: fixture local ausente — teste pulado (defina PAASD_GABARITO_DIR)")

# --- (d) Art. 9º, V — gabarito público --------------------------------------
# Equipamentos 3.701,95 m²; classe 0–15 cobre 259,15 m² → exigido 555,29;
# déficit 296,14 m² (números públicos do normpack).
equip = "POLYGON((0 0, 100 0, 100 37.0195, 0 37.0195, 0 0))"  # 3.701,95 m²
classe_le15 = "POLYGON((0 0, 100 0, 100 2.5915, 0 2.5915, 0 0))"  # 259,15 m²
classe_1530 = "POLYGON((0 2.5915, 100 2.5915, 100 37.0195, 0 37.0195, 0 2.5915))"
r = normgate_check({"regra_id": "EQUIP-DECLIVIDADE", "equipamentos_wkt": equip,
                    "classes_declividade": [{"classe": "0-15", "wkt": classe_le15},
                                            {"classe": "15-30", "wkt": classe_1530}]})
checar("Art. 9º, V: status VERIFICADO", r["status"] == "VERIFICADO", r["status"])
checar("Art. 9º, V: déficit 296,14 m²", abs(r["deficit_m2"] - 296.14) < 0.05,
       str(r["deficit_m2"]))
checar("Art. 9º, V: NÃO ATENDE", r["atende"] is False)

# --- (b) LACUNAs declaradas --------------------------------------------------
r = normgate_check({"regra_id": "APP-CURSO", "gleba_wkt": gleba})
checar("LACUNA: APP sem hidrografia", r["status"] == "LACUNA" and "hidrografia" in r["lacuna"]["evidencia_que_falta"])
r = normgate_check({"regra_id": "APP-CURSO", "gleba_wkt": gleba,
                    "hidro": [{"nome": "Córrego Sem Regra", "wkt": rio}]})
checar("LACUNA: curso sem regra não vira 30 m",
       r["status"] == "LACUNA" and r["total_verificado_m2"] == 0.0 and len(r["lacunas"]) == 1)
r = normgate_check({"regra_id": "APP-CURSO", "gleba_wkt": gleba,
                    "hidro": [{"nome": "Córrego José Resende", "wkt": rio}]})
checar("PARCIAL: faixa 15–30 m medida nos dois extremos",
       r["status"] == "PARCIAL" and abs(r["parcial_min_m2"] - 6000.0) < 0.5
       and abs(r["parcial_max_m2"] - 12000.0) < 0.5,
       "%s–%s" % (r["parcial_min_m2"], r["parcial_max_m2"]))
r = geozonal_declivity({"pixel_m": 5})
checar("LACUNA: geozonal sem DEM", r["status"] == "LACUNA")

# --- (c) car2geom: tríade + sobreposição sem bloqueio -----------------------
# A = 100 ha (1000×1000 m); vizinho sobrepõe 25 ha (25% de A).
perimetro = "POLYGON((0 0, 1000 0, 1000 1000, 0 1000, 0 0))"
consolidada = "POLYGON((0 0, 500 0, 500 1000, 0 1000, 0 0))"      # 50 ha
rl = "POLYGON((500 0, 1000 0, 1000 400, 500 400, 500 0))"          # 20 ha
app = "POLYGON((500 400, 1000 400, 1000 600, 500 600, 500 400))"    # 10 ha
vizinho = "POLYGON((750 0, 1250 0, 1250 1000, 750 1000, 750 0))"    # ∩ = 25 ha
r = car2geom_measure({
    "perimetro_wkt": perimetro,
    "temas": [{"tema": "Área Consolidada", "wkt": consolidada},
              {"tema": "Área de Reserva Legal Total", "wkt": rl},
              {"tema": "APP Total", "wkt": app}],
    "vizinhos": [{"codigo_car": "MG-0000000-VIZINHO-TESTE", "wkt": vizinho}],
})
checar("car2geom: status VERIFICADO", r["status"] == "VERIFICADO", r["status"])
sob = r["sobreposicao"]
checar("car2geom: sobreposição 25 ha / 25% de A",
       sob["verificada"] and abs(sob["total_ha"] - 25.0) < 0.01
       and abs(sob["total_pct_A"] - 25.0) < 0.01,
       "%s ha / %s%%" % (sob["total_ha"], sob["total_pct_A"]))
checar("car2geom: sobreposição por vizinho presente",
       len(sob["vizinhos"]) == 1 and sob["vizinhos"][0]["codigo_car"] == "MG-0000000-VIZINHO-TESTE")
checar("car2geom: tríade A=100 ha, B=50 ha, C=70 ha",
       abs(r["triade"].get("area_total_ha", 0) - 100.0) < 0.01
       and abs(r["triade"].get("area_consolidada_ha", 0) - 50.0) < 0.01
       and abs(r["triade"].get("area_util_ha", 0) - 70.0) < 0.01,
       str({k: r["triade"].get(k) for k in ("area_total_ha", "area_consolidada_ha", "area_util_ha")}))
checar("car2geom: sem bloqueio (resposta completa com sobreposição)",
       "triade" in r and "bloqueio" in r["regra_sobreposicao"])

# --- geozonal: plano inclinado conhecido ------------------------------------
# DEM 21×21, pixel 10 m, plano com gradiente 20% em x → classe 15-30 = 100%.
dem = [[100.0 + 2.0 * c for c in range(21)] for _ in range(21)]
# Polígono recuado 20 m das bordas: o gradiente de borda (np.gradient)
# subestima a declividade nas extremidades — efeito de borda declarado.
r = geozonal_declivity({"dem": dem, "pixel_m": 10.0, "origem_x": 0, "origem_y": 210,
                        "sigma_m": 0.0,
                        "poligono_wkt": "POLYGON((20 20, 190 20, 190 190, 20 190, 20 20))"})
checar("geozonal: status VERIFICADO", r["status"] == "VERIFICADO", r["status"])
checar("geozonal: mediana ≈ 20%",
       abs(r["declividade"]["mediana_pct"] - 20.0) < 1.0, str(r["declividade"]["mediana_pct"]))
checar("geozonal: classe 15-30 = 100%",
       abs(r["classes"]["percentuais"].get("15-30", 0) - 100.0) < 0.5,
       str(r["classes"]["percentuais"]))

# --- (e) Protocolo MCP via stdio --------------------------------------------
proc = subprocess.Popen(
    [sys.executable, "-m", "paasd_mcp.server"],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    cwd=os.path.join(os.path.dirname(__file__), ".."))
def rpc(msg):
    proc.stdin.write(json.dumps(msg) + "\n")
    proc.stdin.flush()
    return json.loads(proc.stdout.readline())

resp = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
checar("MCP: initialize", resp["result"]["serverInfo"]["name"] == "paasd-mcp")
proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
proc.stdin.flush()
resp = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
nomes = [t["name"] for t in resp["result"]["tools"]]
checar("MCP: 3 ferramentas listadas",
       nomes == ["normgate_check", "car2geom_measure", "geozonal_declivity"], str(nomes))
resp = rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "normgate_check",
                       "arguments": {"regra_id": "APP-CURSO", "gleba_wkt": gleba,
                                     "hidro": [{"nome": "Ribeirão do Amparo", "wkt": rio}]}}})
sc = resp["result"]["structuredContent"]
checar("MCP: tools/call devolve status + artigo",
       sc["status"] == "VERIFICADO" and sc["artigo"] == "Art. 6º")
proc.stdin.close()
proc.wait(timeout=10)

print()
if FALHAS:
    print("RESULTADO: %d FALHAS — %s" % (len(FALHAS), ", ".join(FALHAS)))
    sys.exit(1)
print("RESULTADO: TODOS OS TESTES APROVADOS")
