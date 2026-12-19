# -*- coding: utf-8 -*-
"""
car2geom.py — CAR -> geometria (Fase 0 do PAASD 4.0).

Proposito
    Automatizar a entrada do fluxo manual do usuario: recebe o codigo CAR
    do cliente e devolve perimetro + temas + triade A/B/C + manifesto,
    prontos para o geozonal (v1.2.1) e para o expert PAASD 4.0.
    Sem login, sem token, sem captcha — so as rotas publicas do SICAR.

Rotas (ver desenho em car2geom_design.md)
    Rota A — metadados: GET consulta.car.gov.br/api/totalizer/
        getDeatilsByIdentifier/<CAR> (o typo e oficial). Sem login.
        CAR inexistente = HTTP 200 com corpo vazio.
    Rota B — geometria: WFS 2.0 publico do GeoServer do SICAR,
        geoserver.car.gov.br/geoserver/sicar/wfs (workspace `sicar`),
        GetFeature typeName=sicar:sicar_imoveis_<uf> (perimetro, uma
        camada por estado; MG = sicar:sicar_imoveis_mg),
        cql_filter=cod_imovel='<CAR>'. VERIFICADA VIVA em 2026-12-06
        (navegador do usuario, 18:35): GetCapabilities responde XML
        WFS 2.0.0 e o GetFeature da caso de referência devolveu 1 feicao
        (id sicar_imoveis_mg.<id> = idOrigin do totalizador, area
        57.5 ha, status_imovel AT, condicao "Aguardando análise",
        CRS EPSG:4674). Campos novos da camada: cod_imovel,
        status_imovel, area, m_fiscal, tipo_imovel,
        cod_municipio_ibge, condicao, dat_criacao, data_atualizacao.
        NAO ha campo `tema` nessa camada.
        ENDPOINT ANTIGO MORTO: geoserver.car.gov.br/geoserver/
        consulta_publica/ows (skill consulta-car, 17/11/2026) devolve
        HTTP 404 no navegador e no QGIS desde 06/12/2026 — removido.
        CORRECAO DE REGISTRO: as 15 linhas TSV da caso de referência
        (perimetro + 14 temas, verificadas com shapely/pyproj) vieram
        provavelmente do ZIP de feicoes baixado, NAO desse WFS — os
        DADOS continuam verificados, o endpoint antigo nunca foi.
    Temas (APP/RL/consolidada/vegetacao): NAO se sabe se existem
        camadas de temas nesse workspace — a descoberta via
        GetCapabilities continua rodando e classifica por padrao de
        nome; se nenhuma camada de tema for anunciada, APP/RL/
        consolidada ficam ausentes com alertas (APP_AUSENTE /
        B_AUSENTE) e seguem vindo do ZIP de feicoes (modo offline).
    Fallback manual (Rota D): ZIP de feições baixado pelo usuario com
        captcha humano — fora do v0.1 (o modulo nao resolve captcha).

Regras duras
    Nunca resolver/burlar captcha. Nunca usar bounderBox como perimetro.
    Nunca inventar geometria ou dado pessoal. Pausa de 0,5 s entre
    consultas; timeout 30 s; 3 tentativas com backoff. CRS de origem
    registrado; recusa se vier sem CRS. makeValid que muda a area acima
    de 0,5% vira GEOMETRIA_INVALIDA (mesmo criterio do geozonal).

Sobreposicao (decisao do usuario, 2026-12-06 — CORRECAO DE ESCOPO)
    Sobreposicao NAO trava o pipeline. O 30% era construcao sem base
    legal; sobreposicao e problema do IEF, que revisa os CARs, e o
    SICAR aceitar o cadastro nao valida a geometria — o proprietario
    sera chamado para retificar depois. O car2geom MEDE e REPORTA:
    para cada vizinho, area de intersecao (ha e % de A) e total
    sobreposto, no manifesto e no resumo, com alerta
    SOBREPOSICAO_DETECTADA. O codigo BLOQUEADO_SOBREPOSICAO permanece
    no catalogo apenas como legado documentado e nunca e levantado.
    O laudo aponta o vizinho e a area para o proprietario retificar
    quando chamado.

Decisoes provisorias (pendentes de confirmacao do usuario — ver
car2geom_design.md, secao 6, e o manifesto gerado):
    (a) trava de 30% — SUPERADA pela correcao acima: medir e reportar,
        sem bloqueio. A pergunta "maior ou soma" fica sem efeito para
        bloqueio; os dois agregados sao medidos e registrados.
    (b) tolerancia A medido x declarado (totalizador haRegisteredArea e
        WFS area): alerta a 1%.
    (c) B ausente: B=null, C continua calculado (C = A - RL legal - APP),
        com alerta B_AUSENTE.
    (d) nomes exatos dos typeName dos temas: descoberta em runtime via
        GetCapabilities do WFS, com lista documentada de candidatos
        como fallback.
    (e) divergencia area declarada x medida por tema: usa-se a area
        MEDIDA e sinaliza-se no manifesto (alerta DIVERGENCIA_AREA_TEMA
        quando > 1%). Caso conhecido: APP de Rios da caso de referência
        (SICAR 4,8585 ha vs geometria 4,4985 ha).

Pre-requisitos
    Python 3.12, so stdlib + um motor de geometria: osgeo.ogr/osr
    (presente no QGIS) ou shapely+pyproj. Sem motor, usa-se um motor
    puro em stdlib (WKT + projecao UTM implementados aqui) para
    medicao; uniao/intersecao exigem ogr ou shapely e levantam erro
    claro quando ausentes. Escrito para QGIS 3.42 / Python 3.12.

Uso no console do QGIS (o arquivo deve se chamar car2geom.py):
    import car2geom
    car2geom.autoteste()
    car2geom.executar("MG-3159902-0123456789ABCDEF0123456789ABCDEF")
Uso em CLI:
    python car2geom.py MG-3159902-0123456789ABCDEF0123456789ABCDEF --saida DIR

Transporte HTTP (v0.1.1)
    Dentro do QGIS: QgsBlockingNetworkRequest (a pilha de rede do
    proprio QGIS) — o urllib do Python embutido do QGIS 3.42 falha no
    handshake SSL com o GeoServer do SICAR (SSLV3_ALERT_HANDSHAKE_FAILURE,
    06/12/2026), enquanto o proprio QGIS carrega o mesmo WFS como camada.
    Fora do QGIS (CLI): urllib. Mesmos retry/backoff/pausa de 0,5 s.
    Dentro do QGIS o timeout efetivo e o de Opcoes > Rede do QGIS
    (padrao 60 s); QgsBlockingNetworkRequest nao tem setTimeout.

Versao 0.1.3 — troca de endpoint WFS: consulta_publica/ows morto
(404, 06/12/2026) -> sicar/wfs, camada por estado
sicar:sicar_imoveis_<uf>, campos novos (status_imovel, m_fiscal,
tipo_imovel, cod_municipio_ibge, condicao); area declarada do WFS
alimenta a comparacao A x declarado; temas por descoberta (se o
servidor nao anunciar camadas de temas, seguem vindo do ZIP offline).
Versao 0.1.4 — bbox de vizinhanca em lat,lon: a forma estrita
urn:ogc:def:crs:EPSG::4326 usa a ordem de eixos do EPSG (lat,lon);
a v0.1.3 enviava lon,lat e o GeoServer lia uma caixa no Atlantico
Sul, devolvendo 0 feicoes — "0 vizinhos" em todos os CARs.
Regressao no autoteste (secao 12). Teste ao vivo pendente no QGIS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    from osgeo import gdal, ogr, osr
    _OGR = True
except ImportError:  # GDAL ausente: GPKG/SHP e o motor ogr ficam indisponiveis
    gdal = ogr = osr = None  # type: ignore
    _OGR = False

try:
    import shapely
    from shapely import wkt as _shapely_wkt
    from shapely.geometry import Point as _ShapelyPoint
    from shapely.geometry import mapping as _shapely_mapping
    from shapely.geometry import shape as _shapely_shape
    _SHAPELY = True
except ImportError:
    shapely = None  # type: ignore
    _SHAPELY = False

try:
    from pyproj import Transformer as _PyprojTransformer
    _PYPROJ = True
except ImportError:
    _PyprojTransformer = None  # type: ignore
    _PYPROJ = False

try:
    from qgis.core import QgsBlockingNetworkRequest
    from qgis.PyQt.QtCore import QUrl
    from qgis.PyQt.QtNetwork import QNetworkRequest
    _QGIS_REDE = True
except ImportError:  # fora do QGIS: o transporte HTTP e o urllib
    QgsBlockingNetworkRequest = None  # type: ignore
    QUrl = None  # type: ignore
    QNetworkRequest = None  # type: ignore
    _QGIS_REDE = False

LOG = logging.getLogger("car2geom")

VERSAO = "0.1.5"
GEOZONAL_VERSAO_COMPATIVEL = "1.2.1"

# --- rotas ---------------------------------------------------------------
URL_TOTALIZER = (
    "https://consulta.car.gov.br/api/totalizer/getDeatilsByIdentifier/{car}"
)
URL_WFS = "https://geoserver.car.gov.br/geoserver/sicar/wfs"
USER_AGENT = "car2geom/%s (consulta publica CAR; contato via manifesto)" % VERSAO

EPSG_ORIGEM = 4674          # SIRGAS 2000 geografico (srsName pedido ao WFS)
EPSG_ORIGEM_GEOJSON = 4326  # GeoJSON sem membro crs e WGS 84 por RFC 7946
EPSG_DESTINO = 31983        # SIRGAS 2000 / UTM 23S — obrigatorio (PAASD/geozonal)

PAUSA_ENTRE_CONSULTAS = 0.5   # segundos entre consultas ao servico publico
TIMEOUT_SEG = 30
TENTATIVAS = 3
EXPANSAO_VIZINHANCA_M = 500.0

# --- formato e escopo ----------------------------------------------------
RE_CAR = re.compile(r"^[A-Z]{2}-\d{7}-[0-9A-F]{32}$")
MUNICIPIOS_ESCOPO: Dict[str, str] = {
    "3108008": "Bom Sucesso",
    "3111200": "Campo Belo",
    "3111903": "Cana Verde",
    "3112000": "Candeias",
    "3138203": "Lavras",
    "3145604": "Oliveira",
    "3149903": "Perdões",
    "3159902": "Santo Antônio do Amparo",
}
UF_ESCOPO = "MG"

# --- limites ---------------------------------------------------------------
LIMIAR_MAKEVALID_REL = 0.005   # 0,5% — mesmo criterio do geozonal
TOLERANCIA_AREA = 0.01         # 1% — alerta A medido x declarado (totalizador haRegisteredArea e WFS area)
TOLERANCIA_DIVERGENCIA_TEMA = 0.01  # 1% — alerta por tema
FRACAO_RL_LEGAL = 0.20         # 20% da area total (Lei 12.651/2012)
MAX_FEATURES_WFS = 1000

# --- camadas WFS: descoberta via GetCapabilities; candidatos como fallback
# v0.1.3 (06/12/2026): o endpoint antigo
# geoserver.car.gov.br/geoserver/consulta_publica/ows esta MORTO
# (HTTP 404 no navegador e no QGIS — o caminho documentado na skill
# consulta-car, 17/11/2026, nao existe mais). O endpoint vivo e
# geoserver.car.gov.br/geoserver/sicar/wfs (workspace `sicar`),
# confirmado no navegador do usuario em 06/12/2026 18:35:
# GetCapabilities responde XML WFS 2.0.0 e o GetFeature
# typeName=sicar:sicar_imoveis_mg com cql_filter=cod_imovel='<CAR>'
# devolveu 1 feicao da caso de referência (id sicar_imoveis_mg.<id>).
# O perimetro e uma camada POR ESTADO (sicar:sicar_imoveis_<uf>),
# gerada por _candidatos_perimetro() a partir da UF do CAR (v0.1:
# so MG). Os nomes exatos das camadas de TEMAS nao sao conhecidos —
# nao ha camada de tema confirmada nesse workspace; a descoberta em
# runtime e o caminho primario e os candidatos abaixo sao palpites
# documentados (mesmo nome local do workspace antigo, com o prefixo
# novo). Se nenhuma camada de tema for anunciada, APP/RL/consolidada
# ficam ausentes com alertas e seguem vindo do ZIP de feicoes
# (modo offline).
# ORDEM: o nome nu (local, sem workspace) vem PRIMEIRO em cada grupo
# (_ordenar_candidatos, estavel; descobertos antes dos documentados).
def _candidatos_perimetro(uf: str) -> List[str]:
    """Camadas de perimetro por estado no workspace sicar (v0.1.3)."""
    base = "sicar_imoveis_%s" % uf.strip().lower()
    return ["sicar:%s" % base, base]


CANDIDATOS_CAMADAS: Dict[str, List[str]] = {
    "area_consolidada": ["sicar:area_consolidada", "area_consolidada"],
    "vegetacao_nativa": ["sicar:vegetacao_nativa", "vegetacao_nativa"],
    "app": ["sicar:app", "app"],
    "reserva_legal": ["sicar:arl", "arl"],
    "curso_dagua": ["sicar:curso_dagua", "curso_dagua"],
}

# Temas do SICAR (coluna `tema`) e sua classificacao para a triade.
# Chaves normalizadas (sem acento, minusculas). A classificacao e pelo
# `tema` da feicao, nao pelo nome da camada — robusto a variacao de
# typeName entre camadas app/arl.
TEMAS_CONSOLIDADA = {"area consolidada"}
TEMAS_APP_TOTAL = {"app total"}
TEMAS_RL_TOTAL = {"area de reserva legal total"}
TEMAS_RL_AVERBADA = {"reserva legal averbada"}
TEMAS_RL_PROPOSTA = {"reserva legal proposta"}
TEMAS_REMANESCENTE = {"remanescente de vegetacao nativa"}

# --- codigos de erro estaveis --------------------------------------------
CODIGOS_ERRO = (
    "FORMATO_INVALIDO",
    "FORA_DO_ESCOPO",
    "NAO_ENCONTRADO",
    "SEM_GEOMETRIA",
    "AMBIGUO",
    "GEOMETRIA_INVALIDA",
    "WFS_INDISPONIVEL",
    "BLOQUEADO_SOBREPOSICAO",  # LEGADO: nao utilizado em v0.1 (ver docstring)
    "CRS_AUSENTE",
)


class ErroCar2Geom(RuntimeError):
    """Falha do car2geom com codigo estavel (ver CODIGOS_ERRO)."""

    def __init__(self, codigo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem


class OperacaoNaoSuportada(RuntimeError):
    """O motor de geometria ativo nao suporta a operacao pedida."""


def _falhar(codigo: str, mensagem: str) -> None:
    raise ErroCar2Geom(codigo, mensagem)


# --------------------------------------------------------------------------
# Motor de geometria: ogr (QGIS) > shapely+pyproj > puro (stdlib)
# --------------------------------------------------------------------------
def _motor_forcado() -> Optional[str]:
    forçado = os.environ.get("CAR2GEOM_MOTOR", "").strip().lower()
    return forçado or None


def motor_ativo() -> str:
    """Motor em uso: 'ogr' | 'shapely' | 'puro'."""
    forçado = _motor_forcado()
    if forçado in ("ogr", "shapely", "puro"):
        return forçado
    if _OGR:
        return "ogr"
    if _SHAPELY and _PYPROJ:
        return "shapely"
    return "puro"


def _versoes() -> Dict[str, str]:
    versoes: Dict[str, str] = {
        "python": "%d.%d.%d" % sys.version_info[:3],
        "motor_geometria": motor_ativo(),
        "gdal": gdal.VersionInfo() if _OGR else "ausente",
        "shapely": getattr(shapely, "__version__", "ausente") if _SHAPELY else "ausente",
        "pyproj": "presente" if _PYPROJ else "ausente",
    }
    try:
        import pyproj as _pp
        versoes["pyproj"] = getattr(_pp, "__version__", "presente")
    except Exception:
        pass
    return versoes


# --------------------------------------------------------------------------
# UTM 23S (EPSG:31983) em stdlib — projecao transversa de Mercator (Snyder)
# --------------------------------------------------------------------------
# Elipsoide GRS80 (SIRGAS 2000): a = 6378137 m; f = 1/298.257222101.
# Meridiano central -45 graus; k0 = 0,9996; falso leste 500000 m;
# falso norte 10000000 m (hemisferio sul).
_A_GRS80 = 6378137.0
_F_GRS80 = 1.0 / 298.257222101
_K0_UTM = 0.9996
_LON0_UTM23 = math.radians(-45.0)
_E0_UTM = 500000.0
_N0_UTM_SUL = 10000000.0


def _utm_constantes() -> Tuple[float, float, float]:
    f = _F_GRS80
    e2 = 2.0 * f - f * f
    ep2 = e2 / (1.0 - e2)
    return e2, ep2, math.sqrt(1.0 - e2)


def tm_direta(lon_graus: float, lat_graus: float) -> Tuple[float, float]:
    """(lon, lat) em graus -> (E, N) em metros, EPSG:31983."""
    e2, ep2, _ = _utm_constantes()
    a = _A_GRS80
    phi = math.radians(lat_graus)
    lam = math.radians(lon_graus)
    sin_phi = math.sin(phi)
    cos_phi = math.cos(phi)
    tan_phi = math.tan(phi)
    n = a / math.sqrt(1.0 - e2 * sin_phi * sin_phi)
    t = tan_phi * tan_phi
    c = ep2 * cos_phi * cos_phi
    a_ = (lam - _LON0_UTM23) * cos_phi
    # Arco meridiano.
    m = a * (
        (1.0 - e2 / 4.0 - 3.0 * e2 ** 2 / 64.0 - 5.0 * e2 ** 3 / 256.0) * phi
        - (3.0 * e2 / 8.0 + 3.0 * e2 ** 2 / 32.0 + 45.0 * e2 ** 3 / 1024.0) * math.sin(2.0 * phi)
        + (15.0 * e2 ** 2 / 256.0 + 45.0 * e2 ** 3 / 1024.0) * math.sin(4.0 * phi)
        - (35.0 * e2 ** 3 / 3072.0) * math.sin(6.0 * phi)
    )
    e = _E0_UTM + _K0_UTM * n * (
        a_ + (1.0 - t + c) * a_ ** 3 / 6.0
        + (5.0 - 18.0 * t + t * t + 72.0 * c - 58.0 * ep2) * a_ ** 5 / 120.0
    )
    n_ = _N0_UTM_SUL + _K0_UTM * (
        m + n * tan_phi * (
            a_ * a_ / 2.0
            + (5.0 - t + 9.0 * c + 4.0 * c * c) * a_ ** 4 / 24.0
            + (61.0 - 58.0 * t + t * t + 600.0 * c - 330.0 * ep2) * a_ ** 6 / 720.0
        )
    )
    return e, n_


def tm_inversa(e: float, n: float) -> Tuple[float, float]:
    """(E, N) em metros, EPSG:31983 -> (lon, lat) em graus."""
    e2, ep2, _ = _utm_constantes()
    a = _A_GRS80
    m = (n - _N0_UTM_SUL) / _K0_UTM
    mu = m / (a * (1.0 - e2 / 4.0 - 3.0 * e2 ** 2 / 64.0 - 5.0 * e2 ** 3 / 256.0))
    e1 = (1.0 - math.sqrt(1.0 - e2)) / (1.0 + math.sqrt(1.0 - e2))
    j1 = 3.0 * e1 / 2.0 - 27.0 * e1 ** 3 / 32.0
    j2 = 21.0 * e1 ** 2 / 16.0 - 55.0 * e1 ** 4 / 32.0
    j3 = 151.0 * e1 ** 3 / 96.0
    j4 = 1097.0 * e1 ** 4 / 512.0
    phi1 = (
        mu + j1 * math.sin(2.0 * mu) + j2 * math.sin(4.0 * mu)
        + j3 * math.sin(6.0 * mu) + j4 * math.sin(8.0 * mu)
    )
    sin_phi1 = math.sin(phi1)
    cos_phi1 = math.cos(phi1)
    tan_phi1 = math.tan(phi1)
    c1 = ep2 * cos_phi1 * cos_phi1
    t1 = tan_phi1 * tan_phi1
    n1 = a / math.sqrt(1.0 - e2 * sin_phi1 * sin_phi1)
    r1 = a * (1.0 - e2) / (1.0 - e2 * sin_phi1 * sin_phi1) ** 1.5
    d = (e - _E0_UTM) / (n1 * _K0_UTM)
    phi = phi1 - (n1 * tan_phi1 / r1) * (
        d * d / 2.0
        - (5.0 + 3.0 * t1 + 10.0 * c1 - 4.0 * c1 * c1 - 9.0 * ep2) * d ** 4 / 24.0
        + (61.0 + 90.0 * t1 + 298.0 * c1 + 45.0 * t1 * t1 - 252.0 * ep2 - 3.0 * c1 * c1) * d ** 6 / 720.0
    )
    lam = _LON0_UTM23 + (
        d - (1.0 + 2.0 * t1 + c1) * d ** 3 / 6.0
        + (5.0 - 2.0 * c1 + 28.0 * t1 - 3.0 * c1 * c1 + 8.0 * ep2 + 24.0 * t1 * t1) * d ** 5 / 120.0
    ) / cos_phi1
    return math.degrees(lam), math.degrees(phi)


# --------------------------------------------------------------------------
# WKT minimo em stdlib (Polygon / MultiPolygon 2D; Z/M descartados)
# --------------------------------------------------------------------------
_RE_NUMERO_WKT = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")


def _tokenizar_wkt(texto: str) -> List[Any]:
    tokens: List[Any] = []
    i = 0
    n = len(texto)
    while i < n:
        c = texto[i]
        if c in "(),":
            tokens.append(c)
            i += 1
        elif c.isspace():
            i += 1
        elif c.isalpha() or c == "_":
            j = i
            while j < n and (texto[j].isalpha() or texto[j] == "_"):
                j += 1
            tokens.append(texto[i:j])
            i = j
        else:
            m = _RE_NUMERO_WKT.match(texto, i)
            if not m:
                raise ValueError("WKT invalido perto de %r" % texto[i:i + 20])
            tokens.append(float(m.group(0)))
            i = m.end()
    return tokens


def parse_wkt(texto: str) -> Tuple[str, List]:
    """Devolve (tipo, poligonos): poligonos = lista de [anel, ...];
    anel = lista de (x, y). So Polygon e MultiPolygon."""
    if not texto or not isinstance(texto, str):
        raise ValueError("WKT vazio")
    tokens = _tokenizar_wkt(texto.strip())
    if not tokens or not isinstance(tokens[0], str):
        raise ValueError("WKT sem tipo de geometria")
    tipo = tokens[0].upper()
    if tipo not in ("POLYGON", "MULTIPOLYGON"):
        raise ValueError("tipo WKT nao suportado: %s" % tokens[0])
    if len(tokens) > 1 and tokens[1] == "EMPTY":
        return tipo, []
    pos = [1]

    def parse_lista() -> List:
        if pos[0] >= len(tokens) or tokens[pos[0]] != "(":
            raise ValueError("WKT: esperado '(' na posicao %d" % pos[0])
        pos[0] += 1
        itens: List = []
        while pos[0] < len(tokens) and tokens[pos[0]] != ")":
            tok = tokens[pos[0]]
            if tok == "(":
                itens.append(parse_lista())
            elif tok == ",":
                pos[0] += 1
            elif isinstance(tok, float):
                x = tok
                y = tokens[pos[0] + 1]
                if not isinstance(y, float):
                    raise ValueError("WKT: coordenada incompleta")
                pos[0] += 2
                # Descarta Z/M, se houver (numeros antes de ',' ou ')').
                while pos[0] < len(tokens) and isinstance(tokens[pos[0]], float):
                    pos[0] += 1
                itens.append((x, y))
            else:
                raise ValueError("WKT: token inesperado %r" % (tok,))
        if pos[0] >= len(tokens):
            raise ValueError("WKT: parenteses nao fechados")
        pos[0] += 1
        return itens

    conteudo = parse_lista()
    if tipo == "POLYGON":
        # conteudo = [anel, anel, ...]
        return tipo, [conteudo]
    # MULTIPOLYGON: conteudo = [poligono, ...], poligono = [anel, ...]
    return tipo, conteudo


def _anel_para_wkt(anel: Sequence[Tuple[float, float]]) -> str:
    return "(" + ", ".join("%.14g %.14g" % (x, y) for x, y in anel) + ")"


def poligonos_para_wkt(poligonos: List) -> str:
    """Lista de poligonos ([anel, ...]) -> WKT MultiPolygon."""
    partes = []
    for pol in poligonos:
        partes.append("(" + ", ".join(_anel_para_wkt(anel) for anel in pol) + ")")
    return "MultiPolygon (" + ", ".join(partes) + ")"


def _area_anel_projetado(anel: Sequence[Tuple[float, float]], projetar) -> float:
    """Area do anel pelo metodo do cadarco, com coordenadas projetadas."""
    pts = [projetar(x, y) for x, y in anel]
    soma = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        soma += x1 * y2 - x2 * y1
    return abs(soma) / 2.0


def _comprimento_anel_projetado(anel: Sequence[Tuple[float, float]], projetar) -> float:
    pts = [projetar(x, y) for x, y in anel]
    total = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        total += math.hypot(x2 - x1, y2 - y1)
    return total


def _segmentos_cruzam(p1, p2, p3, p4) -> bool:
    """True se os segmentos p1-p2 e p3-p4 se cruzam em ponto interior."""
    def orient(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(v) < 1e-15:
            return 0
        return 1 if v > 0 else -1

    o1, o2, o3, o4 = orient(p1, p2, p3), orient(p1, p2, p4), orient(p3, p4, p1), orient(p3, p4, p2)
    return o1 != o2 and o3 != o4 and o1 != 0 and o2 != 0 and o3 != 0 and o4 != 0


def _anel_simples(anel: Sequence[Tuple[float, float]]) -> bool:
    """True se o anel nao se auto-cruza (exclui lados adjacentes)."""
    pts = list(anel)
    if pts and pts[0] == pts[-1]:
        pts = pts[:-1]
    n = len(pts)
    for i in range(n):
        a1, a2 = pts[i], pts[(i + 1) % n]
        for j in range(i + 1, n):
            if j == i or (j + 1) % n == i or (i + 1) % n == j:
                continue
            b1, b2 = pts[j], pts[(j + 1) % n]
            if _segmentos_cruzam(a1, a2, b1, b2):
                return False
    return True


def _ponto_em_poligono(x: float, y: float, anel: Sequence[Tuple[float, float]]) -> bool:
    """Ray casting: ponto dentro do anel (borda conta como dentro)."""
    pts = list(anel)
    if pts and pts[0] == pts[-1]:
        pts = pts[:-1]
    dentro = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        # Ponto sobre o segmento conta como dentro.
        if abs((y - y1) * (x2 - x1) - (x - x1) * (y2 - y1)) < 1e-12 and \
                min(x1, x2) - 1e-12 <= x <= max(x1, x2) + 1e-12 and \
                min(y1, y2) - 1e-12 <= y <= max(y1, y2) + 1e-12:
            return True
        if (y1 > y) != (y2 > y):
            xinters = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < xinters:
                dentro = not dentro
    return dentro


# --------------------------------------------------------------------------
# Geometria — fachada sobre ogr / shapely / motor puro (stdlib)
# --------------------------------------------------------------------------
# Interface comum (todas as implementacoes):
#   de_wkt(wkt, epsg) / de_geojson(obj, epsg) — classmethods
#   wkt() / geojson() / tipo() / valida() / vazia()
#   area() / perimetro() — na unidade do CRS atual
#   area_m2() / perimetro_m() — sempre em metros (reprojeta se preciso)
#   n_vertices(incluir_fechamento=True) / bbox() / centroide()
#   reprojetar(epsg_destino) / make_valid() -> (geom, ganho_rel)
#   interseccao(outra) / uniao(outras) / contem_ponto(x, y)
# O motor puro nao repara geometria nem faz uniao/intersecao: nesses
# casos levanta OperacaoNaoSuportada com mensagem clara.


class _GeomPuro:
    """Motor em stdlib: poligonos como listas de aneis de (x, y)."""

    def __init__(self, poligonos, epsg):
        self.poligonos = poligonos  # lista de poligonos; poligono = [anel, ...]
        self.epsg = epsg

    @classmethod
    def de_wkt(cls, wkt, epsg):
        tipo, poligonos = parse_wkt(wkt)
        if not poligonos:
            raise ValueError("geometria vazia")
        return cls(poligonos, epsg)

    @classmethod
    def de_geojson(cls, obj, epsg):
        tipo = obj.get("type")
        coords = obj.get("coordinates")
        if tipo == "Polygon":
            return cls([coords], epsg)
        if tipo == "MultiPolygon":
            return cls(coords, epsg)
        raise ValueError("tipo GeoJSON nao suportado: %s" % tipo)

    def wkt(self):
        return poligonos_para_wkt(self.poligonos)

    def geojson(self):
        coords = [[[[x, y] for x, y in anel] for anel in pol] for pol in self.poligonos]
        if len(self.poligonos) == 1:
            return {"type": "Polygon", "coordinates": coords[0]}
        return {"type": "MultiPolygon", "coordinates": coords}

    def tipo(self):
        return "MultiPolygon" if len(self.poligonos) > 1 else "Polygon"

    def vazia(self):
        return not self.poligonos or all(not pol for pol in self.poligonos)

    def _projetar(self, x, y):
        if self.epsg == EPSG_DESTINO:
            return x, y
        if self.epsg in (EPSG_ORIGEM, EPSG_ORIGEM_GEOJSON):
            return tm_direta(x, y)
        raise OperacaoNaoSuportada(
            "motor puro so reprojeta EPSG:4326/4674 -> EPSG:31983 (origem EPSG:%s)"
            % self.epsg
        )

    def _projetar_inversa(self, e, n):
        if self.epsg == EPSG_DESTINO:
            return e, n
        if self.epsg in (EPSG_ORIGEM, EPSG_ORIGEM_GEOJSON):
            return tm_inversa(e, n)
        raise OperacaoNaoSuportada(
            "motor puro so reprojeta EPSG:31983 -> EPSG:4326/4674 (origem EPSG:%s)"
            % self.epsg
        )

    def _aneis(self):
        for pol in self.poligonos:
            for i, anel in enumerate(pol):
                yield pol, i, anel

    def area(self):
        total = 0.0
        for pol in self.poligonos:
            if not pol:
                continue
            total += _area_anel_projetado(pol[0], lambda x, y: (x, y))
            for anel in pol[1:]:
                total -= _area_anel_projetado(anel, lambda x, y: (x, y))
        return total

    def area_m2(self):
        if self.epsg == EPSG_DESTINO:
            return self.area()
        proj = self.reprojetar(EPSG_DESTINO)
        return proj.area()

    def perimetro(self):
        total = 0.0
        for _, _, anel in self._aneis():
            total += _comprimento_anel_projetado(anel, lambda x, y: (x, y))
        return total

    def perimetro_m(self):
        if self.epsg == EPSG_DESTINO:
            return self.perimetro()
        return self.reprojetar(EPSG_DESTINO).perimetro()

    def n_vertices(self, incluir_fechamento=True):
        total = 0
        for _, _, anel in self._aneis():
            total += len(anel) if incluir_fechamento else max(0, len(anel) - 1)
        return total

    def bbox(self):
        xs = [x for _, _, anel in self._aneis() for x, _ in anel]
        ys = [y for _, _, anel in self._aneis() for _, y in anel]
        return min(xs), min(ys), max(xs), max(ys)

    def centroide(self):
        # Centroide do maior poligono (anel externo), por media dos vertices.
        maior = max(self.poligonos, key=lambda pol: _area_anel_projetado(pol[0], lambda x, y: (x, y)))
        anel = maior[0]
        pts = anel[:-1] if len(anel) > 1 and anel[0] == anel[-1] else anel
        return (
            sum(p[0] for p in pts) / len(pts),
            sum(p[1] for p in pts) / len(pts),
        )

    def valida(self):
        for pol in self.poligonos:
            if not pol:
                return False
            for anel in pol:
                if len(anel) < 4 or anel[0] != anel[-1]:
                    return False
                if _area_anel_projetado(anel, lambda x, y: (x, y)) <= 0:
                    return False
                if not _anel_simples(anel):
                    return False
        return True

    def reprojetar(self, epsg_destino):
        if int(epsg_destino) == int(self.epsg):
            return _GeomPuro([[[pt for pt in anel] for anel in pol] for pol in self.poligonos], self.epsg)
        if self.epsg in (EPSG_ORIGEM, EPSG_ORIGEM_GEOJSON) and int(epsg_destino) == EPSG_DESTINO:
            f = tm_direta
        elif self.epsg == EPSG_DESTINO and int(epsg_destino) in (EPSG_ORIGEM, EPSG_ORIGEM_GEOJSON):
            f = tm_inversa
        else:
            raise OperacaoNaoSuportada(
                "motor puro so reprojeta entre EPSG:4326/4674 e EPSG:31983 "
                "(%s -> %s)" % (self.epsg, epsg_destino)
            )
        novos = [[[(f(x, y)) for x, y in anel] for anel in pol] for pol in self.poligonos]
        return _GeomPuro(novos, int(epsg_destino))

    def make_valid(self):
        if self.valida():
            return self, 0.0
        raise OperacaoNaoSuportada(
            "motor puro nao repara geometria invalida — rode no QGIS "
            "(motor ogr) ou instale shapely+pyproj"
        )

    def interseccao(self, outra):
        raise OperacaoNaoSuportada(
            "motor puro nao calcula intersecao — rode no QGIS (motor ogr) "
            "ou instale shapely+pyproj"
        )

    def uniao(self, outras):
        raise OperacaoNaoSuportada(
            "motor puro nao calcula uniao — rode no QGIS (motor ogr) "
            "ou instale shapely+pyproj"
        )

    def contem_ponto(self, x, y):
        for pol in self.poligonos:
            if not pol:
                continue
            if _ponto_em_poligono(x, y, pol[0]):
                dentro = True
                for anel in pol[1:]:
                    if _ponto_em_poligono(x, y, anel):
                        dentro = False
                if dentro:
                    return True
        return False


if _SHAPELY and _PYPROJ:
    class _GeomShapely:
        """Motor shapely + pyproj."""

        def __init__(self, geom, epsg):
            self.geom = geom
            self.epsg = epsg

        @classmethod
        def de_wkt(cls, wkt, epsg):
            return cls(_shapely_wkt.loads(wkt), epsg)

        @classmethod
        def de_geojson(cls, obj, epsg):
            return cls(_shapely_shape(obj), epsg)

        def wkt(self):
            # rounding_precision=-1: precisao total (o padrao 6 casas
            # decimais arredonda as coordenadas para ~0,1 m e muda a area
            # em dezenas de m2 — inaceitavel num kernel de medicao).
            return shapely.to_wkt(self.geom, rounding_precision=-1, trim=True)

        def geojson(self):
            return json.loads(shapely.to_geojson(self.geom))

        def tipo(self):
            return self.geom.geom_type

        def vazia(self):
            return bool(self.geom.is_empty)

        def area(self):
            return float(self.geom.area)

        def area_m2(self):
            if self.epsg == EPSG_DESTINO:
                return self.area()
            return self.reprojetar(EPSG_DESTINO).area()

        def perimetro(self):
            return float(self.geom.length)

        def perimetro_m(self):
            if self.epsg == EPSG_DESTINO:
                return self.perimetro()
            return self.reprojetar(EPSG_DESTINO).perimetro()

        def n_vertices(self, incluir_fechamento=True):
            total = 0
            geoms = list(self.geom.geoms) if self.geom.geom_type == "MultiPolygon" else [self.geom]
            for pol in geoms:
                total += len(list(pol.exterior.coords))
                for anel in pol.interiors:
                    total += len(list(anel.coords))
            if not incluir_fechamento:
                n_aneis = sum(
                    1 + len(list(pol.interiors)) for pol in geoms
                )
                total -= n_aneis
            return total

        def bbox(self):
            minx, miny, maxx, maxy = self.geom.bounds
            return minx, miny, maxx, maxy

        def centroide(self):
            c = self.geom.centroid
            return float(c.x), float(c.y)

        def valida(self):
            return bool(self.geom.is_valid)

        def reprojetar(self, epsg_destino):
            if int(epsg_destino) == int(self.epsg):
                return _GeomShapely(self.geom, self.epsg)
            tr = _PyprojTransformer.from_crs(
                "EPSG:%d" % int(self.epsg), "EPSG:%d" % int(epsg_destino), always_xy=True
            )

            def _tf(coords):
                import numpy as _np
                x_novo, y_novo = tr.transform(coords[:, 0], coords[:, 1])
                return _np.column_stack([x_novo, y_novo])

            novo = shapely.transform(self.geom, _tf)
            return _GeomShapely(novo, int(epsg_destino))

        def make_valid(self):
            if self.valida():
                return self, 0.0
            area0 = self.area()
            mv = shapely.make_valid(self.geom)
            # make_valid pode devolver GeometryCollection: ficar so com
            # as partes poligonais.
            if mv.geom_type == "GeometryCollection":
                partes = [
                    g for g in mv.geoms
                    if g.geom_type in ("Polygon", "MultiPolygon") and not g.is_empty
                ]
                if not partes:
                    raise ValueError("make_valid nao produziu poligono")
                from shapely.geometry import MultiPolygon as _MP
                polys = []
                for g in partes:
                    if g.geom_type == "Polygon":
                        polys.append(g)
                    else:
                        polys.extend(list(g.geoms))
                mv = _MP(polys) if len(polys) > 1 else polys[0]
            novo = _GeomShapely(mv, self.epsg)
            ganho = (novo.area() - area0) / area0 if area0 else 0.0
            return novo, ganho

        def interseccao(self, outra):
            return _GeomShapely(self.geom.intersection(outra.geom), self.epsg)

        def uniao(self, outras):
            g = self.geom
            for o in outras:
                g = g.union(o.geom)
            return _GeomShapely(g, self.epsg)

        def contem_ponto(self, x, y):
            return bool(self.geom.contains(_ShapelyPoint(x, y)))


if _OGR:
    class _GeomOgr:
        """Motor osgeo.ogr/osr (QGIS)."""

        def __init__(self, geom, epsg):
            self.geom = geom
            self.epsg = epsg

        @classmethod
        def de_wkt(cls, wkt, epsg):
            g = ogr.CreateGeometryFromWkt(wkt)
            if g is None:
                raise ValueError("WKT invalido")
            return cls(g, epsg)

        @classmethod
        def de_geojson(cls, obj, epsg):
            g = ogr.CreateGeometryFromJson(json.dumps(obj))
            if g is None:
                raise ValueError("GeoJSON invalido")
            return cls(g, epsg)

        def wkt(self):
            return self.geom.ExportToWkt()

        def geojson(self):
            return json.loads(self.geom.ExportToJson())

        def tipo(self):
            nome = self.geom.GetGeometryName()
            return "MultiPolygon" if nome == "MULTIPOLYGON" else "Polygon"

        def vazia(self):
            return bool(self.geom.IsEmpty())

        def area(self):
            return float(self.geom.Area())

        def area_m2(self):
            if self.epsg == EPSG_DESTINO:
                return self.area()
            return self.reprojetar(EPSG_DESTINO).area()

        def perimetro(self):
            return float(self.geom.Length())

        def perimetro_m(self):
            if self.epsg == EPSG_DESTINO:
                return self.perimetro()
            return self.reprojetar(EPSG_DESTINO).perimetro()

        def n_vertices(self, incluir_fechamento=True):
            total = 0
            n_aneis = 0
            geoms = []
            if self.geom.GetGeometryName() == "MULTIPOLYGON":
                for i in range(self.geom.GetGeometryCount()):
                    geoms.append(self.geom.GetGeometryRef(i))
            else:
                geoms = [self.geom]
            for pol in geoms:
                total += pol.GetGeometryRef(0).GetPointCount()
                n_aneis += 1
                for i in range(1, pol.GetGeometryCount()):
                    total += pol.GetGeometryRef(i).GetPointCount()
                    n_aneis += 1
            if not incluir_fechamento:
                total -= n_aneis
            return total

        def bbox(self):
            minx, maxx, miny, maxy = self.geom.GetEnvelope()
            return minx, miny, maxx, maxy

        def centroide(self):
            c = self.geom.Centroid()
            return float(c.GetX()), float(c.GetY())

        def valida(self):
            return bool(self.geom.IsValid())

        def _srs(self, epsg):
            srs = osr.SpatialReference()
            srs.ImportFromEPSG(int(epsg))
            if hasattr(osr, "OAMS_TRADITIONAL_GIS_ORDER"):
                srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
            return srs

        def reprojetar(self, epsg_destino):
            if int(epsg_destino) == int(self.epsg):
                return _GeomOgr(self.geom.Clone(), self.epsg)
            ct = osr.CoordinateTransformation(
                self._srs(self.epsg), self._srs(epsg_destino)
            )
            novo = self.geom.Clone()
            novo.Transform(ct)
            return _GeomOgr(novo, int(epsg_destino))

        def make_valid(self):
            if self.valida():
                return self, 0.0
            area0 = self.area()
            mv = self.geom.MakeValid()
            if mv is None or mv.IsEmpty():
                raise ValueError("makeValid nao produziu geometria")
            if mv.GetGeometryName() == "GEOMETRYCOLLECTION":
                partes = []
                for i in range(mv.GetGeometryCount()):
                    g = mv.GetGeometryRef(i)
                    if g.GetGeometryName() in ("POLYGON", "MULTIPOLYGON") and not g.IsEmpty():
                        partes.append(g.Clone())
                if not partes:
                    raise ValueError("makeValid nao produziu poligono")
                colecao = ogr.Geometry(ogr.wkbMultiPolygon)
                for g in partes:
                    if g.GetGeometryName() == "POLYGON":
                        colecao.AddGeometry(g)
                    else:
                        for j in range(g.GetGeometryCount()):
                            colecao.AddGeometry(g.GetGeometryRef(j).Clone())
                mv = colecao
            novo = _GeomOgr(mv, self.epsg)
            ganho = (novo.area() - area0) / area0 if area0 else 0.0
            return novo, ganho

        def interseccao(self, outra):
            return _GeomOgr(self.geom.Intersection(outra.geom), self.epsg)

        def uniao(self, outras):
            g = self.geom.Clone()
            for o in outras:
                g = g.Union(o.geom)
            return _GeomOgr(g, self.epsg)

        def contem_ponto(self, x, y):
            pt = ogr.Geometry(ogr.wkbPoint)
            pt.AddPoint_2D(float(x), float(y))
            return bool(self.geom.Contains(pt))


class Geometria:
    """Fachada de geometria poligonal com o motor disponivel."""

    def __init__(self, impl, epsg):
        self._impl = impl
        self.epsg = int(epsg)

    @classmethod
    def de_wkt(cls, wkt, epsg=EPSG_ORIGEM_GEOJSON):
        motor = motor_ativo()
        if motor == "ogr":
            return cls(_GeomOgr.de_wkt(wkt, epsg), epsg)
        if motor == "shapely":
            return cls(_GeomShapely.de_wkt(wkt, epsg), epsg)
        return cls(_GeomPuro.de_wkt(wkt, epsg), epsg)

    @classmethod
    def de_geojson(cls, obj, epsg=EPSG_ORIGEM):
        if obj is None or obj.get("type") not in ("Polygon", "MultiPolygon"):
            raise ValueError("geometria GeoJSON ausente ou nao poligonal: %s" % (obj or {}).get("type"))
        motor = motor_ativo()
        if motor == "ogr":
            return cls(_GeomOgr.de_geojson(obj, epsg), epsg)
        if motor == "shapely":
            return cls(_GeomShapely.de_geojson(obj, epsg), epsg)
        return cls(_GeomPuro.de_geojson(obj, epsg), epsg)

    def wkt(self):
        return self._impl.wkt()

    def geojson(self):
        return self._impl.geojson()

    def tipo(self):
        return self._impl.tipo()

    def vazia(self):
        return self._impl.vazia()

    def valida(self):
        return self._impl.valida()

    def area(self):
        return float(self._impl.area())

    def area_m2(self):
        return float(self._impl.area_m2())

    def perimetro(self):
        return float(self._impl.perimetro())

    def perimetro_m(self):
        return float(self._impl.perimetro_m())

    def n_vertices(self, incluir_fechamento=True):
        return int(self._impl.n_vertices(incluir_fechamento))

    def bbox(self):
        return tuple(float(v) for v in self._impl.bbox())

    def centroide(self):
        return tuple(float(v) for v in self._impl.centroide())

    def reprojetar(self, epsg_destino):
        return Geometria(self._impl.reprojetar(int(epsg_destino)), int(epsg_destino))

    def make_valid(self):
        novo, ganho = self._impl.make_valid()
        return Geometria(novo, self.epsg), float(ganho)

    def interseccao(self, outra):
        return Geometria(self._impl.interseccao(outra._impl), self.epsg)

    def uniao(self, outras):
        return Geometria(
            self._impl.uniao([o._impl for o in outras]), self.epsg
        )

    def contem_ponto(self, x, y):
        return bool(self._impl.contem_ponto(float(x), float(y)))


def validar_geometria(geom, rotulo, *, limiar_makevalid_rel=LIMIAR_MAKEVALID_REL):
    """Valida a geometria com o criterio makeValid do geozonal.

    Devolve (geom_validada, info). Se invalida, tenta makeValid; ganho
    de area acima do limiar (0,5%) vira GEOMETRIA_INVALIDA. Geometria
    vazia ou com area <= 0 tambem e recusada.
    """
    if geom is None or geom.vazia():
        _falhar("GEOMETRIA_INVALIDA", "%s: geometria ausente ou vazia" % rotulo)
    if geom.tipo() not in ("Polygon", "MultiPolygon"):
        _falhar("GEOMETRIA_INVALIDA", "%s: tipo %s nao e poligonal" % (rotulo, geom.tipo()))
    valida_original = geom.valida()
    alterada = False
    ganho_rel = 0.0
    atual = geom
    if not valida_original:
        try:
            atual, ganho_rel = geom.make_valid()
        except OperacaoNaoSuportada as exc:
            _falhar("GEOMETRIA_INVALIDA", "%s: geometria invalida e %s" % (rotulo, exc))
        if atual is None or atual.vazia():
            _falhar("GEOMETRIA_INVALIDA", "%s: makeValid nao produziu geometria" % rotulo)
        if abs(ganho_rel) > limiar_makevalid_rel:
            _falhar(
                "GEOMETRIA_INVALIDA",
                "%s: makeValid mudou a area em %+.2f%%, acima do limiar de %.2f%% — "
                "revisar a topologia antes de medir" % (rotulo, 100.0 * ganho_rel,
                                                        100.0 * limiar_makevalid_rel),
            )
        alterada = True
        LOG.warning(
            "%s: geometria invalida corrigida por makeValid (ganho %+.4f%%)",
            rotulo, 100.0 * ganho_rel,
        )
    area_m2 = atual.area_m2()
    if area_m2 <= 0:
        _falhar("GEOMETRIA_INVALIDA", "%s: area nula ou negativa" % rotulo)
    return atual, {
        "rotulo": rotulo,
        "valida_original": bool(valida_original),
        "alterada": bool(alterada),
        "ganho_rel_makevalid": float(ganho_rel),
        "area_m2": float(area_m2),
        "tipo": atual.tipo(),
    }


# --------------------------------------------------------------------------
# Entrada: normalizacao, escopo, metadados (Rota A)
# --------------------------------------------------------------------------
def normalizar_car(codigo: str) -> str:
    """Normaliza e valida o codigo CAR; falha rapida com o motivo exato.

    Aceita pontos e minusculas (escrita usual do recibo). Devolve o
    codigo canonico UF-CCCCCCC-HHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHH.
    """
    if codigo is None:
        _falhar("FORMATO_INVALIDO", "codigo CAR ausente")
    bruto = str(codigo).strip().upper().replace(".", "").replace(" ", "")
    if not bruto:
        _falhar("FORMATO_INVALIDO", "codigo CAR vazio")
    partes = bruto.split("-")
    if len(partes) != 3:
        _falhar(
            "FORMATO_INVALIDO",
            "codigo %r nao tem 3 partes separadas por '-': esperado "
            "UF-CCCCCCC-HHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHH" % codigo,
        )
    uf, ibge, hexa = partes
    if len(uf) != 2 or not uf.isalpha():
        _falhar("FORMATO_INVALIDO", "UF invalida: %r (esperado 2 letras)" % uf)
    if len(ibge) != 7 or not ibge.isdigit():
        _falhar(
            "FORMATO_INVALIDO",
            "codigo IBGE invalido: %r (esperado 7 digitos)" % ibge,
        )
    if len(hexa) != 32 or any(c not in "0123456789ABCDEF" for c in hexa):
        _falhar(
            "FORMATO_INVALIDO",
            "sufixo invalido: %r (esperado 32 caracteres hexadecimais)" % hexa,
        )
    if not RE_CAR.match(bruto):
        _falhar("FORMATO_INVALIDO", "codigo %r fora do formato esperado" % codigo)
    return bruto


def verificar_escopo(car_normalizado: str) -> Dict[str, str]:
    """Checa UF = MG e municipio entre os 8 do escopo v0.1."""
    uf, ibge, _ = car_normalizado.split("-")
    if uf != UF_ESCOPO:
        _falhar(
            "FORA_DO_ESCOPO",
            "UF %s fora do escopo v0.1 (so MG)" % uf,
        )
    municipio = MUNICIPIOS_ESCOPO.get(ibge)
    if municipio is None:
        _falhar(
            "FORA_DO_ESCOPO",
            "municipio IBGE %s fora do escopo v0.1 (8 municipios de MG: %s)"
            % (ibge, ", ".join(sorted(MUNICIPIOS_ESCOPO.values()))),
        )
    return {"uf": uf, "ibge": ibge, "municipio": municipio}


_RE_DMS = re.compile(
    r"^\s*(\d+)\s*[°º]\s*(\d+)\s*[′']\s*([\d.,]+)\s*[\"″]?\s*([NSEWnsew])\s*$"
)


def dms_para_decimal(valor) -> Optional[float]:
    """Converte coordenada DMS ("20°50'17.875\"S") ou decimal para float."""
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor).strip()
    if not texto:
        return None
    m = _RE_DMS.match(texto)
    if m:
        graus, minutos, segundos, hemisferio = m.groups()
        dec = float(graus) + float(minutos) / 60.0 + float(segundos.replace(",", ".")) / 3600.0
        if hemisferio.upper() in ("S", "W"):
            dec = -dec
        return dec
    try:
        return float(texto.replace(",", "."))
    except ValueError:
        return None


# --------------------------------------------------------------------------
# HTTP — transporte: rede do QGIS (primario, dentro do QGIS) ou urllib
# (fallback, fora do QGIS). Pausa de 0,5 s entre consultas.
# --------------------------------------------------------------------------
_ULTIMA_CHAMADA = 0.0


def _pausar() -> None:
    global _ULTIMA_CHAMADA
    agora = time.monotonic()
    espera = PAUSA_ENTRE_CONSULTAS - (agora - _ULTIMA_CHAMADA)
    if espera > 0:
        time.sleep(espera)
    _ULTIMA_CHAMADA = time.monotonic()


def _transporte_http() -> str:
    """'qgis' quando o modulo roda dentro do QGIS, 'urllib' fora dele.

    O Python embutido do QGIS 3.42 usa um OpenSSL que nao negocia o
    handshake TLS com o GeoServer do SICAR (SSLV3_ALERT_HANDSHAKE_FAILURE,
    06/12/2026); a pilha de rede do proprio QGIS (Qt) carrega o mesmo
    WFS como camada sem problema — por isso ela e o transporte
    primario dentro do QGIS.
    """
    return "qgis" if _QGIS_REDE else "urllib"


def _http_get_urllib_uma(url: str, timeout: int):
    """Uma tentativa GET com urllib. Devolve (status, corpo).

    Erros 4xx voltam como (status, corpo); 5xx e erro de rede levantam
    para o retry do chamador.
    """
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, */*"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as exc:
        try:
            corpo = exc.read()
        except Exception:
            corpo = b""
        if 400 <= exc.code < 500:
            return int(exc.code), corpo
        raise
    except (urllib.error.URLError, TimeoutError, OSError):
        raise


def _http_get_qgis_uma(url: str, timeout: int):
    """Uma tentativa GET com QgsBlockingNetworkRequest (rede do QGIS).

    Devolve (status, corpo). Erros 4xx voltam como (status, corpo);
    erro de rede/timeout levanta RuntimeError para o retry do chamador.
    Usa os globais QgsBlockingNetworkRequest/QUrl/QNetworkRequest para
    o autoteste poder injetar um transporte falso (monkeypatch).
    Dentro do QGIS o timeout efetivo e o de Opcoes > Rede do QGIS
    (padrao 60 s) — QgsBlockingNetworkRequest nao tem setTimeout, por
    isso o parametro `timeout` aqui nao e aplicado a requisicao.
    """
    req = QgsBlockingNetworkRequest()
    qreq = QNetworkRequest(QUrl(url))
    qreq.setRawHeader(b"User-Agent", USER_AGENT.encode("utf-8"))
    qreq.setRawHeader(b"Accept", b"application/json, */*")
    erro = req.get(qreq, forceRefresh=True)
    resposta = req.reply()
    status = None
    corpo = b""
    if resposta is not None:
        try:
            status = resposta.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        except Exception:
            status = None
        try:
            corpo = bytes(resposta.content())
        except Exception:
            corpo = b""
    if erro == QgsBlockingNetworkRequest.NoError:
        return (int(status) if status is not None else 200), corpo
    # Erro de rede: se o servidor respondeu com 4xx, devolver
    # (status, corpo) para o chamador decidir, como no urllib.
    if status is not None and 400 <= int(status) < 500:
        return int(status), corpo
    raise RuntimeError(
        "QgsBlockingNetworkRequest (%s): %s" % (erro, req.errorMessage())
    )


def _http_get(url: str, *, tentativas: int = TENTATIVAS, timeout: int = TIMEOUT_SEG):
    """GET com retry (5xx e erro de rede) e backoff. Devolve (status, corpo).

    Transporte: rede do QGIS dentro do QGIS, urllib fora dele. Erros 4xx
    nao sao repetidos: voltam como (status, corpo) para o chamador
    decidir. Erro de rede/timeout apos as tentativas vira
    WFS_INDISPONIVEL.
    """
    transporte = _transporte_http()
    ultimo_erro: Optional[Exception] = None
    for tentativa in range(1, tentativas + 1):
        _pausar()
        try:
            if transporte == "qgis":
                return _http_get_qgis_uma(url, timeout)
            return _http_get_urllib_uma(url, timeout)
        except Exception as exc:
            ultimo_erro = exc
        if tentativa < tentativas:
            time.sleep(2.0 ** (tentativa - 1))
    _falhar(
        "WFS_INDISPONIVEL",
        "servico indisponivel apos %d tentativas: %s" % (tentativas, ultimo_erro),
    )


def buscar_metadados(car: str) -> Dict[str, Any]:
    """Rota A: metadados do totalizador publico do SICAR."""
    url = URL_TOTALIZER.format(car=urllib.parse.quote(car, safe=""))
    status, corpo = _http_get(url)
    if status != 200:
        _falhar(
            "WFS_INDISPONIVEL",
            "totalizador do SICAR respondeu HTTP %s para %s" % (status, car),
        )
    texto = corpo.decode("utf-8", "replace").strip()
    if not texto:
        _falhar(
            "NAO_ENCONTRADO",
            "CAR %s nao existe na base do SICAR (totalizador retornou corpo vazio)" % car,
        )
    try:
        dados = json.loads(texto)
    except json.JSONDecodeError:
        _falhar(
            "NAO_ENCONTRADO",
            "CAR %s: totalizador retornou conteudo inesperado (nao-JSON)" % car,
        )
    if isinstance(dados, list):
        dados = dados[0] if dados else None
    if not isinstance(dados, dict) or not dados:
        _falhar(
            "NAO_ENCONTRADO",
            "CAR %s nao existe na base do SICAR" % car,
        )
    lat = dms_para_decimal(dados.get("latitude"))
    lon = dms_para_decimal(dados.get("longitude"))
    return {
        "codeProperty": dados.get("codeProperty") or car,
        "nameCity": dados.get("nameCity"),
        "nameState": dados.get("nameState"),
        "idState": dados.get("idState"),
        "fiscalModules": dados.get("fiscalModules"),
        "createdAt": dados.get("createdAt"),
        "lastRectification": dados.get("lastRectification"),
        "haRegisteredArea": dados.get("haRegisteredArea"),
        "idOrigin": dados.get("idOrigin"),
        "centroide_lon": lon,
        "centroide_lat": lat,
        "centroide_dms": {
            "latitude": dados.get("latitude"),
            "longitude": dados.get("longitude"),
        },
        "bounderBox": dados.get("bounderBox"),
        "url": url,
        "consultado_em": datetime.now().isoformat(timespec="seconds"),
    }


# --------------------------------------------------------------------------
# WFS (Rota B) — descoberta de camadas, perimetro, temas, vizinhos
# --------------------------------------------------------------------------
# Cache da descoberta por UF (a camada de perimetro e por estado).
_CACHE_CAPABILITIES: Dict[str, Dict[str, List[str]]] = {}
# Resultado da ultima descoberta (para o manifesto e para o console):
# {"sucesso": bool, "erro": str, "descobertos": {grupo: [nomes]},
#  "ordem_tentada": {grupo: [nomes]}}.
_INFO_DESCOBERTA: Dict[str, Any] = {}


def _ordenar_candidatos(nomes: List[str]) -> List[str]:
    """Nome nu (sem workspace) primeiro, depois o com prefixo.

    O nome nu e o comprovado em campo no workspace antigo (o link do
    teste usava typeName=iru e os dados voltaram); no workspace novo
    (sicar) o nome nu e sicar_imoveis_mg e o prefixado e
    sicar:sicar_imoveis_mg. Ordem estavel dentro de cada grupo
    (descobertos antes dos documentados).
    """
    nus = [n for n in nomes if ":" not in n]
    prefixados = [n for n in nomes if ":" in n]
    return nus + prefixados


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def descobrir_camadas(car: Optional[str] = None) -> Dict[str, List[str]]:
    """GetCapabilities do WFS; classifica as camadas por padrao de nome.

    Devolve {grupo: [typeName, ...]}. Se a descoberta falhar (rede ou
    XML inesperado), volta a lista documentada de candidatos. O grupo
    `perimetro` e montado a partir da UF do CAR (camada por estado
    sicar:sicar_imoveis_<uf>); sem CAR, usa a UF do escopo (MG).
    """
    global _CACHE_CAPABILITIES, _INFO_DESCOBERTA
    uf = (car[:2] if car else UF_ESCOPO).lower()
    if uf in _CACHE_CAPABILITIES:
        return _CACHE_CAPABILITIES[uf]
    import xml.etree.ElementTree as ET

    grupos = ["perimetro"] + list(CANDIDATOS_CAMADAS)
    resultado: Dict[str, List[str]] = {g: [] for g in grupos}
    descobertos: Dict[str, List[str]] = {g: [] for g in grupos}
    sucesso = False
    erro_descoberta = ""
    try:
        url = URL_WFS + "?" + urllib.parse.urlencode(
            {"service": "WFS", "version": "2.0.0", "request": "GetCapabilities"}
        )
        status, corpo = _http_get(url)
        if status == 200:
            raiz = ET.fromstring(corpo.decode("utf-8", "replace"))
            for el in raiz.iter():
                if _local(el.tag) != "FeatureType":
                    continue
                nome = None
                for filho in el:
                    if _local(filho.tag) == "Name" and filho.text:
                        nome = filho.text.strip()
                        break
                if not nome:
                    continue
                grupo = _classificar_camada(nome)
                if grupo and nome not in resultado[grupo]:
                    resultado[grupo].append(nome)
                    descobertos[grupo].append(nome)
            sucesso = True
        else:
            erro_descoberta = "HTTP %s" % status
            LOG.warning("GetCapabilities respondeu HTTP %s — usando candidatos documentados",
                        status)
    except Exception as exc:  # descoberta falhou: fallback documentado
        erro_descoberta = str(exc)
        LOG.warning("GetCapabilities falhou (%s) — usando candidatos documentados", exc)
    # Completa com os candidatos documentados (a descoberta pode nao
    # trazer uma camada que existe, e vice-versa). O perimetro e por
    # estado (UF do CAR); os temas usam os candidatos documentados.
    for cand in _candidatos_perimetro(uf):
        if cand not in resultado["perimetro"]:
            resultado["perimetro"].append(cand)
    for grupo, candidatos in CANDIDATOS_CAMADAS.items():
        for cand in candidatos:
            if cand not in resultado[grupo]:
                resultado[grupo].append(cand)
    # Nome nu primeiro em cada grupo (comprovado em campo; ver
    # _ordenar_candidatos).
    for grupo in resultado:
        resultado[grupo] = _ordenar_candidatos(resultado[grupo])
    _INFO_DESCOBERTA = {
        "sucesso": sucesso,
        "erro": erro_descoberta,
        "descobertos": {g: list(v) for g, v in descobertos.items() if v},
        "ordem_tentada": {g: list(v) for g, v in resultado.items()},
    }
    _CACHE_CAPABILITIES[uf] = resultado
    return resultado


def _imprimir_descoberta() -> None:
    """Mostra no console o resultado do GetCapabilities (visivel ao usuario).

    O usuario cola essa saida de volta: ela diz quais nomes de camada o
    servidor anunciou e em que ordem serao tentados.
    """
    info = _INFO_DESCOBERTA
    if info.get("sucesso"):
        partes = []
        for grupo, nomes in info.get("descobertos", {}).items():
            partes.append("%s=%s" % (grupo, ",".join(nomes)))
        print("GetCapabilities: OK — camadas descobertas: %s"
              % ("; ".join(partes) if partes else "nenhuma classificada"))
    else:
        print("GetCapabilities: falhou (%s) — usando candidatos documentados"
              % (info.get("erro") or "?"))
    ordem = info.get("ordem_tentada", {})
    if ordem:
        print("ordem de tentativa: %s"
              % "; ".join("%s=%s" % (g, ",".join(v)) for g, v in ordem.items()))


def _classificar_camada(type_name: str) -> Optional[str]:
    """Classifica uma camada WFS pelo nome local (sem o workspace)."""
    local = type_name.split(":")[-1].strip().lower()
    if local == "iru" or local.startswith("sicar_imoveis"):
        return "perimetro"
    if "consolidada" in local:
        return "area_consolidada"
    if "vegetacao_nativa" in local or "vegetacao" in local:
        return "vegetacao_nativa"
    if local.startswith("arl") or "reserva_legal" in local or local.startswith("rl"):
        return "reserva_legal"
    if local.startswith("app") or "_app" in local:
        return "app"
    if "curso" in local or "hidrografia" in local:
        return "curso_dagua"
    return None


def _wfs_getfeature(type_name: str, *, cql_filter=None, bbox=None,
                    start_index=0, count=MAX_FEATURES_WFS) -> Dict[str, Any]:
    """GetFeature com output JSON; devolve o GeoJSON como dict."""
    params = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeName": type_name,
        "outputFormat": "application/json",
        "srsName": "EPSG:%d" % EPSG_ORIGEM,
        "count": str(count),
        "startIndex": str(start_index),
    }
    if cql_filter:
        params["cql_filter"] = cql_filter
    if bbox:
        # A forma estrita urn:ogc:def:crs:EPSG::4326 usa a ordem de
        # eixos definida pelo EPSG para 4326: lat,lon (y,x). A bbox
        # interna chega em lon,lat (x,y); inverter aqui. Enviar
        # lon,lat com esse URN faz o GeoServer ler uma caixa no
        # Atlantico Sul e devolver 0 feicoes (v0.1.3: 0 vizinhos
        # em todos os CARs). Ver diagnostico 2026-12-07 e secao 12
        # do autoteste.
        params["bbox"] = "%s,%s,%s,%s,urn:ogc:def:crs:EPSG::4326" % (
            bbox[1], bbox[0], bbox[3], bbox[2])
    url = URL_WFS + "?" + urllib.parse.urlencode(params)
    status, corpo = _http_get(url)
    texto = corpo.decode("utf-8", "replace")
    if status != 200:
        _falhar(
            "WFS_INDISPONIVEL",
            "WFS %s respondeu HTTP %s: %s" % (type_name, status, texto[:400]),
        )
    try:
        dados = json.loads(texto)
    except json.JSONDecodeError:
        _falhar(
            "WFS_INDISPONIVEL",
            "WFS %s retornou conteudo inesperado (nao-JSON): %s" % (type_name, texto[:400]),
        )
    if not isinstance(dados, dict) or "features" not in dados:
        _falhar(
            "WFS_INDISPONIVEL",
            "WFS %s retornou resposta sem 'features': %s" % (type_name, texto[:400]),
        )
    return dados


def _epsg_resposta_geojson(dados: Dict[str, Any]) -> int:
    """EPSG de origem da resposta GeoJSON.

    O GeoJSON (RFC 7946) nao tem membro CRS — as coordenadas sao WGS 84
    (EPSG:4326). Como o pedido usa srsName=EPSG:4674 e o GeoServer
    devolve lon/lat, registra-se 4674 (SIRGAS 2000); se a resposta
    trouxer um membro crs antigo, usa-se o EPSG dele. A diferenca
    4326/4674 e de centimetros e nao afeta a medicao.
    """
    crs = dados.get("crs")
    if isinstance(crs, dict):
        props = crs.get("properties") or {}
        nome = str(props.get("name", ""))
        m = re.search(r"EPSG[:/]+(\d+)", nome)
        if m:
            return int(m.group(1))
    return EPSG_ORIGEM


_CAMPOS_PERIMETRO_WFS = (
    "cod_imovel", "status_imovel", "condicao", "area", "m_fiscal",
    "tipo_imovel", "cod_municipio_ibge", "municipio", "uf",
    "dat_criacao", "data_atualizacao",
)


def _resumo_props_perimetro(props: Dict[str, Any]) -> Dict[str, Any]:
    """Subconjunto das propriedades da feicao de perimetro (v0.1.3).

    Campos da camada sicar:sicar_imoveis_<uf> confirmados no navegador
    em 06/12/2026; vao para origem.rota_b.propriedades_perimetro no
    manifesto (situacao e condicao do CAR, sem dado pessoal).
    """
    return {k: props.get(k) for k in _CAMPOS_PERIMETRO_WFS if k in props}


def _area_declarada_wfs(props: Dict[str, Any]) -> Optional[float]:
    """Coluna `area` (ha) da feicao WFS do perimetro, ou None."""
    try:
        valor = props.get("area")
        return float(valor) if valor is not None else None
    except (TypeError, ValueError):
        return None


def _feicao_para_tema(feicao: Dict[str, Any], epsg: int, camada: str) -> Optional[Dict[str, Any]]:
    """Converte uma feicao GeoJSON em registro de tema (ou None)."""
    props = feicao.get("properties") or {}
    geom_obj = feicao.get("geometry")
    if geom_obj is None:
        LOG.warning("feicao sem geometria na camada %s — ignorada", camada)
        return None
    try:
        geom = Geometria.de_geojson(geom_obj, epsg=epsg)
    except (ValueError, Exception) as exc:
        LOG.warning("geometria nao poligonal na camada %s — ignorada (%s)", camada, exc)
        return None
    tema = props.get("tema") or props.get("Tema") or props.get("nome") or ""
    area_decl = props.get("area")
    if area_decl is None:
        area_decl = props.get("area_ha")
    try:
        area_decl = float(area_decl) if area_decl is not None else None
    except (TypeError, ValueError):
        area_decl = None
    return {
        "tema": str(tema),
        "classe": _classificar_tema(str(tema)),
        "area_declarada_ha": area_decl,
        "camada": camada,
        "geometria": geom,
        "propriedades": {k: v for k, v in props.items() if k not in ("tema", "area")},
    }


def buscar_perimetro(car: str, camadas: Dict[str, List[str]]) -> Tuple[Geometria, Dict[str, Any]]:
    """WFS sicar_imoveis_<uf>: exatamente 1 feicao. 0 -> SEM_GEOMETRIA; >1 -> AMBIGUO.

    Cada candidato e tentado por vez: um nome de camada que o servidor
    rejeita (ex.: HTTP 404) nao aborta a busca — o proximo candidato
    (nome nu) e tentado. So depois de esgotar todos os candidatos
    levanta-se erro: WFS_INDISPONIVEL se todos falharam, SEM_GEOMETRIA
    se todos responderam sem feicao. A camada que funcionou fica em
    info["camada"]; a area declarada da feicao (`area`, ha) fica em
    info["area_declarada_wfs_ha"] e alimenta a comparacao A x declarado
    em medir_triade. Os campos novos da camada (status_imovel,
    condicao, m_fiscal, tipo_imovel, cod_municipio_ibge, dat_criacao,
    data_atualizacao) ficam em info["propriedades_resumo"] e vao para
    o manifesto.
    """
    filtro = "cod_imovel='%s'" % car
    tentadas: List[str] = []
    erros: List[str] = []
    for type_name in camadas.get("perimetro", []):
        tentadas.append(type_name)
        try:
            dados = _wfs_getfeature(type_name, cql_filter=filtro)
        except ErroCar2Geom as exc:
            erros.append("%s (%s: %s)" % (type_name, exc.codigo, exc.mensagem))
            LOG.warning("perimetro: camada %s falhou (%s) — tentando a proxima",
                        type_name, exc.mensagem)
            print("perimetro: camada %s falhou (%s) — tentando a proxima"
                  % (type_name, exc.mensagem))
            continue
        feicoes = dados.get("features", [])
        if not feicoes:
            continue
        if len(feicoes) > 1:
            codigos = [
                str((f.get("properties") or {}).get("cod_imovel") or "?")
                for f in feicoes
            ]
            _falhar(
                "AMBIGUO",
                "WFS %s retornou %d perimetros para %s (%s) — nao ha como "
                "escolher sozinho" % (type_name, len(feicoes), car, ", ".join(codigos)),
            )
        epsg = _epsg_resposta_geojson(dados)
        feicao = feicoes[0]
        props = feicao.get("properties") or {}
        if feicao.get("geometry") is None:
            _falhar("SEM_GEOMETRIA", "WFS %s retornou feicao sem geometria para %s" % (type_name, car))
        geom = Geometria.de_geojson(feicao["geometry"], epsg=epsg)
        info = {
            "camada": type_name,
            "epsg_origem": epsg,
            "propriedades": props,
            "area_declarada_wfs_ha": _area_declarada_wfs(props),
            "propriedades_resumo": _resumo_props_perimetro(props),
            "url": URL_WFS,
        }
        print("perimetro: camada %s respondeu (1 feicao)" % type_name)
        return geom, info
    if erros and len(erros) == len(tentadas):
        _falhar(
            "WFS_INDISPONIVEL",
            "WFS nao retornou perimetro para %s: todas as camadas falharam (%s)"
            % (car, "; ".join(erros)),
        )
    _falhar(
        "SEM_GEOMETRIA",
        "WFS nao retornou perimetro para %s (camadas tentadas: %s) — o CAR "
        "existe no totalizador mas o poligono nao voltou; fallback: ZIP de "
        "feicoes baixado pelo usuario" % (car, ", ".join(tentadas) or "nenhuma"),
    )


def buscar_temas(car: str, camadas: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    """Busca os temas do CAR nas camadas descobertas (mesmo cod_imovel)."""
    filtro = "cod_imovel='%s'" % car
    temas: List[Dict[str, Any]] = []
    for grupo in ("area_consolidada", "vegetacao_nativa", "app", "reserva_legal", "curso_dagua"):
        for type_name in camadas.get(grupo, []):
            try:
                dados = _wfs_getfeature(type_name, cql_filter=filtro)
            except ErroCar2Geom as exc:
                # Camada candidata inexistente no servidor: registra e segue.
                LOG.warning("camada %s nao consultavel (%s) — ignorada", type_name, exc.mensagem)
                continue
            epsg = _epsg_resposta_geojson(dados)
            for feicao in dados.get("features", []):
                reg = _feicao_para_tema(feicao, epsg, type_name)
                if reg is None:
                    continue
                if not reg["tema"]:
                    # Sem coluna `tema`: classifica pelo grupo da camada.
                    reg["tema"] = {
                        "area_consolidada": "Área Consolidada",
                        "vegetacao_nativa": "Remanescente de Vegetação Nativa",
                        "app": "APP (camada)",
                        "reserva_legal": "Reserva Legal (camada)",
                        "curso_dagua": "Curso d'água natural",
                    }.get(grupo, grupo)
                    reg["classe"] = _classificar_tema(reg["tema"])
                reg["grupo"] = grupo
                temas.append(reg)
    return temas


def _normalizar_texto(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", sem_acento.lower().strip())


def _classificar_tema(tema: str) -> str:
    """Classifica um tema do SICAR para a triade, pelo nome normalizado."""
    t = _normalizar_texto(tema)
    if t in TEMAS_CONSOLIDADA:
        return "consolidada"
    if t in TEMAS_APP_TOTAL:
        return "app_total"
    if t in TEMAS_RL_TOTAL:
        return "rl_total"
    if t in TEMAS_RL_AVERBADA:
        return "rl_averbada"
    if t in TEMAS_RL_PROPOSTA:
        return "rl_proposta"
    if t in TEMAS_REMANESCENTE:
        return "remanescente"
    if t.startswith("area de preservacao permanente") or t.startswith("app "):
        return "app_parte"
    if t.startswith("curso d'agua"):
        return "curso_dagua"
    if t == "area do imovel":
        return "perimetro"
    return "outro"


# --------------------------------------------------------------------------
# Fixture offline (TSV do teste de campo) — simula as respostas do WFS
# --------------------------------------------------------------------------
def carregar_fixture_tsv(caminho: str) -> List[Dict[str, Any]]:
    """Le o TSV (tema, area_ha, wkt) e devolve registros de tema.

    As geometrias do TSV estao em EPSG:4326, como o SICAR devolve.
    """
    import csv

    if not os.path.exists(caminho):
        raise FileNotFoundError("fixture TSV nao encontrada: %s" % caminho)
    temas: List[Dict[str, Any]] = []
    with open(caminho, "r", encoding="utf-8", newline="") as fh:
        leitor = csv.DictReader(fh, delimiter="\t")
        for linha in leitor:
            wkt = (linha.get("wkt") or "").strip()
            if not wkt:
                continue
            tema = (linha.get("tema") or "").strip()
            try:
                area_decl = float(linha.get("area_ha"))
            except (TypeError, ValueError):
                area_decl = None
            temas.append({
                "tema": tema,
                "classe": _classificar_tema(tema),
                "area_declarada_ha": area_decl,
                "camada": "fixture_tsv",
                "geometria": Geometria.de_wkt(wkt, epsg=EPSG_ORIGEM_GEOJSON),
                "propriedades": {},
            })
    if not temas:
        raise ValueError("fixture TSV sem linhas validas: %s" % caminho)
    return temas


def localizar_fixture(caminho: Optional[str] = None) -> Optional[str]:
    """Procura o TSV da caso de referência em locais conhecidos."""
    candidatos: List[str] = []
    if caminho:
        candidatos.append(caminho)
    candidatos.append(
        os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "fazendas_caso_referencia", "wfs", "caso_referencia_wfs_temas.tsv",
        )
    )
    candidatos.append(os.path.expanduser(
        "~/workspace/your_files/fazendas_caso_referencia/wfs/caso_referencia_wfs_temas.tsv"
    ))
    for cand in candidatos:
        if os.path.exists(cand):
            return cand
    return None




# --------------------------------------------------------------------------
# ZIP de feicoes do SICAR (modo offline) — v0.1.5
# --------------------------------------------------------------------------
# Nomes de camada/arquivo comuns no ZIP baixado do SICAR, mapeados para
# o tema canonico da triade quando a feicao nao traz a coluna `tema`.
_TEMAS_POR_NOME_CAMADA = {
    "area_imovel": "Área do Imovel",
    "area_do_imovel": "Área do Imovel",
    "imovel": "Área do Imovel",
    "perimetro": "Área do Imovel",
    "area_consolidada": "Area Consolidada",
    "consolidada": "Area Consolidada",
    "app": "APP Total",
    "app_total": "APP Total",
    "area_preservacao_permanente": "APP Total",
    "reserva_legal": "Area de Reserva Legal Total",
    "arl": "Area de Reserva Legal Total",
    "reserva_legal_total": "Area de Reserva Legal Total",
    "reserva_legal_averbada": "Reserva Legal Averbada",
    "reserva_legal_proposta": "Reserva Legal Proposta",
    "remanescente": "Remanescente de Vegetacao Nativa",
    "vegetacao_nativa": "Remanescente de Vegetacao Nativa",
}


def _tema_por_nome(nome_camada):
    chave = _normalizar_texto(nome_camada).replace(" ", "_").replace("-", "_")
    chave = re.sub(r"[^a-z0-9_]", "", chave)
    for padrao, tema in _TEMAS_POR_NOME_CAMADA.items():
        if padrao in chave:
            return tema
    return nome_camada


def carregar_zip_sicar(caminho):
    """Le o ZIP de feicoes do SICAR e devolve registros de tema.

    Aceita shapefiles (via GDAL/ogr, ambiente QGIS) e GeoJSON dentro do
    ZIP (leitura pura, sem GDAL). O tema vem da coluna `tema` quando
    existe; senao, do nome da camada/arquivo. Geometrias sao lidas no
    CRS declarado da camada (SICAR devolve geografico); a reprojecao
    para EPSG:31983 acontece no pipeline, como no modo online.
    Tema ausente nao e inventado: ele simplesmente nao entra, e a
    triade registra a ausencia (ex.: B_AUSENTE).
    """
    if not caminho or not os.path.exists(caminho):
        raise FileNotFoundError("ZIP do SICAR nao encontrado: %s" % caminho)
    temas = []
    with zipfile.ZipFile(caminho) as zf:
        nomes = zf.namelist()
        geojsons = [n for n in nomes if n.lower().endswith((".geojson", ".json"))]
        shps = [n for n in nomes if n.lower().endswith(".shp")]
        for nome in geojsons:
            dados = json.loads(zf.read(nome).decode("utf-8"))
            feicoes = dados.get("features", []) if isinstance(dados, dict) else []
            camada = os.path.splitext(os.path.basename(nome))[0]
            for feat in feicoes:
                geom_obj = feat.get("geometry")
                if not geom_obj:
                    continue
                props = feat.get("properties") or {}
                tema = (props.get("tema") or props.get("TEMA")
                        or _tema_por_nome(camada))
                try:
                    area_decl = float(props.get("area_ha") or props.get("area"))
                except (TypeError, ValueError):
                    area_decl = None
                temas.append({
                    "tema": tema,
                    "classe": _classificar_tema(tema),
                    "area_declarada_ha": area_decl,
                    "camada": camada,
                    "geometria": Geometria.de_geojson(geom_obj, epsg=EPSG_ORIGEM_GEOJSON),
                    "propriedades": props,
                })
        if shps:
            try:
                from osgeo import ogr
            except ImportError:
                raise ErroCar2Geom(
                    "WFS_INDISPONIVEL",
                    "ZIP com shapefiles exige GDAL (rode no QGIS); "
                    "GeoJSON dentro do ZIP e lido sem GDAL.")
            for nome in shps:
                fonte = ogr.Open("/vsizip/%s/%s" % (os.path.abspath(caminho), nome))
                if fonte is None:
                    continue
                camada_ogr = fonte.GetLayer(0)
                camada = os.path.splitext(os.path.basename(nome))[0]
                srs = camada_ogr.GetSpatialRef()
                epsg = EPSG_ORIGEM_GEOJSON
                if srs is not None:
                    srs.AutoIdentifyEPSG()
                    codigo = srs.GetAuthorityCode(None)
                    if codigo:
                        epsg = int(codigo)
                for feat in camada_ogr:
                    g = feat.GetGeometryRef()
                    if g is None or g.IsEmpty():
                        continue
                    props = {feat.GetFieldDefnRef(i).GetName(): feat.GetField(i)
                             for i in range(feat.GetFieldCount())}
                    tema = (props.get("tema") or props.get("TEMA")
                            or _tema_por_nome(camada))
                    try:
                        area_decl = float(props.get("area_ha") or props.get("area"))
                    except (TypeError, ValueError):
                        area_decl = None
                    temas.append({
                        "tema": tema,
                        "classe": _classificar_tema(tema),
                        "area_declarada_ha": area_decl,
                        "camada": camada,
                        "geometria": Geometria.de_wkt(g.ExportToWkt(), epsg=epsg),
                        "propriedades": props,
                    })
    if not temas:
        raise ErroCar2Geom(
            "SEM_GEOMETRIA",
            "ZIP sem feicoes legiveis (shapefile ou GeoJSON): %s" % caminho)
    return temas


def autoteste_zip():
    """Autoteste do modo offline com ZIP sintetico (GeoJSON).

    Quadrado de ~0,01 grau perto de Santo Antonio do Amparo: perimetro
    com consolidada, APP e RL dentro. Confere B e C preenchidos, fonte
    de cada campo e ausencia honesta quando um tema falta.
    """
    import tempfile
    base_lon, base_lat, d = -44.92, -20.96, 0.01

    def quadrado(fx0, fy0, fx1, fy1):
        x0, y0 = base_lon + fx0 * d, base_lat + fy0 * d
        x1, y1 = base_lon + fx1 * d, base_lat + fy1 * d
        return {"type": "Polygon", "coordinates": [[
            [x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}

    def camada(tema, geom):
        return json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"tema": tema},
             "geometry": geom}]}).encode("utf-8")

    with tempfile.TemporaryDirectory() as tmp:
        zip_p = os.path.join(tmp, "sicar_teste.zip")
        with zipfile.ZipFile(zip_p, "w") as zf:
            zf.writestr("area_imovel.geojson", camada("Área do Imovel", quadrado(0, 0, 1, 1)))
            zf.writestr("area_consolidada.geojson", camada("Area Consolidada", quadrado(0, 0, 0.6, 1)))
            zf.writestr("app.geojson", camada("APP Total", quadrado(0, 0, 1, 0.1)))
            zf.writestr("reserva_legal.geojson",
                        camada("Area de Reserva Legal Total", quadrado(0.8, 0, 1, 1)))
        resumo = executar("MG-3159902-" + "0" * 32, saida=tmp, offline_zip=zip_p)
        assert resumo["area_total_ha"] > 0, "A vazio"
        assert resumo["area_consolidada_ha"] is not None, "B nao preenchido"
        assert resumo["area_util_ha"] is not None, "C nao preenchido"
        fontes = resumo.get("fontes_triade") or {}
        assert fontes.get("B") and "ZIP" in fontes["B"], "fonte de B ausente"
        # tema ausente: sem consolidada, B volta a ser null com alerta
        zip2 = os.path.join(tmp, "sicar_sem_b.zip")
        with zipfile.ZipFile(zip2, "w") as zf:
            zf.writestr("area_imovel.geojson", camada("Área do Imovel", quadrado(0, 0, 1, 1)))
        resumo2 = executar("MG-3159902-" + "0" * 32, saida=tmp, offline_zip=zip2)
        assert resumo2["area_consolidada_ha"] is None, "B devia ser null sem o tema"
    print("car2geom v%s autoteste ZIP offline OK." % VERSAO)
    return True


# --------------------------------------------------------------------------
# Triade A/B/C
# --------------------------------------------------------------------------
DECISOES_PROVISORIAS = [
    {
        "id": "sobreposicao-30pct",
        "decisao": "Sobreposicao medida e reportada; nao bloqueia o pipeline.",
        "base": "Decisao do usuario em 2026-12-06 (correcao de escopo): o "
                "30% nao tem base legal; sobreposicao e materia de revisao "
                "do IEF/retificacao posterior; o SICAR aceitar o cadastro "
                "nao valida a geometria.",
        "status": "decidido pelo usuario",
    },
    {
        "id": "tolerancia-area-A",
        "decisao": "Alerta quando |A medido - declarado| / declarado > 1%, "
                   "comparado contra o totalizador (haRegisteredArea) E "
                   "contra a coluna `area` da feicao WFS do perimetro.",
        "status": "pendente de confirmacao do usuario",
    },
    {
        "id": "B-ausente",
        "decisao": "B=null; C continua calculado (C = A - RL legal - APP); "
                   "alerta B_AUSENTE.",
        "status": "pendente de confirmacao do usuario",
    },
    {
        "id": "typenames-temas",
        "decisao": "Descoberta em runtime via GetCapabilities do WFS "
                   "(workspace sicar), com lista documentada de candidatos "
                   "como fallback. Camada de perimetro por estado "
                   "sicar:sicar_imoveis_<uf> (MG confirmada no navegador "
                   "em 06/12/2026). Camadas de temas AINDA NAO CONFIRMADAS "
                   "nesse workspace: se nenhuma for anunciada, APP/RL/"
                   "consolidada ficam ausentes com alertas e seguem vindo "
                   "do ZIP de feicoes (modo offline). Endpoint antigo "
                   "consulta_publica/ows MORTO em 06/12/2026 (HTTP 404).",
        "status": "implementado; confirmar os nomes exatos dos temas com o uso",
    },
    {
        "id": "divergencia-tema",
        "decisao": "Usa-se a area medida da geometria; alerta "
                   "DIVERGENCIA_AREA_TEMA quando > 1%. Caso conhecido: APP "
                   "de Rios da caso de referência (SICAR 4,8585 ha vs geometria "
                   "4,4985 ha).",
        "status": "implementado",
    },
    {
        "id": "regra-maior-vs-soma",
        "decisao": "Sem efeito para bloqueio; os dois agregados (maior e "
                   "soma) sao medidos e registrados.",
        "status": "sem efeito (decisao do usuario 2026-12-06)",
    },
]

REGRA_SOBREPOSICAO_TEXTO = (
    "Sobreposicao medida e reportada; nao trava o pipeline. Sobreposicao "
    "e materia de revisao do IEF/retificacao posterior: o SICAR aceitar o "
    "cadastro nao valida a geometria e o proprietario sera chamado para "
    "retificar depois. O laudo aponta o vizinho e a area para o "
    "proprietario retificar quando chamado. (Decisao do usuario, 2026-12-06.)"
)


def _somar_areas(temas_medidos, classe):
    return sum(t["area_medida_ha"] for t in temas_medidos if t["classe"] == classe)


def medir_triade(perimetro_31983, temas, metadados=None,
                 tolerancia_area=TOLERANCIA_AREA, area_declarada_wfs=None):
    """Mede a triade A/B/C e os temas; devolve (triade, temas_medidos, alertas).

    A = area do perimetro (EPSG:31983). B = area consolidada declarada.
    C = A - RL legal (20% de A) - APP. Usa-se a area MEDIDA da geometria;
    divergencia contra a coluna `area` do SICAR acima de 1% vira alerta.
    A area declarada e comparada duas vezes: contra o totalizador
    (haRegisteredArea, DIVERGENCIA_AREA_A) e contra a coluna `area` da
    feicao WFS do perimetro (area_declarada_wfs, DIVERGENCIA_AREA_WFS).
    """
    alertas: List[Dict[str, Any]] = []
    area_a_ha = perimetro_31983.area_m2() / 1e4

    temas_medidos: List[Dict[str, Any]] = []
    for tema in temas:
        geom = tema["geometria"]
        try:
            geom_v, info = validar_geometria(geom, tema["tema"])
        except ErroCar2Geom as exc:
            alertas.append({
                "codigo": "TEMA_INVALIDO",
                "tema": tema["tema"],
                "mensagem": "%s — tema excluido da triade" % exc.mensagem,
            })
            LOG.warning("tema %s excluido: %s", tema["tema"], exc.mensagem)
            continue
        geom_31983 = geom_v.reprojetar(EPSG_DESTINO)
        area_medida = geom_31983.area_m2() / 1e4
        declarado = tema.get("area_declarada_ha")
        divergencia_pct = None
        if declarado is not None and declarado > 0:
            divergencia_pct = 100.0 * (area_medida - declarado) / declarado
            if abs(divergencia_pct) > 100.0 * TOLERANCIA_DIVERGENCIA_TEMA:
                alertas.append({
                    "codigo": "DIVERGENCIA_AREA_TEMA",
                    "tema": tema["tema"],
                    "area_declarada_ha": round(declarado, 4),
                    "area_medida_ha": round(area_medida, 4),
                    "divergencia_pct": round(divergencia_pct, 2),
                    "mensagem": "SICAR declara %.4f ha e a geometria mede %.4f ha "
                                "(%+.2f%%) — usa-se a area medida" % (
                                    declarado, area_medida, divergencia_pct),
                })
        temas_medidos.append({
            "tema": tema["tema"],
            "classe": tema["classe"],
            "camada": tema.get("camada"),
            "grupo": tema.get("grupo"),
            "area_declarada_ha": declarado,
            "area_medida_ha": round(area_medida, 4),
            "divergencia_pct": (round(divergencia_pct, 2) if divergencia_pct is not None else None),
            "geometria": geom_31983,
            "valida_original": info["valida_original"],
            "alterada_makevalid": info["alterada"],
        })

    b_ha = _somar_areas(temas_medidos, "consolidada")
    if b_ha <= 0:
        b_ha = None
        alertas.append({
            "codigo": "B_AUSENTE",
            "mensagem": "area consolidada nao declarada no CAR — B=null; "
                        "C continua calculado (C = A - RL legal - APP)",
        })

    # APP: prefere o tema "APP Total"; senao, uniao das partes APP.
    app_total = _somar_areas(temas_medidos, "app_total")
    app_ha = None
    if app_total > 0:
        app_ha = app_total
    else:
        partes = [t for t in temas_medidos if t["classe"] == "app_parte"]
        if partes:
            try:
                uniao = partes[0]["geometria"].uniao([t["geometria"] for t in partes[1:]])
                app_ha = uniao.area_m2() / 1e4
            except OperacaoNaoSuportada as exc:
                alertas.append({
                    "codigo": "APP_TOTAL_AUSENTE",
                    "mensagem": "sem tema APP Total e %s — APP=null; C nao calculado" % exc,
                })
    if app_ha is None and not any(a["codigo"] == "APP_TOTAL_AUSENTE" for a in alertas):
        alertas.append({
            "codigo": "APP_AUSENTE",
            "mensagem": "nenhum tema de APP retornado — APP=null; C nao calculado",
        })

    # RL: prefere "Area de Reserva Legal Total"; senao, averbada + proposta
    # (por definicao disjuntas: soma, nao uniao).
    rl_total = _somar_areas(temas_medidos, "rl_total")
    rl_ha = None
    if rl_total > 0:
        rl_ha = rl_total
    else:
        soma_rl = _somar_areas(temas_medidos, "rl_averbada") + _somar_areas(temas_medidos, "rl_proposta")
        if soma_rl > 0:
            rl_ha = soma_rl
    rl_exigida_ha = FRACAO_RL_LEGAL * area_a_ha
    deficit_rl_ha = (rl_exigida_ha - rl_ha) if rl_ha is not None else None

    c_ha = None
    if app_ha is not None:
        c_ha = area_a_ha - rl_exigida_ha - app_ha

    if metadados and metadados.get("haRegisteredArea"):
        try:
            declarada = float(metadados["haRegisteredArea"])
            if declarada > 0:
                dif = 100.0 * (area_a_ha - declarada) / declarada
                if abs(dif) > 100.0 * tolerancia_area:
                    alertas.append({
                        "codigo": "DIVERGENCIA_AREA_A",
                        "area_declarada_ha": declarada,
                        "area_medida_ha": round(area_a_ha, 4),
                        "divergencia_pct": round(dif, 2),
                        "mensagem": "area medida (%.4f ha) diverge %.2f%% da area "
                                    "declarada no totalizador (%.2f ha)" % (
                                        area_a_ha, dif, declarada),
                    })
        except (TypeError, ValueError):
            pass

    if area_declarada_wfs is not None:
        try:
            declarada_wfs = float(area_declarada_wfs)
            if declarada_wfs > 0:
                dif_wfs = 100.0 * (area_a_ha - declarada_wfs) / declarada_wfs
                if abs(dif_wfs) > 100.0 * tolerancia_area:
                    alertas.append({
                        "codigo": "DIVERGENCIA_AREA_WFS",
                        "area_declarada_ha": declarada_wfs,
                        "area_medida_ha": round(area_a_ha, 4),
                        "divergencia_pct": round(dif_wfs, 2),
                        "mensagem": "area medida (%.4f ha) diverge %.2f%% da area "
                                    "declarada na feicao WFS (%.2f ha)" % (
                                        area_a_ha, dif_wfs, declarada_wfs),
                    })
        except (TypeError, ValueError):
            pass

    triade = {
        "area_total_ha": round(area_a_ha, 4),
        "area_declarada_wfs_ha": (round(float(area_declarada_wfs), 4)
                                  if area_declarada_wfs is not None else None),
        "area_consolidada_ha": (round(b_ha, 4) if b_ha is not None else None),
        "area_util_ha": (round(c_ha, 4) if c_ha is not None else None),
        "app_total_ha": (round(app_ha, 4) if app_ha is not None else None),
        "reserva_legal_total_ha": (round(rl_ha, 4) if rl_ha is not None else None),
        "reserva_legal_exigida_ha": round(rl_exigida_ha, 4),
        "deficit_reserva_legal_ha": (round(deficit_rl_ha, 4) if deficit_rl_ha is not None else None),
        "remanescente_ha": round(_somar_areas(temas_medidos, "remanescente"), 4),
        "perimetro_m": round(perimetro_31983.perimetro_m(), 2),
        "n_vertices": perimetro_31983.n_vertices(incluir_fechamento=False),
        "n_vertices_wkt": perimetro_31983.n_vertices(incluir_fechamento=True),
    }
    return triade, temas_medidos, alertas


def _medir_sobreposicao(perimetro_31983, vizinhos):
    """Mede a sobreposicao contra geometrias vizinhas (ja em EPSG:31983).

    vizinhos: lista de (codigo_car, geometria_31983, propriedades).
    Devolve o bloco de sobreposicao — medicao, nunca bloqueio.
    """
    area_a_ha = perimetro_31983.area_m2() / 1e4
    registros: List[Dict[str, Any]] = []
    for codigo_viz, geom_viz, props in vizinhos:
        try:
            inter = perimetro_31983.interseccao(geom_viz)
            area_inter_ha = inter.area_m2() / 1e4
        except OperacaoNaoSuportada as exc:
            return {
                "verificada": False,
                "motivo": "motor sem intersecao: %s" % exc,
                "total_ha": 0.0, "total_pct_A": 0.0,
                "maior_pct_A": 0.0, "soma_pct_A": 0.0,
                "n_vizinhos": 0, "vizinhos": [],
            }
        if area_inter_ha <= 0:
            continue
        registros.append({
            "codigo_car": codigo_viz,
            "area_interseccao_ha": round(area_inter_ha, 4),
            "pct_A": round(100.0 * area_inter_ha / area_a_ha, 4) if area_a_ha else 0.0,
            "area_declarada_ha": (props or {}).get("area"),
            "geometria_interseccao": inter,
        })
    total_ha = sum(r["area_interseccao_ha"] for r in registros)
    soma_pct = sum(r["pct_A"] for r in registros)
    maior_pct = max((r["pct_A"] for r in registros), default=0.0)
    return {
        "verificada": True,
        "motivo": None,
        "regra": REGRA_SOBREPOSICAO_TEXTO,
        "total_ha": round(total_ha, 4),
        "total_pct_A": round(100.0 * total_ha / area_a_ha, 4) if area_a_ha else 0.0,
        "maior_pct_A": round(maior_pct, 4),
        "soma_pct_A": round(soma_pct, 4),
        "n_vizinhos": len(registros),
        "vizinhos": sorted(registros, key=lambda r: -r["area_interseccao_ha"]),
    }


# --------------------------------------------------------------------------
# Saidas: GeoJSON, GeoPackage, SHP zip, manifesto, resumo
# --------------------------------------------------------------------------
def _sha256_arquivo(caminho: str) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as fh:
        for bloco in iter(lambda: fh.read(65536), b""):
            h.update(bloco)
    return h.hexdigest()


def _camada_saida(registro: Dict[str, Any]) -> str:
    """Camada de saida de um registro (perimetro/temas/vizinhos)."""
    if registro.get("camada_saida"):
        return registro["camada_saida"]
    classe = registro.get("classe")
    return {
        "perimetro": "perimetro",
        "consolidada": "area_consolidada",
        "app_total": "app",
        "app_parte": "app",
        "rl_total": "reserva_legal",
        "rl_averbada": "reserva_legal",
        "rl_proposta": "reserva_legal",
        "remanescente": "vegetacao_nativa",
        "curso_dagua": "curso_dagua",
        "outro": "outros_temas",
    }.get(classe, "outros_temas")


def escrever_geojson(caminho: str, car: str, registros: List[Dict[str, Any]]) -> str:
    """GeoJSON (EPSG:4326) com perimetro + temas + vizinhos."""
    features = []
    for reg in registros:
        g4326 = reg["geometria"].reprojetar(EPSG_ORIGEM_GEOJSON)
        features.append({
            "type": "Feature",
            "properties": {
                "cod_imovel": car,
                "camada": reg["camada_saida"],
                "tema": reg["tema"],
                "area_ha": reg["area_ha"],
                "area_declarada_ha": reg.get("area_declarada_ha"),
            },
            "geometry": g4326.geojson(),
        })
    colecao = {"type": "FeatureCollection", "features": features}
    with open(caminho, "w", encoding="utf-8") as fh:
        json.dump(colecao, fh, ensure_ascii=False, indent=2)
    return caminho


def _agrupar_registros(registros):
    grupos: Dict[str, List[Dict[str, Any]]] = {}
    for reg in registros:
        grupos.setdefault(reg["camada_saida"], []).append(reg)
    return grupos


def escrever_gpkg(caminho: str, car: str, registros: List[Dict[str, Any]]) -> Optional[str]:
    """GeoPackage EPSG:31983 (so com ogr; sem ogr devolve None)."""
    if not _OGR:
        LOG.warning("GDAL indisponivel — GeoPackage nao gerado")
        return None
    driver = ogr.GetDriverByName("GPKG")
    if os.path.exists(caminho):
        driver.DeleteDataSource(caminho)
    ds = driver.CreateDataSource(caminho)
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(EPSG_DESTINO)
    for camada, regs in _agrupar_registros(registros).items():
        layer = ds.CreateLayer(camada, srs, ogr.wkbMultiPolygon)
        for nome, tipo in (
            ("cod_imovel", ogr.OFTString),
            ("tema", ogr.OFTString),
            ("area_ha", ogr.OFTReal),
            ("area_decl", ogr.OFTReal),
        ):
            campo = ogr.FieldDefn(nome, tipo)
            if tipo == ogr.OFTString:
                campo.SetWidth(254)
            layer.CreateField(campo)
        for reg in regs:
            feat = ogr.Feature(layer.GetLayerDefn())
            feat.SetField("cod_imovel", car)
            feat.SetField("tema", str(reg["tema"])[:254])
            feat.SetField("area_ha", float(reg["area_ha"]))
            if reg.get("area_declarada_ha") is not None:
                feat.SetField("area_decl", float(reg["area_declarada_ha"]))
            geom_ogr = ogr.CreateGeometryFromWkt(reg["geometria"].wkt())
            if geom_ogr.GetGeometryName() == "POLYGON":
                mp = ogr.Geometry(ogr.wkbMultiPolygon)
                mp.AddGeometry(geom_ogr)
                geom_ogr = mp
            feat.SetGeometry(geom_ogr)
            layer.CreateFeature(feat)
    ds = None
    return caminho


def escrever_shapefile_zip(caminho_zip: str, car: str, registros: List[Dict[str, Any]]) -> Optional[str]:
    """SHP zip EPSG:31983 (so com ogr; sem ogr devolve None)."""
    if not _OGR:
        LOG.warning("GDAL indisponivel — shapefile nao gerado")
        return None
    import shutil
    import tempfile

    tmp = tempfile.mkdtemp(prefix="car2geom_shp_")
    try:
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(EPSG_DESTINO)
        driver = ogr.GetDriverByName("ESRI Shapefile")
        for camada, regs in _agrupar_registros(registros).items():
            base = os.path.join(tmp, camada)
            ds = driver.CreateDataSource(base + ".shp")
            layer = ds.CreateLayer(camada, srs, ogr.wkbPolygon)
            for nome, tipo in (
                ("cod_imovel", ogr.OFTString),
                ("tema", ogr.OFTString),
                ("area_ha", ogr.OFTReal),
                ("area_decl", ogr.OFTReal),
            ):
                campo = ogr.FieldDefn(nome, tipo)
                if tipo == ogr.OFTString:
                    campo.SetWidth(254 if nome == "tema" else 64)
                layer.CreateField(campo)
            for reg in regs:
                # Shapefile: um poligono por feicao (multipoligono vira
                # varias feicoes com os mesmos atributos).
                geom_ogr = ogr.CreateGeometryFromWkt(reg["geometria"].wkt())
                partes = []
                if geom_ogr.GetGeometryName() == "MULTIPOLYGON":
                    for i in range(geom_ogr.GetGeometryCount()):
                        partes.append(geom_ogr.GetGeometryRef(i).Clone())
                else:
                    partes = [geom_ogr]
                for parte in partes:
                    feat = ogr.Feature(layer.GetLayerDefn())
                    feat.SetField("cod_imovel", car)
                    feat.SetField("tema", str(reg["tema"])[:254])
                    feat.SetField("area_ha", float(reg["area_ha"]))
                    if reg.get("area_declarada_ha") is not None:
                        feat.SetField("area_decl", float(reg["area_declarada_ha"]))
                    feat.SetGeometry(parte)
                    layer.CreateFeature(feat)
            ds = None
            prj = os.path.join(tmp, camada + ".prj")
            srs_esri = srs.Clone()
            srs_esri.MorphToESRI()
            with open(prj, "w", encoding="utf-8") as fh:
                fh.write(srs_esri.ExportToWkt())
            with open(os.path.join(tmp, camada + ".cpg"), "w", encoding="utf-8") as fh:
                fh.write("UTF-8")
        with zipfile.ZipFile(caminho_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for nome in sorted(os.listdir(tmp)):
                zf.write(os.path.join(tmp, nome), nome)
        return caminho_zip
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def montar_resumo(car, escopo, triade, sobreposicao, alertas, arquivos, origem,
                  nome=None):
    """Resumo JSON estavel (padrao resumo_fase1 do geozonal)."""
    sobre = dict(sobreposicao)
    vizinhos_json = []
    for v in sobre.get("vizinhos", []):
        vizinhos_json.append({k: val for k, val in v.items() if k != "geometria_interseccao"})
    sobre["vizinhos"] = vizinhos_json
    return {
        "car2geom_versao": VERSAO,
        "geozonal_versao_compativel": GEOZONAL_VERSAO_COMPATIVEL,
        "situacao": "concluido",
        "codigo_car": car,
        "nome": nome,
        "municipio": escopo["municipio"],
        "municipio_ibge": escopo["ibge"],
        "uf": escopo["uf"],
        "area_total_ha": triade["area_total_ha"],
        "area_consolidada_ha": triade["area_consolidada_ha"],
        "area_util_ha": triade["area_util_ha"],
        "reserva_legal_total_ha": triade["reserva_legal_total_ha"],
        "reserva_legal_exigida_ha": triade["reserva_legal_exigida_ha"],
        "deficit_reserva_legal_ha": triade["deficit_reserva_legal_ha"],
        "app_total_ha": triade["app_total_ha"],
        "remanescente_ha": triade["remanescente_ha"],
        "perimetro_m": triade["perimetro_m"],
        "n_vertices": triade["n_vertices"],
        "n_vertices_wkt": triade["n_vertices_wkt"],
        "sobreposicao": sobre,
        "alertas": alertas,
        "arquivos": arquivos,
        "origem": origem,
    }


def montar_manifesto(car, escopo, triade, sobreposicao, alertas, arquivos,
                     origem, parametros, nome=None):
    """Manifesto com versoes, parametros, decisoes e hashes dos arquivos."""
    sobre = dict(sobreposicao)
    sobre["vizinhos"] = [
        {k: v for k, v in viz.items() if k != "geometria_interseccao"}
        for viz in sobre.get("vizinhos", [])
    ]
    registro = {
        "car2geom_versao": VERSAO,
        "geozonal_versao_compativel": GEOZONAL_VERSAO_COMPATIVEL,
        "executado_em": datetime.now().isoformat(timespec="seconds"),
        "versoes": _versoes(),
        "codigo_car": car,
        "nome": nome,
        "municipio": escopo["municipio"],
        "municipio_ibge": escopo["ibge"],
        "uf": escopo["uf"],
        "parametros_efetivos": parametros,
        "regra_sobreposicao": REGRA_SOBREPOSICAO_TEXTO,
        "decisoes_provisorias": DECISOES_PROVISORIAS,
        "origem": origem,
        "resultados": dict(triade),
        "sobreposicao": sobre,
        "alertas": alertas,
        "arquivos": arquivos,
    }
    fonte = globals().get("__file__")
    if fonte and os.path.exists(fonte):
        registro["sha256_fonte"] = _sha256_arquivo(fonte)
    return registro


def _gravar_json(caminho, dados):
    with open(caminho, "w", encoding="utf-8") as fh:
        json.dump(dados, fh, ensure_ascii=False, indent=2, default=str)
    return caminho


# --------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------
def executar(codigo, *, saida=".", nome=None, offline_tsv=None, offline_zip=None,
             tolerancia_area=TOLERANCIA_AREA, verificar_vizinhos=True,
             escrever_arquivos=True, regra_sobreposicao=None):
    """Pipeline car2geom v0.1: CAR -> geometria + triade + manifesto.

    Devolve o resumo (dict). Erros levantam ErroCar2Geom com codigo
    estavel. Sobreposicao e medida e reportada — nunca bloqueia.
    """
    if regra_sobreposicao is not None:
        LOG.warning(
            "regra_sobreposicao=%r sem efeito em v0.1: maior e soma sao "
            "medidos e reportados; sobreposicao nao trava o pipeline",
            regra_sobreposicao,
        )
    car = normalizar_car(codigo)
    escopo = verificar_escopo(car)
    pasta = os.path.join(saida, car)
    os.makedirs(pasta, exist_ok=True)
    alertas: List[Dict[str, Any]] = []
    parametros = {
        "tolerancia_area": float(tolerancia_area),
        "limiar_makevalid_rel": LIMIAR_MAKEVALID_REL,
        "expansao_vizinhanca_m": EXPANSAO_VIZINHANCA_M,
        "regra_sobreposicao": "medir e reportar (sem trava)",
        "crs_origem": EPSG_ORIGEM,
        "crs_destino": EPSG_DESTINO,
        "motor_geometria": motor_ativo(),
    }

    if offline_zip:
        temas = carregar_zip_sicar(offline_zip)
        metadados = None
        camadas: Dict[str, List[str]] = {}
        origem: Dict[str, Any] = {
            "modo": "offline_zip_sicar",
            "zip_sicar": os.path.abspath(offline_zip),
            "sha256_zip": _sha256_arquivo(offline_zip),
            "crs_destino": EPSG_DESTINO,
            "fontes_triade": {
                "A": "perimetro do ZIP de feicoes do SICAR (tema Area do Imovel)",
                "B": "tema Area Consolidada do ZIP de feicoes do SICAR",
                "C": "calculado: A - RL legal - APP, temas do ZIP do SICAR",
            },
            "observacao": "sem consulta de rede: metadados e vizinhanca nao verificados",
        }
        perimetro_reg = next((t for t in temas if t["classe"] == "perimetro"), None)
        if perimetro_reg is None:
            _falhar("SEM_GEOMETRIA", "ZIP sem tema 'Área do Imovel' (perimetro)")
        perimetro = perimetro_reg["geometria"]
        temas = [t for t in temas if t["classe"] != "perimetro"]
        info_perimetro = {"camada": "zip_sicar", "epsg_origem": perimetro.epsg}
    elif offline_tsv:
        temas = carregar_fixture_tsv(offline_tsv)
        metadados = None
        camadas: Dict[str, List[str]] = {}
        origem: Dict[str, Any] = {
            "modo": "offline",
            "fixture_tsv": os.path.abspath(offline_tsv),
            "crs_origem": EPSG_ORIGEM_GEOJSON,
            "crs_destino": EPSG_DESTINO,
            "observacao": "sem consulta de rede: metadados e vizinhanca nao verificados",
        }
        perimetro_reg = next((t for t in temas if t["classe"] == "perimetro"), None)
        if perimetro_reg is None:
            _falhar("SEM_GEOMETRIA", "fixture sem tema 'Área do Imovel' (perimetro)")
        perimetro = perimetro_reg["geometria"]
        temas = [t for t in temas if t["classe"] != "perimetro"]
        info_perimetro = {"camada": "fixture_tsv", "epsg_origem": EPSG_ORIGEM_GEOJSON}
    else:
        metadados = buscar_metadados(car)
        if metadados.get("nameCity") and escopo["municipio"].lower() not in metadados["nameCity"].lower() \
                and metadados["nameCity"].lower() not in escopo["municipio"].lower():
            alertas.append({
                "codigo": "MUNICIPIO_DIVERGENTE",
                "mensagem": "totalizador diz %s/%s e o codigo IBGE indica %s — "
                            "conferir o codigo" % (
                                metadados.get("nameCity"), metadados.get("nameState"),
                                escopo["municipio"]),
            })
        camadas = descobrir_camadas(car)
        _imprimir_descoberta()
        perimetro, info_perimetro = buscar_perimetro(car, camadas)
        temas = buscar_temas(car, camadas)
        origem = {
            "modo": "online",
            "transporte_http": _transporte_http(),
            "rota_a": {
                "url": URL_TOTALIZER.format(car=car),
                "consultado_em": metadados.get("consultado_em"),
            },
            "rota_b": {
                "url": URL_WFS,
                "camada_perimetro": info_perimetro.get("camada"),
                "propriedades_perimetro": info_perimetro.get("propriedades_resumo"),
                "descoberta_getcapabilities": _INFO_DESCOBERTA,
                "consultado_em": datetime.now().isoformat(timespec="seconds"),
            },
            "crs_origem": info_perimetro.get("epsg_origem", EPSG_ORIGEM),
            "crs_destino": EPSG_DESTINO,
            "fonte": "Consulta Publica do CAR, consulta.car.gov.br",
        }

    perimetro_v, info_valid = validar_geometria(perimetro, "perimetro")
    perimetro_31983 = perimetro_v.reprojetar(EPSG_DESTINO)
    origem["perimetro_validacao"] = info_valid

    triade, temas_medidos, alertas_triade = medir_triade(
        perimetro_31983, temas, metadados, tolerancia_area=tolerancia_area,
        area_declarada_wfs=info_perimetro.get("area_declarada_wfs_ha"),
    )
    alertas.extend(alertas_triade)

    if offline_tsv or offline_zip:
        sobreposicao = {
            "verificada": False,
            "motivo": "modo offline — sem consulta de vizinhanca",
            "regra": REGRA_SOBREPOSICAO_TEXTO,
            "total_ha": 0.0, "total_pct_A": 0.0,
            "maior_pct_A": 0.0, "soma_pct_A": 0.0,
            "n_vizinhos": 0, "vizinhos": [],
        }
    elif not verificar_vizinhos:
        sobreposicao = {
            "verificada": False,
            "motivo": "desativada pelo usuario (--sem-vizinhos)",
            "regra": REGRA_SOBREPOSICAO_TEXTO,
            "total_ha": 0.0, "total_pct_A": 0.0,
            "maior_pct_A": 0.0, "soma_pct_A": 0.0,
            "n_vizinhos": 0, "vizinhos": [],
        }
    else:
        sobreposicao = _buscar_vizinhos_medido(car, perimetro_31983, camadas)
    if not sobreposicao.get("verificada"):
        alertas.append({
            "codigo": "SOBREPOSICAO_NAO_VERIFICADA",
            "mensagem": "sobreposicao nao verificada: %s" % sobreposicao.get("motivo"),
        })
    elif sobreposicao.get("total_ha", 0.0) > 0:
        alertas.append({
            "codigo": "SOBREPOSICAO_DETECTADA",
            "n_vizinhos": sobreposicao["n_vizinhos"],
            "total_ha": sobreposicao["total_ha"],
            "total_pct_A": sobreposicao["total_pct_A"],
            "maior_pct_A": sobreposicao["maior_pct_A"],
            "soma_pct_A": sobreposicao["soma_pct_A"],
            "vizinhos": [v["codigo_car"] for v in sobreposicao["vizinhos"]],
            "mensagem": "%d vizinho(s) sobreposto(s), total %.4f ha (%.2f%% de A) — "
                        "materia de revisao do IEF/retificacao posterior; "
                        "nao trava a analise" % (
                            sobreposicao["n_vizinhos"], sobreposicao["total_ha"],
                            sobreposicao["total_pct_A"]),
        })

    # Registros de saida (geometrias em EPSG:31983).
    registros: List[Dict[str, Any]] = [{
        "tema": "Área do Imovel",
        "classe": "perimetro",
        "camada_saida": "perimetro",
        "area_ha": triade["area_total_ha"],
        "area_declarada_ha": (metadados or {}).get("haRegisteredArea"),
        "geometria": perimetro_31983,
    }]
    for t in temas_medidos:
        reg = dict(t)
        reg["camada_saida"] = _camada_saida(t)
        reg["area_ha"] = t["area_medida_ha"]
        registros.append(reg)
    for v in sobreposicao.get("vizinhos", []):
        geom_inter = v.get("geometria_interseccao")
        if geom_inter is not None:
            registros.append({
                "tema": "Sobreposição com %s" % v["codigo_car"],
                "classe": "vizinho",
                "camada_saida": "vizinhos_sobrepostos",
                "area_ha": v["area_interseccao_ha"],
                "area_declarada_ha": v.get("area_declarada_ha"),
                "geometria": geom_inter,
            })

    arquivos: Dict[str, Optional[str]] = {}
    if escrever_arquivos:
        geojson_p = os.path.join(pasta, "%s.geojson" % car)
        escrever_geojson(geojson_p, car, registros)
        arquivos["geojson"] = os.path.basename(geojson_p)
        gpkg_p = os.path.join(pasta, "%s.gpkg" % car)
        gpkg = escrever_gpkg(gpkg_p, car, registros)
        arquivos["geopackage"] = os.path.basename(gpkg_p) if gpkg else None
        zip_p = os.path.join(pasta, "%s-shapefile.zip" % car)
        shp = escrever_shapefile_zip(zip_p, car, registros)
        arquivos["shapefile_zip"] = os.path.basename(zip_p) if shp else None
        if not _OGR:
            alertas.append({
                "codigo": "GPKG_SHP_INDISPONIVEL",
                "mensagem": "GDAL indisponivel neste ambiente — GeoPackage e "
                            "shapefile nao gerados; rode no QGIS para gera-los",
            })

    resumo = montar_resumo(car, escopo, triade, sobreposicao, alertas,
                           arquivos, origem, nome=nome)
    if origem.get("fontes_triade"):
        resumo["fontes_triade"] = origem["fontes_triade"]
    if escrever_arquivos:
        resumo_p = os.path.join(pasta, "%s_resumo.json" % car)
        _gravar_json(resumo_p, resumo)
        arquivos["resumo"] = os.path.basename(resumo_p)
        resumo["arquivos"] = dict(arquivos)
        hashes = {}
        for chave, nome_arq in arquivos.items():
            if nome_arq:
                caminho_arq = os.path.join(pasta, nome_arq)
                if os.path.exists(caminho_arq):
                    hashes[nome_arq] = _sha256_arquivo(caminho_arq)
        manifesto = montar_manifesto(car, escopo, triade, sobreposicao, alertas,
                                     hashes, origem, parametros, nome=nome)
        manifesto_p = os.path.join(pasta, "%s_manifesto.json" % car)
        _gravar_json(manifesto_p, manifesto)
        arquivos["manifesto"] = os.path.basename(manifesto_p)
        resumo["arquivos"] = dict(arquivos)

    LOG.info(
        "%s: A=%.4f ha B=%s C=%s | sobreposicao total %.4f ha (%.2f%% de A) | %d alerta(s)",
        car, triade["area_total_ha"], triade["area_consolidada_ha"],
        triade["area_util_ha"], sobreposicao.get("total_ha", 0.0),
        sobreposicao.get("total_pct_A", 0.0), len(alertas),
    )
    return resumo


def _coletar_vizinhos(car, perimetro_31983, camadas):
    """Coleta geometrias vizinhas da camada de perimetro por bbox expandida."""
    minx, miny, maxx, maxy = perimetro_31983.bbox()
    exp = EXPANSAO_VIZINHANCA_M
    minx, miny, maxx, maxy = minx - exp, miny - exp, maxx + exp, maxy + exp
    try:
        canto = Geometria.de_wkt(
            "Polygon ((%f %f, %f %f, %f %f, %f %f, %f %f))" % (
                minx - 100, miny - 100, maxx + 100, miny - 100,
                maxx + 100, maxy + 100, minx - 100, maxy + 100,
                minx - 100, miny - 100,
            ),
            epsg=EPSG_DESTINO,
        ).reprojetar(EPSG_ORIGEM_GEOJSON)
        bx0, by0, bx1, by1 = canto.bbox()
    except Exception as exc:
        LOG.warning("bbox de vizinhanca nao convertida (%s)", exc)
        return []
    camadas_iri = camadas.get("perimetro", [])
    if not camadas_iri:
        return []
    # Mesmo fallback do perimetro: cada candidato e tentado por vez; um
    # nome rejeitado pelo servidor (ex.: HTTP 404) nao impede a consulta
    # de vizinhanca pelo nome nu.
    erros: List[str] = []
    for type_name in camadas_iri:
        vizinhos: List[Tuple[str, Any, Dict[str, Any]]] = []
        try:
            inicio = 0
            while True:
                dados = _wfs_getfeature(
                    type_name, bbox=(bx0, by0, bx1, by1),
                    start_index=inicio, count=MAX_FEATURES_WFS,
                )
                feicoes = dados.get("features", [])
                epsg = _epsg_resposta_geojson(dados)
                for feicao in feicoes:
                    props = feicao.get("properties") or {}
                    codigo_viz = str(props.get("cod_imovel") or "")
                    if not codigo_viz or codigo_viz.upper() == car.upper():
                        continue
                    if feicao.get("geometry") is None:
                        continue
                    try:
                        geom_viz = Geometria.de_geojson(feicao["geometry"], epsg=epsg)
                        vizinhos.append((codigo_viz, geom_viz.reprojetar(EPSG_DESTINO), props))
                    except Exception as exc:
                        LOG.warning("vizinho %s nao carregado (%s)", codigo_viz, exc)
                if len(feicoes) < MAX_FEATURES_WFS:
                    break
                inicio += MAX_FEATURES_WFS
            return vizinhos  # camada respondeu (mesmo sem vizinhos)
        except ErroCar2Geom as exc:
            erros.append("%s (%s: %s)" % (type_name, exc.codigo, exc.mensagem))
            LOG.warning("vizinhanca: camada %s falhou (%s) — tentando a proxima",
                        type_name, exc.mensagem)
            continue
    if erros:
        _falhar("WFS_INDISPONIVEL",
                "vizinhanca: todas as camadas falharam (%s)" % "; ".join(erros))
    return []


def _buscar_vizinhos_medido(car, perimetro_31983, camadas):
    """Busca vizinhos e mede a sobreposicao (nunca bloqueia)."""
    try:
        lista = _coletar_vizinhos(car, perimetro_31983, camadas)
    except ErroCar2Geom as exc:
        LOG.warning("vizinhanca nao consultada (%s: %s)", exc.codigo, exc.mensagem)
        return {
            "verificada": False,
            "motivo": "WFS de vizinhanca indisponivel (%s)" % exc.mensagem,
            "regra": REGRA_SOBREPOSICAO_TEXTO,
            "total_ha": 0.0, "total_pct_A": 0.0,
            "maior_pct_A": 0.0, "soma_pct_A": 0.0,
            "n_vizinhos": 0, "vizinhos": [],
        }
    resultado = _medir_sobreposicao(perimetro_31983, lista)
    resultado.setdefault("regra", REGRA_SOBREPOSICAO_TEXTO)
    return resultado


# --------------------------------------------------------------------------
# Autoteste (offline — sem rede, sem QGIS)
# --------------------------------------------------------------------------
def autoteste(fixture: Optional[str] = None, verbose: bool = True) -> bool:
    """Roda o contrato minimo offline e reporta por assercao.

    Nao usa rede nem QGIS: usa o motor disponivel (ogr > shapely > puro)
    e o TSV da caso de referência como fixture. No QGIS do usuario a fixture
    nao existe — o teste de fixture e PULADO la, sem reprovar.
    Deve ser executado depois de qualquer alteracao no modulo.
    """
    eventos: List[Tuple[str, str, str]] = []

    def registrar(nome: str, estado: str, detalhe: str = "") -> None:
        eventos.append((nome, estado, detalhe))
        if verbose:
            print("%-8s %-42s %s" % (estado, nome, detalhe))

    def check(nome: str, condicao: bool, detalhe: str = "") -> None:
        registrar(nome, "PASSOU" if condicao else "FALHOU", detalhe)

    def espera_erro(codigo_esperado: str, fn, *args, **kwargs) -> bool:
        try:
            fn(*args, **kwargs)
        except ErroCar2Geom as exc:
            return exc.codigo == codigo_esperado
        except Exception:
            return False
        return False

    # --- 1. normalizacao --------------------------------------------------
    check("normaliza com pontos",
          normalizar_car("mg-3159902-01234567.89ab.cdef.0123.456789abcdef")
          == "MG-3159902-0123456789ABCDEF0123456789ABCDEF", "")
    check("normaliza sem pontos",
          normalizar_car("MG-3159902-0123456789ABCDEF0123456789ABCDEF")
          == "MG-3159902-0123456789ABCDEF0123456789ABCDEF", "")
    check("formato: 31 hex rejeitado",
          espera_erro("FORMATO_INVALIDO", normalizar_car,
                      "MG-3159902-0123456789ABCDEF0123456789ABCDE"),
          "")
    check("formato: digito nao-hex rejeitado",
          espera_erro("FORMATO_INVALIDO", normalizar_car,
                      "MG-3159902-0123456789ABCDEF0123456789ABCDEG"),
          "")
    check("formato: IBGE com 6 digitos rejeitado",
          espera_erro("FORMATO_INVALIDO", normalizar_car,
                      "MG-315990-0123456789ABCDEF0123456789ABCDEF"),
          "")
    check("formato: sem hifens rejeitado",
          espera_erro("FORMATO_INVALIDO", normalizar_car,
                      "MG31599020123456789ABCDEF0123456789ABCDEF"),
          "")

    # --- 2. escopo ----------------------------------------------------------
    for ibge, municipio in sorted(MUNICIPIOS_ESCOPO.items()):
        esc = verificar_escopo("MG-%s-0123456789ABCDEF0123456789ABCDEF" % ibge)
        check("escopo: %s" % municipio, esc["municipio"] == municipio, ibge)
    check("escopo: SP fora",
          espera_erro("FORA_DO_ESCOPO", verificar_escopo,
                      "SP-3550308-0123456789ABCDEF0123456789ABCDEF"),
          "")
    check("escopo: Belo Horizonte fora",
          espera_erro("FORA_DO_ESCOPO", verificar_escopo,
                      "MG-3106200-0123456789ABCDEF0123456789ABCDEF"),
          "")

    # --- 3. DMS -------------------------------------------------------------
    check("DMS latitude S",
          abs(dms_para_decimal("20°50'17.875\"S") - (-20.8382986)) < 1e-6,
          "%.7f" % (dms_para_decimal("20°50'17.875\"S") or 0.0))
    check("DMS longitude W",
          abs(dms_para_decimal("44°51'37.933\"W") - (-44.8605370)) < 1e-6,
          "%.7f" % (dms_para_decimal("44°51'37.933\"W") or 0.0))
    check("DMS norte/leste positivos",
          (dms_para_decimal("10°30'00\"N") or 0.0) > 0
          and (dms_para_decimal("44°00'00\"E") or 0.0) > 0, "")
    check("decimal passa direto",
          dms_para_decimal(-20.8382986) == -20.8382986, "")

    # --- 4. UTM pura x pyproj (se disponivel) ------------------------------
    lon_c, lat_c = -44.860536880163444, -20.838298486570977
    e_puro, n_puro = tm_direta(lon_c, lat_c)
    if _PYPROJ:
        tr = _PyprojTransformer.from_crs("EPSG:4326", "EPSG:31983", always_xy=True)
        e_ref, n_ref = tr.transform(lon_c, lat_c)
        check("TM pura x pyproj (centroide)",
              abs(e_puro - e_ref) < 0.05 and abs(n_puro - n_ref) < 0.05,
              "dE %.3f m, dN %.3f m" % (e_puro - e_ref, n_puro - n_ref))
        for lon_b, lat_b in ((-44.8665493298462, -20.8426625841931),
                             (-44.8524355888367, -20.8345757331715)):
            eb, nb = tm_direta(lon_b, lat_b)
            eb_r, nb_r = tr.transform(lon_b, lat_b)
            check("TM pura x pyproj (canto %.4f, %.4f)" % (lon_b, lat_b),
                  abs(eb - eb_r) < 0.05 and abs(nb - nb_r) < 0.05, "")
    else:
        registrar("TM pura x pyproj", "PULADO", "pyproj ausente")
    lon_v, lat_v = tm_inversa(e_puro, n_puro)
    check("TM inversa (ida e volta)",
          abs(lon_v - lon_c) < 1e-7 and abs(lat_v - lat_c) < 1e-7,
          "dLon %.2e, dLat %.2e" % (lon_v - lon_c, lat_v - lat_c))

    # --- 5. fixture da caso de referência ----------------------------------------
    caminho_fixture = localizar_fixture(fixture)
    if caminho_fixture is None:
        registrar("fixture caso de referência", "PULADO",
                  "TSV nao encontrado (esperado no Windows do usuario)")
    else:
        temas = carregar_fixture_tsv(caminho_fixture)
        check("fixture: 15 linhas", len(temas) == 15, "%d linhas" % len(temas))
        perimetro_reg = next(t for t in temas if t["classe"] == "perimetro")
        perimetro = perimetro_reg["geometria"]
        check("fixture: perimetro valido", perimetro.valida(), "")
        check("fixture: 76 vertices (c/ fechamento)",
              perimetro.n_vertices(incluir_fechamento=True) == 76,
              "%d" % perimetro.n_vertices(incluir_fechamento=True))
        check("fixture: 75 vertices (s/ fechamento)",
              perimetro.n_vertices(incluir_fechamento=False) == 75,
              "%d" % perimetro.n_vertices(incluir_fechamento=False))
        perimetro_v, _info = validar_geometria(perimetro, "perimetro")
        perimetro_31983 = perimetro_v.reprojetar(EPSG_DESTINO)
        temas_sem_perimetro = [t for t in temas if t["classe"] != "perimetro"]
        triade, temas_medidos, alertas = medir_triade(perimetro_31983, temas_sem_perimetro)

        def perto(nome, obtido, esperado, tol=0.005):
            check(nome, obtido is not None and abs(obtido - esperado) <= tol,
                  "%.4f (esperado %.4f)" % (obtido if obtido is not None else float("nan"), esperado))

        perto("fixture: A = 57,5 ha", triade["area_total_ha"], 57.5)
        perto("fixture: B = 49,4140 ha", triade["area_consolidada_ha"], 49.4140)
        perto("fixture: C = 40,6909 ha", triade["area_util_ha"], 40.6909)
        perto("fixture: RL total = 7,5759 ha", triade["reserva_legal_total_ha"], 7.5759)
        perto("fixture: RL exigida = 11,4045 ha", triade["reserva_legal_exigida_ha"], 11.4045)
        perto("fixture: deficit RL = 3,8286 ha", triade["deficit_reserva_legal_ha"], 3.8286)
        perto("fixture: APP total = 4,9271 ha", triade["app_total_ha"], 4.9271)
        check("fixture: perimetro 4590,50 m",
              abs(triade["perimetro_m"] - 4590.50) < 1.0, "%.2f m" % triade["perimetro_m"])
        divs = [a for a in alertas if a["codigo"] == "DIVERGENCIA_AREA_TEMA"]
        check("fixture: 1 divergencia de tema", len(divs) == 1,
              "%d alerta(s)" % len(divs))
        if divs:
            check("fixture: divergencia e APP de Rios",
                  "Rios" in divs[0]["tema"] and abs(divs[0]["area_medida_ha"] - 4.4985) < 0.005
                  and abs(divs[0]["area_declarada_ha"] - 4.8585) < 0.0001,
                  "%s: %.4f vs %.4f ha" % (divs[0]["tema"], divs[0]["area_medida_ha"],
                                           divs[0]["area_declarada_ha"]))
        check("fixture: sem alerta B_AUSENTE",
              not any(a["codigo"] == "B_AUSENTE" for a in alertas), "")
        # Motor puro x motor ativo: a area do perimetro tem de fechar.
        puro = _GeomPuro.de_wkt(perimetro.wkt(), EPSG_ORIGEM_GEOJSON)
        area_pura = puro.area_m2() / 1e4
        check("motor puro: A fecha com o motor ativo",
              abs(area_pura - triade["area_total_ha"]) < 0.005,
              "puro %.4f ha" % area_pura)

        # --- 6. executar() offline completo --------------------------------
        import tempfile
        with tempfile.TemporaryDirectory(prefix="car2geom_teste_") as tmp:
            resumo = executar(
                "MG-3159902-0123456789ABCDEF0123456789ABCDEF",
                saida=tmp, offline_tsv=caminho_fixture, escrever_arquivos=True,
            )
            pasta = os.path.join(tmp, "MG-3159902-0123456789ABCDEF0123456789ABCDEF")
            check("offline: GeoJSON gerado",
                  os.path.exists(os.path.join(pasta, "MG-3159902-0123456789ABCDEF0123456789ABCDEF.geojson")),
                  "")
            check("offline: resumo gerado",
                  os.path.exists(os.path.join(pasta, "MG-3159902-0123456789ABCDEF0123456789ABCDEF_resumo.json")),
                  "")
            check("offline: manifesto gerado",
                  os.path.exists(os.path.join(pasta, "MG-3159902-0123456789ABCDEF0123456789ABCDEF_manifesto.json")),
                  "")
            check("offline: resumo traz a triade",
                  resumo["area_total_ha"] == triade["area_total_ha"]
                  and resumo["area_util_ha"] == triade["area_util_ha"], "")
            check("offline: sobreposicao nao verificada (sem rede)",
                  resumo["sobreposicao"]["verificada"] is False, "")
            check("offline: alerta SOBREPOSICAO_NAO_VERIFICADA",
                  any(a["codigo"] == "SOBREPOSICAO_NAO_VERIFICADA" for a in resumo["alertas"]), "")
            with open(os.path.join(pasta, "MG-3159902-0123456789ABCDEF0123456789ABCDEF_manifesto.json"),
                      "r", encoding="utf-8") as fh:
                manif = json.load(fh)
            check("offline: manifesto tem decisoes provisorias",
                  len(manif.get("decisoes_provisorias", [])) >= 6, "")
            check("offline: manifesto tem regra de sobreposicao",
                  "nao trava o pipeline" in manif.get("regra_sobreposicao", ""), "")

    # --- 7. sobreposicao sintetica: medir, nunca bloquear ------------------
    if motor_ativo() == "puro":
        registrar("sobreposicao sintetica", "PULADO", "motor puro sem intersecao")
    else:
        def quadrado(x0, y0, lado, epsg=EPSG_DESTINO):
            return Geometria.de_wkt(
                "Polygon ((%f %f, %f %f, %f %f, %f %f, %f %f))" % (
                    x0, y0, x0 + lado, y0, x0 + lado, y0 + lado, x0, y0 + lado, x0, y0),
                epsg=epsg,
            )

        gleba = quadrado(500000.0, 7695000.0, 100.0)  # 1 ha
        viz1 = quadrado(500080.0, 7695000.0, 100.0)   # 20% de sobreposicao
        viz2 = quadrado(500000.0, 7695085.0, 100.0)   # 15% de sobreposicao
        med = _medir_sobreposicao(gleba, [
            ("MG-3159902-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", viz1, {}),
            ("MG-3159902-BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB", viz2, {}),
        ])
        check("sobreposicao: maior = 20%",
              abs(med["maior_pct_A"] - 20.0) < 0.01, "%.2f%%" % med["maior_pct_A"])
        check("sobreposicao: soma = 35%",
              abs(med["soma_pct_A"] - 35.0) < 0.01, "%.2f%%" % med["soma_pct_A"])
        check("sobreposicao: 35% NAO bloqueia (medir e reportar)",
              med["verificada"] is True and med["n_vizinhos"] == 2
              and "BLOQUEADO" not in str(med), "")

    # --- 8. codigos de erro --------------------------------------------------
    check("erro: formato invalido",
          espera_erro("FORMATO_INVALIDO", normalizar_car, "XX"),
          "")
    check("erro: fora do escopo",
          espera_erro("FORA_DO_ESCOPO", verificar_escopo,
                      "MG-3106200-0123456789ABCDEF0123456789ABCDEF"),
          "")
    try:
        carregar_fixture_tsv("/caminho/que/nao/existe.tsv")
        check("erro: fixture ausente levanta FileNotFoundError", False, "nao levantou")
    except FileNotFoundError:
        check("erro: fixture ausente levanta FileNotFoundError", True, "")

    # --- 9. transporte HTTP: rede do QGIS (primario) x urllib (fallback) --
    # Falsos (monkeypatch) — provam a escolha do transporte sem rede real.
    # O QGIS 3.42 do usuario falhou no handshake SSL do urllib
    # (SSLV3_ALERT_HANDSHAKE_FAILURE no geoserver.car.gov.br, 06/12/2026);
    # a pilha de rede do proprio QGIS carrega o mesmo WFS como camada.
    class _FakeQUrl:
        def __init__(self, url):
            self.url = url

    class _FakeQNetworkRequest:
        HttpStatusCodeAttribute = 0

        def __init__(self, qurl):
            self.qurl = qurl
            self.cabecalhos = {}

        def setRawHeader(self, chave, valor):
            self.cabecalhos[chave] = valor

    class _FakeRespostaQGIS:
        def __init__(self, corpo=b'{"ok": true}', status=200):
            self._corpo = corpo
            self._status = status

        def content(self):
            return self._corpo

        def attribute(self, _codigo):
            return self._status

    class _FakeBlockingRequest:
        NoError = 0

        def get(self, qreq, forceRefresh=False):
            return 0

        def reply(self):
            return _FakeRespostaQGIS()

        def errorMessage(self):
            return ""

    class _FakeBlockingRequestErro(_FakeBlockingRequest):
        def get(self, qreq, forceRefresh=False):
            return 1  # != NoError

        def reply(self):
            return _FakeRespostaQGIS(b"", 0)

        def errorMessage(self):
            return "handshake falhou (fake)"

    class _FakeRespostaUrllib:
        status = 200

        def __init__(self, corpo=b'{"ok": true}'):
            self._corpo = corpo

        def read(self):
            return self._corpo

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    orig_qgis = globals().get("QgsBlockingNetworkRequest")
    orig_qurl = globals().get("QUrl")
    orig_qreq = globals().get("QNetworkRequest")
    orig_rede = _QGIS_REDE
    orig_urlopen = urllib.request.urlopen
    try:
        # (a) com qgis presente: o transporte e o da rede do QGIS e o
        # _http_get devolve o corpo do fake (so o fake o conhece).
        globals()["QgsBlockingNetworkRequest"] = _FakeBlockingRequest
        globals()["QUrl"] = _FakeQUrl
        globals()["QNetworkRequest"] = _FakeQNetworkRequest
        globals()["_QGIS_REDE"] = True
        check("transporte: QGIS escolhido com qgis presente",
              _transporte_http() == "qgis", "")
        status, corpo = _http_get("https://exemplo.test/ows?service=WFS")
        check("transporte: QGIS devolve corpo falso",
              status == 200 and corpo == b'{"ok": true}',
              "%s %r" % (status, corpo))
        # (b) erro na rede do QGIS vira WFS_INDISPONIVEL (1 tentativa).
        globals()["QgsBlockingNetworkRequest"] = _FakeBlockingRequestErro
        check("transporte: erro QGIS vira WFS_INDISPONIVEL",
              espera_erro("WFS_INDISPONIVEL", _http_get,
                          "https://exemplo.test/ows", tentativas=1), "")
        # (c) sem qgis: o transporte e o urllib (urlopen falso).
        globals()["_QGIS_REDE"] = False
        check("transporte: urllib escolhido sem qgis",
              _transporte_http() == "urllib", "")
        chamadas_urlopen = []

        def _fake_urlopen(req, timeout=None):
            chamadas_urlopen.append(req.full_url)
            return _FakeRespostaUrllib()

        urllib.request.urlopen = _fake_urlopen
        status, corpo = _http_get("https://exemplo.test/api/totalizer/XYZ")
        check("transporte: urllib devolve corpo falso",
              status == 200 and corpo == b'{"ok": true}'
              and chamadas_urlopen == ["https://exemplo.test/api/totalizer/XYZ"], "")
    finally:
        globals()["QgsBlockingNetworkRequest"] = orig_qgis
        globals()["QUrl"] = orig_qurl
        globals()["QNetworkRequest"] = orig_qreq
        globals()["_QGIS_REDE"] = orig_rede
        urllib.request.urlopen = orig_urlopen

    # --- 10. fallback de camada: 404 no 1o candidato nao aborta ---------
    # O teste ao vivo da v0.1.1 (06/12/2026, 18:15) quebrou assim: o
    # servidor respondeu HTTP 404 ao 1o candidato e buscar_perimetro
    # levantou WFS_INDISPONIVEL sem tentar o nome nu. Na v0.1.3 os
    # nomes sao os do workspace sicar (sicar:sicar_imoveis_mg /
    # sicar_imoveis_mg). _wfs_getfeature falso (monkeypatch).
    def _fake_getfeature_404_primeiro(type_name, *, cql_filter=None, bbox=None,
                                      start_index=0, count=MAX_FEATURES_WFS):
        if type_name == "sicar:sicar_imoveis_mg":
            _falhar("WFS_INDISPONIVEL",
                    "WFS sicar:sicar_imoveis_mg respondeu HTTP 404")
        quadrado = [[-44.861, -20.839], [-44.860, -20.839], [-44.860, -20.838],
                    [-44.861, -20.838], [-44.861, -20.839]]
        return {
            "type": "FeatureCollection",
            "features": [{
                "type": "Feature",
                "properties": {
                    "cod_imovel": "MG-3159902-0123456789ABCDEF0123456789ABCDEF",
                    "tema": "Área do Imovel", "area": 1.0},
                "geometry": {"type": "Polygon", "coordinates": [quadrado]},
            }],
        }

    orig_getfeature = globals()["_wfs_getfeature"]
    try:
        # (a) 1o candidato 404, 2o responde -> perimetro vem do 2o.
        globals()["_wfs_getfeature"] = _fake_getfeature_404_primeiro
        geom_fb, info_fb = buscar_perimetro(
            "MG-3159902-0123456789ABCDEF0123456789ABCDEF",
            {"perimetro": ["sicar:sicar_imoveis_mg", "sicar_imoveis_mg"]})
        check("fallback: 404 no 1o candidato, 2o responde",
              info_fb.get("camada") == "sicar_imoveis_mg" and geom_fb.valida(), "")

        # (b) todos os candidatos falham -> WFS_INDISPONIVEL.
        def _fake_getfeature_tudo_falha(type_name, **kw):
            _falhar("WFS_INDISPONIVEL", "WFS %s respondeu HTTP 404" % type_name)

        globals()["_wfs_getfeature"] = _fake_getfeature_tudo_falha
        check("fallback: todos falham -> WFS_INDISPONIVEL",
              espera_erro("WFS_INDISPONIVEL", buscar_perimetro,
                          "MG-3159902-0123456789ABCDEF0123456789ABCDEF",
                          {"perimetro": ["sicar:sicar_imoveis_mg", "sicar_imoveis_mg"]}), "")

        # (c) candidatos respondem sem feicao -> SEM_GEOMETRIA.
        def _fake_getfeature_vazio(type_name, **kw):
            return {"type": "FeatureCollection", "features": []}

        globals()["_wfs_getfeature"] = _fake_getfeature_vazio
        check("fallback: sem feicao -> SEM_GEOMETRIA",
              espera_erro("SEM_GEOMETRIA", buscar_perimetro,
                          "MG-3159902-0123456789ABCDEF0123456789ABCDEF",
                          {"perimetro": ["sicar:sicar_imoveis_mg", "sicar_imoveis_mg"]}), "")

        # (d) ordenacao: nome nu primeiro, estavel dentro de cada grupo.
        check("fallback: nome nu primeiro na ordenacao",
              _ordenar_candidatos(["sicar:sicar_imoveis_mg", "sicar_imoveis_mg",
                                   "sicar:app", "app"])
              == ["sicar_imoveis_mg", "app", "sicar:sicar_imoveis_mg", "sicar:app"], "")

        # (e) vizinhos: mesmo fallback no _coletar_vizinhos.
        def _fake_getfeature_vizinho(type_name, *, cql_filter=None, bbox=None,
                                     start_index=0, count=MAX_FEATURES_WFS):
            if type_name == "sicar:sicar_imoveis_mg":
                _falhar("WFS_INDISPONIVEL",
                        "WFS sicar:sicar_imoveis_mg respondeu HTTP 404")
            quadrado = [[-44.861, -20.839], [-44.860, -20.839], [-44.860, -20.838],
                        [-44.861, -20.838], [-44.861, -20.839]]
            return {
                "type": "FeatureCollection",
                "features": [{
                    "type": "Feature",
                    "properties": {
                        "cod_imovel": "MG-3159902-BC46B8DE309946D4A9D22F8F3AF4AAC1",
                        "area": 101.93},
                    "geometry": {"type": "Polygon", "coordinates": [quadrado]},
                }],
            }

        globals()["_wfs_getfeature"] = _fake_getfeature_vizinho
        gleba_q = Geometria.de_wkt(
            "Polygon ((500000 7695000, 500100 7695000, 500100 7695100, "
            "500000 7695100, 500000 7695000))",
            epsg=EPSG_DESTINO)
        viz = _coletar_vizinhos(
            "MG-3159902-0123456789ABCDEF0123456789ABCDEF", gleba_q,
            {"perimetro": ["sicar:sicar_imoveis_mg", "sicar_imoveis_mg"]})
        check("fallback: vizinhos tentam o 2o candidato",
              len(viz) == 1
              and viz[0][0] == "MG-3159902-BC46B8DE309946D4A9D22F8F3AF4AAC1", "")
    finally:
        globals()["_wfs_getfeature"] = orig_getfeature

    # --- 11. endpoint v0.1.3: workspace sicar, camada por estado ------
    # O endpoint antigo (consulta_publica/ows) morreu com HTTP 404 em
    # 06/12/2026; o vivo e geoserver.car.gov.br/geoserver/sicar/wfs,
    # camada sicar:sicar_imoveis_<uf>, confirmado no navegador do
    # usuario em 06/12/2026 18:35 (GetCapabilities XML WFS 2.0.0 e
    # GetFeature da caso de referência com 1 feicao). GetFeature falso
    # (monkeypatch) NO FORMATO NOVO, com as propriedades exatas da
    # resposta do navegador (geometria pequena, so para o mapeamento).
    check("endpoint v0.1.3: camada por estado MG",
          _candidatos_perimetro("MG") == ["sicar:sicar_imoveis_mg", "sicar_imoveis_mg"]
          and _candidatos_perimetro("mg") == ["sicar:sicar_imoveis_mg", "sicar_imoveis_mg"], "")
    check("endpoint v0.1.3: classifica sicar_imoveis_mg",
          _classificar_camada("sicar:sicar_imoveis_mg") == "perimetro"
          and _classificar_camada("sicar_imoveis_mg") == "perimetro"
          and _classificar_camada("sicar:app") == "app", "")

    # Descoberta: GetCapabilities falso com as camadas do workspace novo.
    _xml_caps = (
        '<wfs:WFS_Capabilities xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:ows="http://www.opengis.net/ows/1.1" version="2.0.0">'
        "<wfs:FeatureTypeList>"
        "<wfs:FeatureType><wfs:Name>sicar:sicar_imoveis_mg</wfs:Name></wfs:FeatureType>"
        "<wfs:FeatureType><wfs:Name>sicar:app</wfs:Name></wfs:FeatureType>"
        "</wfs:FeatureTypeList></wfs:WFS_Capabilities>"
    )
    _cache_antes = dict(globals()["_CACHE_CAPABILITIES"])
    _info_antes = dict(_INFO_DESCOBERTA)
    _orig_http_get = globals()["_http_get"]
    try:
        globals()["_CACHE_CAPABILITIES"] = {}
        globals()["_INFO_DESCOBERTA"] = {}

        def _fake_http_get_caps(url, **kw):
            return (200, _xml_caps.encode("utf-8"))

        globals()["_http_get"] = _fake_http_get_caps
        _camadas_desc = descobrir_camadas(
            "MG-3159902-0123456789ABCDEF0123456789ABCDEF")
        check("endpoint v0.1.3: descoberta anuncia sicar_imoveis_mg",
              "sicar:sicar_imoveis_mg" in _camadas_desc.get("perimetro", [])
              and "sicar_imoveis_mg" in _camadas_desc.get("perimetro", [])
              and "sicar:app" in _camadas_desc.get("app", [])
              and _INFO_DESCOBERTA.get("sucesso") is True, "")
    finally:
        globals()["_http_get"] = _orig_http_get
        globals()["_CACHE_CAPABILITIES"] = _cache_antes
        globals()["_INFO_DESCOBERTA"] = _info_antes

    # GetFeature falso no formato novo (propriedades exatas do navegador).
    def _fake_getfeature_novo(type_name, *, cql_filter=None, bbox=None,
                              start_index=0, count=MAX_FEATURES_WFS):
        quadrado = [[-44.861, -20.839], [-44.860, -20.839], [-44.860, -20.838],
                    [-44.861, -20.838], [-44.861, -20.839]]
        return {
            "type": "FeatureCollection",
            "features": [{
                "type": "Feature",
                "id": "sicar_imoveis_mg.<id>",
                "properties": {
                    "cod_imovel": "MG-3159902-0123456789ABCDEF0123456789ABCDEF",
                    "status_imovel": "AT",
                    "dat_criacao": "2026-01-19T22:59:02.944Z",
                    "data_atualizacao": "2026-01-19T23:39:29.995Z",
                    "area": 57.5,
                    "condicao": "Aguardando análise",
                    "uf": "MG",
                    "municipio": "Santo Antônio do Amparo",
                    "cod_municipio_ibge": 3159902,
                    "m_fiscal": 1.9007,
                    "tipo_imovel": "IRU"},
                "geometry": {"type": "Polygon", "coordinates": [quadrado]},
            }],
            "crs": {"type": "name",
                    "properties": {"name": "urn:ogc:def:crs:EPSG::4674"}},
        }

    _orig_getfeature2 = globals()["_wfs_getfeature"]
    try:
        globals()["_wfs_getfeature"] = _fake_getfeature_novo
        geom_novo, info_novo = buscar_perimetro(
            "MG-3159902-0123456789ABCDEF0123456789ABCDEF",
            {"perimetro": ["sicar:sicar_imoveis_mg", "sicar_imoveis_mg"]})
        check("endpoint v0.1.3: perimetro le campos novos",
              info_novo.get("camada") == "sicar:sicar_imoveis_mg"
              and info_novo.get("area_declarada_wfs_ha") == 57.5
              and info_novo.get("epsg_origem") == 4674
              and geom_novo.valida(), "")
        _resumo_novo = info_novo.get("propriedades_resumo", {})
        check("endpoint v0.1.3: resumo traz status/condicao/m_fiscal",
              _resumo_novo.get("status_imovel") == "AT"
              and _resumo_novo.get("condicao") == "Aguardando análise"
              and _resumo_novo.get("m_fiscal") == 1.9007
              and _resumo_novo.get("tipo_imovel") == "IRU"
              and _resumo_novo.get("cod_municipio_ibge") == 3159902, "")

        # Vizinho no formato novo (BC46, 101,93 ha).
        def _fake_getfeature_vizinho_novo(type_name, *, cql_filter=None,
                                          bbox=None, start_index=0,
                                          count=MAX_FEATURES_WFS):
            quadrado = [[-44.861, -20.839], [-44.860, -20.839], [-44.860, -20.838],
                        [-44.861, -20.838], [-44.861, -20.839]]
            return {
                "type": "FeatureCollection",
                "features": [{
                    "type": "Feature",
                    "properties": {
                        "cod_imovel": "MG-3159902-BC46B8DE309946D4A9D22F8F3AF4AAC1",
                        "status_imovel": "AT",
                        "area": 101.93,
                        "m_fiscal": 3.40,
                        "tipo_imovel": "IRU"},
                    "geometry": {"type": "Polygon", "coordinates": [quadrado]},
                }],
            }

        globals()["_wfs_getfeature"] = _fake_getfeature_vizinho_novo
        _gleba_nova = Geometria.de_wkt(
            "Polygon ((500000 7695000, 500100 7695000, 500100 7695100, "
            "500000 7695100, 500000 7695000))",
            epsg=EPSG_DESTINO)
        _viz_novo = _coletar_vizinhos(
            "MG-3159902-0123456789ABCDEF0123456789ABCDEF", _gleba_nova,
            {"perimetro": ["sicar:sicar_imoveis_mg"]})
        check("endpoint v0.1.3: vizinho le cod_imovel/area",
              len(_viz_novo) == 1
              and _viz_novo[0][0] == "MG-3159902-BC46B8DE309946D4A9D22F8F3AF4AAC1"
              and _viz_novo[0][2].get("area") == 101.93, "")
    finally:
        globals()["_wfs_getfeature"] = _orig_getfeature2

    # A x area declarada do WFS (medir_triade, quadrado 100x100 m = 1,0 ha).
    _quadra_1ha = Geometria.de_wkt(
        "Polygon ((500000 7695000, 500100 7695000, 500100 7695100, "
        "500000 7695100, 500000 7695000))",
        epsg=EPSG_DESTINO)
    _tri_igual, _, _al_igual = medir_triade(
        _quadra_1ha, [], metadados=None, area_declarada_wfs=1.0)
    check("endpoint v0.1.3: A x area WFS sem divergencia",
          _tri_igual.get("area_total_ha") == 1.0
          and _tri_igual.get("area_declarada_wfs_ha") == 1.0
          and not any(a.get("codigo") == "DIVERGENCIA_AREA_WFS" for a in _al_igual), "")
    _, _, _al_div = medir_triade(
        _quadra_1ha, [], metadados=None, area_declarada_wfs=1.5)
    _divs_wfs = [a for a in _al_div if a.get("codigo") == "DIVERGENCIA_AREA_WFS"]
    check("endpoint v0.1.3: A x area WFS divergente alerta",
          len(_divs_wfs) == 1
          and abs(_divs_wfs[0].get("divergencia_pct", 0.0) - (-33.33)) < 0.01, "")

    # --- 12. bbox de vizinhanca em lat,lon (v0.1.4) ----------------------
    # Regressao do diagnostico 2026-12-07: a v0.1.3 enviava a bbox em
    # lon,lat com o URN estrito EPSG::4326 (ordem lat,lon) e o
    # GeoServer devolvia 0 feicoes — "0 vizinhos" em todos os CARs.
    # Captura a URL que _wfs_getfeature montaria (sem rede) e confere
    # a ordem dos eixos no parametro bbox. Bbox da 87 (Bugius).
    _urls_wfs = []

    def _fake_http_get_cap(url, **kw):
        _urls_wfs.append(url)
        return 200, b'{"type": "FeatureCollection", "features": []}'

    _orig_http_get = globals()["_http_get"]
    try:
        globals()["_http_get"] = _fake_http_get_cap
        _wfs_getfeature("sicar_imoveis_mg",
                        bbox=(-45.3957, -20.7060, -45.3819, -20.6883))
    finally:
        globals()["_http_get"] = _orig_http_get
    _qs = urllib.parse.parse_qs(urllib.parse.urlparse(_urls_wfs[-1]).query)
    _bbox_txt = (_qs.get("bbox") or [""])[0]
    _bbox_vals = [float(v) for v in _bbox_txt.split(",")[:4]]
    check("bbox v0.1.4: ordem lat,lon com URN estrito EPSG::4326",
          len(_bbox_vals) == 4
          and abs(_bbox_vals[0] - (-20.7060)) < 1e-9
          and abs(_bbox_vals[1] - (-45.3957)) < 1e-9
          and abs(_bbox_vals[2] - (-20.6883)) < 1e-9
          and abs(_bbox_vals[3] - (-45.3819)) < 1e-9
          and _bbox_txt.endswith("urn:ogc:def:crs:EPSG::4326"), _bbox_txt)

    falhas = [e for e in eventos if e[1] == "FALHOU"]
    pulados = [e for e in eventos if e[1] == "PULADO"]
    print("")
    print("AUTOTESTE CAR2GEOM: %d assercoes | %d falhas | %d puladas"
          % (len(eventos), len(falhas), len(pulados)))
    print("Motor de geometria: %s" % motor_ativo())
    if falhas:
        print("RESULTADO: REPROVADO. Nao usar o modulo ate corrigir.")
        return False
    print("RESULTADO: APROVADO.")
    return True


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv=None):
    """CLI: python car2geom.py <CAR> [--saida DIR] [--offline TSV]."""
    parser = argparse.ArgumentParser(
        prog="car2geom",
        description="CAR -> geometria + triade A/B/C + manifesto (Fase 0 do PAASD 4.0).",
    )
    parser.add_argument("car", nargs="?", help="codigo CAR (ex.: MG-3159902-0123456789ABCDEF0123456789ABCDEF)")
    parser.add_argument("--saida", default=".", help="pasta de saida (padrao: atual)")
    parser.add_argument("--nome", default=None, help="rotulo opcional do imovel/cliente")
    parser.add_argument("--offline", default=None, metavar="TSV",
                        help="modo offline: TSV (tema, area_ha, wkt) no lugar do WFS")
    parser.add_argument("--sem-vizinhos", action="store_true",
                        help="pula a checagem de vizinhanca (sobreposicao)")
    parser.add_argument("--tolerancia-area", type=float, default=TOLERANCIA_AREA,
                        help="alerta A medido x declarado acima desta fracao (padrao 0.01)")
    parser.add_argument("--autoteste", action="store_true", help="roda o autoteste offline")
    parser.add_argument("--fixture", default=None, help="TSV da fixture para o autoteste")
    args = parser.parse_args(argv)

    if args.autoteste:
        ok = autoteste(fixture=args.fixture)
        return 0 if ok else 1
    if not args.car:
        parser.error("informe o codigo CAR (ou --autoteste)")
    try:
        resumo = executar(
            args.car,
            saida=args.saida,
            nome=args.nome,
            offline_tsv=args.offline,
            tolerancia_area=args.tolerancia_area,
            verificar_vizinhos=not args.sem_vizinhos,
        )
    except ErroCar2Geom as exc:
        print("ERRO [%s]: %s" % (exc.codigo, exc.mensagem), file=sys.stderr)
        return 1
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())


# --------------------------------------------------------------------------
# CHANGELOG — v0.1.0 (2026-12-06)
# --------------------------------------------------------------------------
# * Primeira implementacao, conforme car2geom_design.md: normalizacao e
#   escopo (MG + 8 municipios), Rota A (totalizador, sem login), Rota B
#   (WFS iru + temas, com descoberta de camadas via GetCapabilities),
#   validacao de geometria (criterio makeValid do geozonal, 0,5%),
#   reprojecao EPSG:31983, triade A/B/C, saidas (GeoJSON sempre; GPKG +
#   SHP zip com ogr), manifesto + resumo JSON.
# * Motores de geometria: ogr (QGIS) > shapely+pyproj > puro (stdlib:
#   parser WKT + UTM 23S implementados aqui). O motor puro mede area,
#   perimetro e contencao; uniao/intersecao exigem ogr ou shapely.
# * Sobreposicao (correcao do usuario, 2026-12-06): MEDIDA e REPORTADA,
#   nunca bloqueio. O codigo BLOQUEADO_SOBREPOSICAO fica no catalogo
#   como legado e nunca e levantado. Maior e soma sao registrados.
# * Decisoes provisorias registradas no manifesto: tolerancia de 1% para
#   A x haRegisteredArea; B ausente = null com C calculado; typeNames
#   descobertos em runtime; divergencia por tema usa a area medida
#   (caso conhecido: APP de Rios da caso de referência, 4,8585 vs 4,4985 ha).
# * Autoteste offline: normalizacao/escopo/erros, DMS, UTM pura x
#   pyproj, fixture da caso de referência (A 57,5 / B 49,4140 / C 40,6909 ha;
#   RL 7,5759, deficit 3,8286 ha; APP 4,9271 ha; divergencia de APP de
#   Rios sinalizada) e sobreposicao sintetica (20% + 15% = 35% sem
#   bloqueio). Teste ao vivo (rotas A+B) cabe ao usuario no Windows —
#   *.car.gov.br e inalcançavel desta VM.
# * Raio-X: o car2geom e o modulo de entrada RURAL do Raio-X; o Raio-X e
#   um so, com duas entradas — rural (CAR, car2geom) e urbana (gleba,
#   DWG/memorial medida pelo geozonal). A entrada urbana NAO esta no v0.1.


# --------------------------------------------------------------------------
# CHANGELOG — v0.1.1 (2026-12-06)
# --------------------------------------------------------------------------
# * Transporte HTTP: QgsBlockingNetworkRequest (rede do proprio QGIS) como
#   PRIMARIO dentro do QGIS; urllib continua como fallback fora dele
#   (CLI). Motivo: o teste ao vivo no QGIS 3.42 do usuario falhou no
#   handshake SSL do urllib com o GeoServer do SICAR
#   (SSLV3_ALERT_HANDSHAKE_FAILURE, 06/12/2026), enquanto o proprio QGIS
#   ja carregava o mesmo WFS como camada. Mesmos retry (3x), backoff,
#   pausa de 0,5 s e mapeamento de erro (WFS_INDISPONIVEL apos 3
#   tentativas); 4xx continuam voltando como (status, corpo). Dentro do
#   QGIS o timeout efetivo e o de Opcoes > Rede do QGIS (padrao 60 s) —
#   QgsBlockingNetworkRequest nao tem setTimeout (confirmado na fonte da
#   API do QGIS). O manifesto registra o transporte usado
#   (origem.transporte_http).
# * Autoteste ganhou a secao 9 (transporte): QgsBlockingNetworkRequest
#   falso (monkeypatch) prova a escolha do transporte QGIS e o fallback
#   urllib, e o erro QGIS virando WFS_INDISPONIVEL. Sem rede real.
#   O caminho offline com fixture (TSV da caso de referência) nao mudou.


# --------------------------------------------------------------------------
# CHANGELOG — v0.1.2 (2026-12-06)
# --------------------------------------------------------------------------
# * Fallback de camada WFS: o teste ao vivo da v0.1.1 (QGIS 3.42 do
#   usuario, 06/12/2026 18:15) avancou — o SSL estava resolvido e o
#   servidor respondeu — mas quebrou no nome da camada:
#   consulta_publica:iru devolve HTTP 404 no GetFeature, e
#   buscar_perimetro levantava WFS_INDISPONIVEL no PRIMEIRO candidato
#   sem tentar o proximo. Causa confirmada no codigo: _wfs_getfeature
#   levanta ErroCar2Geom em qualquer HTTP != 200 e buscar_perimetro nao
#   capturava por candidato (buscar_temas ja capturava).
# * buscar_perimetro captura ErroCar2Geom por candidato (log + print,
#   tenta o proximo); so levanta erro depois de esgotar todos:
#   WFS_INDISPONIVEL se todos falharam, SEM_GEOMETRIA se todos
#   responderam sem feicao. AMBIGUO continua fatal. A camada que
#   funcionou fica em info["camada"]. _coletar_vizinhos ganhou o mesmo
#   fallback (antes usava so camadas_iri[0]).
# * Ordem dos candidatos: nome nu (local, sem workspace) PRIMEIRO em
#   cada grupo — e o comprovado em campo (o link do teste de campo usava
#   typeName=iru e os dados voltaram). Aplica-se aos literais de
#   CANDIDATOS_CAMADAS e a fusao da descoberta (_ordenar_candidatos,
#   estavel; descobertos antes dos documentados).
# * Descoberta visivel: executar() imprime o resultado do
#   GetCapabilities (sucesso e nomes descobertos, ou a falha) e a ordem
#   de tentativa por grupo; o manifesto registra tudo em
#   origem.rota_b.descoberta_getcapabilities. buscar_perimetro imprime
#   a camada que respondeu e as que falharam.
# * Autoteste ganhou a secao 10 (fallback): _wfs_getfeature falso
#   (monkeypatch) falha no 1o candidato e responde no 2o (perimetro e
#   vizinhos), todos falham -> WFS_INDISPONIVEL, sem feicao ->
#   SEM_GEOMETRIA, e a ordenacao nu-primeiro. Sem rede real. O caminho
#   offline com fixture (TSV da caso de referência) nao mudou.


# --------------------------------------------------------------------------
# CHANGELOG — v0.1.3 (2026-12-06)
# --------------------------------------------------------------------------
# * Troca de endpoint WFS: o caminho antigo
#   geoserver.car.gov.br/geoserver/consulta_publica/ows (skill
#   consulta-car, 17/11/2026) devolve HTTP 404 no navegador E no QGIS
#   desde 06/12/2026 (dispatcher Jetty: "Not Found", url
#   /geoserver/consulta_publica/ows) — endpoint MORTO, removido dos
#   candidatos e registrado como morto no desenho. O caminho vivo,
#   confirmado no navegador do usuario em 06/12/2026 18:35, e
#   geoserver.car.gov.br/geoserver/sicar/wfs (workspace `sicar`):
#   GetCapabilities responde XML WFS 2.0.0 e o GetFeature
#   typeName=sicar:sicar_imoveis_mg com
#   cql_filter=cod_imovel='MG-3159902-0123456789ABCDEF0123456789ABCDEF'
#   devolveu 1 feicao da caso de referência (id sicar_imoveis_mg.<id>
#   = idOrigin do totalizador, area do caso de referencia, CRS
#   EPSG:4674). CORRECAO DE REGISTRO: as 15 linhas TSV da caso de referência
#   vieram provavelmente do ZIP de feicoes baixado, NAO do WFS antigo
#   — os DADOS continuam verificados; o endpoint antigo nunca foi.
# * Camada de perimetro por estado: sicar:sicar_imoveis_<uf>, gerada
#   por _candidatos_perimetro() a partir da UF do CAR (v0.1: so MG),
#   com o nome nu sicar_imoveis_mg como alternativo; descobrir_camadas()
#   passa a receber o CAR (cache por UF) e _classificar_camada()
#   reconhece sicar_imoveis_* como perimetro (o `iru` antigo fica como
#   legado no classificador).
# * Mapeamento de campos (v0.1.3): a camada nova NAO tem `tema`,
#   `recibo`, `modfiscais`, `tipo` nem `status` — os campos sao
#   cod_imovel, status_imovel, area, m_fiscal, tipo_imovel,
#   cod_municipio_ibge, condicao, dat_criacao, data_atualizacao.
#   buscar_perimetro e _coletar_vizinhos leem cod_imovel; a `area`
#   declarada da feicao alimenta a comparacao A x declarado em
#   medir_triade (alerta DIVERGENCIA_AREA_WFS acima de 1%, alem do
#   DIVERGENCIA_AREA_A do totalizador) e fica em
#   triade.area_declarada_wfs_ha; status/condicao/m_fiscal/tipo/
#   cod_municipio_ibge vao para origem.rota_b.propriedades_perimetro
#   no manifesto. _feicao_para_tema aceita `area_ha` como fallback
#   da coluna `area`.
# * Temas: nenhuma camada de tema confirmada no workspace sicar —
#   a descoberta via GetCapabilities continua rodando e classifica por
#   padrao de nome; se nenhuma camada de tema for anunciada, APP/RL/
#   consolidada ficam ausentes com os alertas ja existentes
#   (APP_AUSENTE / B_AUSENTE, C=null se APP ausente) e seguem vindo
#   do ZIP de feicoes (modo offline com TSV). O teste ao vivo vai
#   imprimir as camadas descobertas no console.
# * Autoteste ganhou a secao 11 (endpoint v0.1.3): camada por estado,
#   classificacao, descoberta com GetCapabilities falso, GetFeature
#   falso NO FORMATO NOVO (propriedades exatas do navegador,
#   geometria pequena), vizinho no formato novo e A x area WFS
#   (sem divergencia e divergente). Sem rede real. O caminho offline
#   com fixture (TSV da caso de referência) nao mudou.
#
# CHANGELOG — v0.1.4 (2026-12-07)
# * Correcao da bbox de vizinhanca (_wfs_getfeature): a forma estrita
#   urn:ogc:def:crs:EPSG::4326 usa a ordem de eixos do EPSG (lat,lon);
#   a v0.1.3 enviava lon,lat e o GeoServer lia uma caixa no Atlantico
#   Sul, devolvendo 0 feicoes — por isso "sobreposicao 0 ha,
#   0 vizinhos" em todos os CARs (caso de referência e os 6 de Candeias),
#   embora o teste poligono x poligono meça 77C1 x 87 = 0,188 ha.
#   A correcao inverte a bbox para lat,lon mantendo o URN estrito
#   (Opcao A do diagnostico; Opcao B, trocar o URN por CRS84, fica
#   como fallback se o teste ao vivo continuar devolvendo 0).
# * Autoteste ganhou a secao 12 (regressao): captura a URL montada
#   por _wfs_getfeature (transporte falso, sem rede) e confere que o
#   parametro bbox sai em lat,lon com o URN estrito. O autoteste da
#   v0.1.3 nao pegava o bug porque os fakes ignoravam a bbox.
# * Nada mais muda: perimetro, triade A/B/C, temas e manifesto sao
#   os mesmos da v0.1.3. Teste ao vivo no QGIS (2 min, CAR 87):
#   esperado n_vizinhos = 1 — 77C1, 0,188 ha, 2,45% de A.
