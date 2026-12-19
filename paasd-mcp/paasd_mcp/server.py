# -*- coding: utf-8 -*-
"""Servidor MCP das ferramentas PAASD — protocolo MCP via stdio.

Implementa o Model Context Protocol (JSON-RPC 2.0 sobre stdio):
initialize, notifications/initialized, ping, tools/list, tools/call.
Sem dependência de SDK: só stdlib + shapely/pyproj/numpy (motores).

Ferramentas:
- normgate_check     — regra do normpack SAA com artigo + evidência
- car2geom_measure   — tríade A/B/C + sobreposição (alerta, nunca bloqueio)
- geozonal_declivity — classes de declividade sobre DEM

Toda resposta traz status VERIFICADO | PARCIAL | LACUNA, base de área,
camada, CRS EPSG:31983, método e limite. Lacuna é declarada, nunca
substituída por padrão silencioso.

Uso:  python -m paasd_mcp.server   (stdio; um JSON por linha)
"""
import json
import sys
import traceback

from .normgate import normgate_check
from .tools import car2geom_measure, geozonal_declivity

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "paasd-mcp", "version": "0.1.0"}

TOOLS = [
    {
        "name": "normgate_check",
        "description": (
            "Avalia uma regra do normpack de Santo Antônio do Amparo/MG "
            "(LC 2.007/2021, Decretos 2.134/2025 e 2.135/2025) sobre geometrias "
            "apresentadas. Devolve status VERIFICADO, PARCIAL ou LACUNA com o "
            "artigo e a evidência legal citados, base de área, camada, CRS "
            "EPSG:31983, método e limite. Regras: APP-CURSO (buffer por curso; "
            "faixa 15–30 m medida nos dois extremos como PARCIAL; curso sem "
            "regra vira LACUNA, nunca largura presumida), AREAS-PUBLICAS-35, "
            "EQUIP-15, PRACA-5 (percentuais mínimos), EQUIP-DECLIVIDADE "
            "(art. 9º, V) e DECLIVIDADE-GLEBA (Anexo VI, item 7)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "regra_id": {"type": "string",
                             "enum": ["APP-CURSO", "AREAS-PUBLICAS-35", "EQUIP-15",
                                      "PRACA-5", "EQUIP-DECLIVIDADE", "DECLIVIDADE-GLEBA"]},
                "gleba_wkt": {"type": "string", "description": "Polígono da gleba em WKT"},
                "crs_entrada": {"type": "string", "default": "EPSG:31983",
                                "description": "CRS dos WKT de entrada; a medição é sempre em EPSG:31983"},
                "hidro": {"type": "array",
                          "description": "Trechos de hidrografia para APP-CURSO",
                          "items": {"type": "object",
                                    "properties": {"nome": {"type": "string"},
                                                   "cocursodag": {"type": "string"},
                                                   "wkt": {"type": "string"}},
                                    "required": ["wkt"]}},
                "tema_wkt": {"type": "string",
                             "description": "Polígono do tema para regras percentuais"},
                "equipamentos_wkt": {"type": "string",
                                     "description": "Polígonos das áreas de equipamento (art. 9º, V)"},
                "classes_declividade": {"type": "array",
                                        "description": "Polígonos classificados de declividade",
                                        "items": {"type": "object",
                                                  "properties": {"classe": {"type": "string"},
                                                                 "wkt": {"type": "string"}},
                                                  "required": ["classe", "wkt"]}},
                "areas_por_faixa": {"type": "object",
                                    "description": "Áreas m² por faixa para DECLIVIDADE-GLEBA "
                                                   "(ex.: {\"0-15\": 1000, \"30-35\": 200})"},
            },
            "required": ["regra_id"],
        },
    },
    {
        "name": "car2geom_measure",
        "description": (
            "Mede a tríade A/B/C de um imóvel rural (A = área do perímetro; "
            "B = área consolidada declarada; C = A − RL legal de 20% − APP) e a "
            "sobreposição com vizinhos por vizinho e no total, em hectares e "
            "percentual de A. Sobreposição é alerta para revisão do IEF — nunca "
            "bloqueio da análise. Entrada: perimetro_wkt + temas + vizinhos, ou "
            "zip_path com o ZIP de feições do SICAR (modo offline). Medição em "
            "EPSG:31983 com base de área, camada, método e limite declarados."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "perimetro_wkt": {"type": "string", "description": "Polígono do perímetro do CAR em WKT"},
                "zip_path": {"type": "string", "description": "Caminho local do ZIP de feições do SICAR"},
                "crs_entrada": {"type": "string", "default": "EPSG:31983"},
                "temas": {"type": "array",
                          "items": {"type": "object",
                                    "properties": {"tema": {"type": "string"},
                                                   "wkt": {"type": "string"},
                                                   "area_declarada_ha": {"type": "number"}},
                                    "required": ["tema", "wkt"]}},
                "vizinhos": {"type": "array",
                             "items": {"type": "object",
                                       "properties": {"codigo_car": {"type": "string"},
                                                      "wkt": {"type": "string"}},
                                       "required": ["wkt"]}},
            },
        },
    },
    {
        "name": "geozonal_declivity",
        "description": (
            "Mede classes de declividade (%) sobre um DEM dentro de um polígono, "
            "com o motor do geozonal v1.2.3 (gaussiano + gradiente por eixo, "
            "cobertura conferida). Devolve áreas e percentuais por classe, "
            "estatística de declividade, cobertura e limite. Sem DEM, devolve "
            "LACUNA declarada — nenhum DEM sintético é substituído em silêncio. "
            "A leitura normativa das classes (art. 9º, V; Anexo VI, item 7) é "
            "feita pela ferramenta normgate_check."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "dem": {"type": "array",
                        "description": "Grade de cotas (linhas de números), EPSG:31983",
                        "items": {"type": "array", "items": {"type": "number"}}},
                "pixel_m": {"type": "number", "description": "Tamanho do pixel em metros"},
                "origem_x": {"type": "number", "description": "Easting do canto superior esquerdo"},
                "origem_y": {"type": "number", "description": "Northing do canto superior esquerdo"},
                "poligono_wkt": {"type": "string", "description": "Polígono da área de medição em WKT (EPSG:31983)"},
                "sigma_m": {"type": "number", "default": 3.0,
                            "description": "Sigma do filtro gaussiano em metros"},
                "cortes_pct": {"type": "array", "items": {"type": "number"},
                               "default": [15.0, 30.0, 35.0]},
            },
            "required": ["dem", "pixel_m"],
        },
    },
]

HANDLERS = {
    "normgate_check": normgate_check,
    "car2geom_measure": car2geom_measure,
    "geozonal_declivity": geozonal_declivity,
}


def _result(id_, result):
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _error(id_, code, message):
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def handle(msg):
    method = msg.get("method")
    id_ = msg.get("id")
    params = msg.get("params") or {}
    if method == "initialize":
        return _result(id_, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
        })
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return _result(id_, {})
    if method == "tools/list":
        return _result(id_, {"tools": TOOLS})
    if method == "tools/call":
        nome = params.get("name")
        handler = HANDLERS.get(nome)
        if handler is None:
            return _error(id_, -32602, "ferramenta desconhecida: %s" % nome)
        try:
            saida = handler(params.get("arguments") or {})
        except Exception as exc:  # erro vira resposta declarada, nunca silêncio
            saida = {"ferramenta": nome, "status": "LACUNA",
                     "lacuna": {"evidencia_que_falta": "execução sem erro: %s" % exc,
                                "como_resolver": "conferir os argumentos da chamada contra o "
                                                 "inputSchema da ferramenta"},
                     "detalhe": traceback.format_exc(limit=3)}
        return _result(id_, {
            "content": [{"type": "text",
                         "text": json.dumps(saida, ensure_ascii=False, indent=2, default=str)}],
            "structuredContent": saida,
            "isError": False,
        })
    if id_ is not None:
        return _error(id_, -32601, "método não suportado: %s" % method)
    return None


def main():
    for linha in sys.stdin:
        linha = linha.strip()
        if not linha:
            continue
        try:
            msg = json.loads(linha)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
