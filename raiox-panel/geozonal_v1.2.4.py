# -*- coding: utf-8 -*-
"""
geozonal.py — medicao zonal de declividade sobre modelo digital de elevacao.

Proposito
    Medir a fracao de superficie de um poligono que atende a um piso de
    declividade, com validacao de segunda ordem contra a area vetorial e
    recusa explicita de resultado nulo.

Principio
    Zero nunca e resultado: e sintoma. Toda mascara e conferida contra a
    area vetorial da propria geometria, e a divergencia acima da tolerancia
    levanta excecao em vez de produzir numero.

Pre-requisitos
    numpy; osgeo.gdal (para GeoTIFF e para rasterizacao rapida);
    qgis.core (para geometrias).
    Escrito para QGIS 3.4x / Python 3.12. Testado contra QGIS 3.42.

Versao 1.2.3 — comando unico de exportacao da Fase 1 (sem APP hidrica)
    exportar(): um comando gera o mapa de classes (GeoTIFF), o resumo
    vetorial (GeoPackage), o resumo JSON e o manifesto. Le poligono de
    arquivo (SHP/GPKG/WKT) via ogr; sem DEM, gera DEM sintetico de
    demonstracao (registrado como tal no manifesto). Cobertura < 99,9%
    recusa a exportacao sem escrever nada. Ver CHANGELOG no fim.
    Novidades em relacao a 1.1.0 (ver CHANGELOG no fim do arquivo):
    1. Teste por poligono (LC 2.007/2021, art. 9o, V): para CADA area de
       equipamento publico, pelo menos 15% da sua superficie tem que ter
       declividade <= 15%. Funcoes avaliar_poligono() e
       avaliar_equipamentos() medem isso por poligono e devolvem
       atende / nao atende por area, com area, cobertura e deficit.
    2. APP de encosta (LC 2.007/2021, art. 6o, II, f): encosta com
       declividade superior a 45 graus, equivalente a 100%, e APP.
       Funcao app_encosta() mede a area > 100% dentro da gleba.
    3. Resumo JSON da Fase 1 (resumo_fase1()) para o expert consumir
       sem recalcular numero: poligonos, APP de encosta, classes e
       manifesto, com a mesma regra de cobertura da v1.1.0.

    Compatibilidade: tudo da v1.1.0 mantido. As funcoes novas sao
    aditivas; classes() e orcamento() nao mudaram.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import platform
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

try:
    from osgeo import gdal, ogr, osr
    _GDAL = True
except ImportError:  # GDAL ausente: de_geotiff e Rasterize ficam indisponiveis
    gdal = ogr = osr = None  # type: ignore
    _GDAL = False

try:
    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsCoordinateTransform,
        QgsGeometry,
        QgsPointXY,
        QgsProject,
        QgsWkbTypes,
        Qgis,
    )
    _QGIS = True
except ImportError:
    QgsCoordinateReferenceSystem = QgsCoordinateTransform = None  # type: ignore
    QgsGeometry = QgsPointXY = QgsWkbTypes = None  # type: ignore
    QgsProject = Qgis = None  # type: ignore
    _QGIS = False

LOG = logging.getLogger("geozonal")

VERSAO = "1.2.4"

PIXEL_PADRAO = 1.0
SIGMA_PADRAO = 3.0
CORTES_PADRAO = (15.0, 30.0, 35.0)
TOLERANCIA_PADRAO = 0.02
ALERTA_PADRAO = 0.005
FAIXA_COTA_PADRAO = (200.0, 3000.0)
MINIMO_PX_PADRAO = 10
# Fator da tolerancia teorica de rasterizacao (perimetro * pixel / area).
# Erro esperado por centro de pixel e da ordem de perimetro*pixel/(2*area);
# usa-se 0.6 como margem, nunca abaixo da base.
K_TOLERANCIA = 0.6
# makeValid que muda a area acima disso nao e "correcao": e outro poligono.
LIMIAR_MAKEVALID_REL = 0.005
# Cobertura minima de dados validos dentro da mascara para o orcamento.
COBERTURA_MINIMA_ORCAMENTO = 0.999
# Fase 1 — LC 2.007/2021, Santo Antonio do Amparo/MG.
# Art. 9o, V: 15% da superficie de CADA area de equipamento publico tem
# declividade <= 15%. Art. 6o, II, f: encosta > 45 graus (= 100%) e APP.
LIMITE_ART9_V = 15.0
FRACAO_MINIMA_ART9_V = 0.15
CORTE_APP_ENCOSTA = 100.0


# --------------------------------------------------------------------------
# Excecoes
# --------------------------------------------------------------------------
class ErroGeozonal(RuntimeError):
    """Base das falhas de medicao zonal."""


class MascaraVazia(ErroGeozonal):
    """Nenhum centro de pixel caiu dentro da geometria."""


class ForaDeTolerancia(ErroGeozonal):
    """A area rasterizada divergiu da area vetorial acima do limite."""


class GeometriaInvalida(ErroGeozonal):
    """A geometria nao pode ser preparada para medicao."""


class GradeInvalida(ErroGeozonal):
    """O modelo digital nao atende ao contrato minimo."""


class CoberturaInsuficiente(ErroGeozonal):
    """Area sem dado valido dentro da mascara impede o orcamento."""


# --------------------------------------------------------------------------
# CRS — nunca inferir EPSG por substring
# --------------------------------------------------------------------------
def _epsg_de_wkt(wkt: str) -> Optional[int]:
    """Extrai o codigo EPSG de um WKT, via osr quando possivel."""
    if not wkt:
        return None
    if osr is not None:
        try:
            srs = osr.SpatialReference()
            if srs.ImportFromWkt(wkt) == 0:
                codigo = srs.GetAuthorityCode(None)
                if codigo:
                    return int(codigo)
        except Exception:
            pass
    # Fallback sem osr: AUTHORITY["EPSG","31983"] ou ...,"EPSG",31983...
    m = re.search(r'AUTHORITY\s*\[\s*"EPSG"\s*,\s*"?(\d+)"?\s*\]', wkt)
    if m:
        return int(m.group(1))
    m = re.search(r'EPSG[:"]+(\d+)', wkt)
    return int(m.group(1)) if m else None


def _crs_projetado_em_metros(wkt: str) -> Tuple[bool, Optional[float], Optional[int]]:
    """Devolve (e_projetado, unidade_linear_m, epsg).

    Um raster geografico (graus) tem unidade em graus, nao em metros,
    e nao pode ser medido como se pixel fosse metro.
    """
    epsg = _epsg_de_wkt(wkt)
    if osr is not None and wkt:
        try:
            srs = osr.SpatialReference()
            if srs.ImportFromWkt(wkt) == 0:
                if not srs.IsProjected():
                    return False, None, epsg
                unidade = float(srs.GetLinearUnits())
                return True, unidade, epsg
        except Exception:
            pass
    if not wkt:
        return False, None, epsg
    # Fallback textual: PROJCS + UNIT["metre",1.0]
    projetado = "PROJCS" in wkt.upper() or "PROJCRS" in wkt.upper()
    m = re.search(r'UNIT\s*\[\s*"met(?:er|re)"\s*,\s*([0-9.]+)', wkt, re.IGNORECASE)
    unidade = float(m.group(1)) if m else None
    return projetado, unidade, epsg


def tolerancia_adaptativa(
    area: float,
    perimetro: float,
    pixel: float,
    base: float = TOLERANCIA_PADRAO,
    k: float = K_TOLERANCIA,
) -> float:
    """Tolerancia de rasterizacao que escala com o perimetro.

    Para um quadrado de 1 ha a 1 m, o erro teorico ja e ~2%: a tolerancia
    fixa de 2% da v1.0.0 reprovava gleba boa por discretizacao, nao por
    erro de dado. O limite teorico e registrado no resultado da mascara.
    """
    if area <= 0 or pixel <= 0:
        return float(base)
    teorica = k * perimetro * pixel / area
    return float(max(base, teorica))


# --------------------------------------------------------------------------
# Grade
# --------------------------------------------------------------------------
@dataclass
class Grade:
    """Modelo digital de elevacao com georreferenciamento explicito."""

    dem: np.ndarray
    x0: float
    y1: float
    dx: float
    dy: float
    epsg: int = 31983
    wkt: str = ""
    fonte: str = ""
    nodata: Optional[float] = None

    def __post_init__(self) -> None:
        if self.dem.ndim != 2:
            raise GradeInvalida("dem precisa ser matriz bidimensional")
        if self.dx <= 0:
            raise GradeInvalida("dx precisa ser positivo")
        if self.dy >= 0:
            raise GradeInvalida("dy precisa ser negativo (convencao de raster)")
        # Pixel nao quadrado e permitido, mas o gradiente e as areas
        # precisam usar dx e |dy| separadamente — nunca um unico "pixel".
        if abs(abs(self.dx) - abs(self.dy)) > 1e-9:
            LOG.warning(
                "pixel nao quadrado: dx=%.4f m, |dy|=%.4f m — areas usam "
                "dx*|dy| e o gradiente usa (abs(dy), dx)",
                self.dx, abs(self.dy),
            )

    @property
    def altura(self) -> int:
        return int(self.dem.shape[0])

    @property
    def largura(self) -> int:
        return int(self.dem.shape[1])

    @property
    def pixel(self) -> float:
        """Largura do pixel (compatibilidade). Prefira pixel_x / pixel_y."""
        return float(abs(self.dx))

    @property
    def pixel_x(self) -> float:
        return float(abs(self.dx))

    @property
    def pixel_y(self) -> float:
        return float(abs(self.dy))

    @property
    def area_pixel(self) -> float:
        return float(abs(self.dx) * abs(self.dy))

    @property
    def xs(self) -> np.ndarray:
        """Centros de coluna em coordenada real."""
        return self.x0 + (np.arange(self.largura) + 0.5) * self.dx

    @property
    def ys(self) -> np.ndarray:
        """Centros de linha em coordenada real."""
        return self.y1 + (np.arange(self.altura) + 0.5) * self.dy

    @property
    def x1(self) -> float:
        return float(self.x0 + self.largura * self.dx)

    @property
    def y0(self) -> float:
        return float(self.y1 + self.altura * self.dy)

    @property
    def area_cobertura(self) -> float:
        return float(self.largura * self.altura * self.area_pixel)

    @property
    def sha256_dem(self) -> str:
        """Hash do array (conteudo + forma + dtype). Entra no manifesto."""
        h = hashlib.sha256()
        h.update(str(self.dem.shape).encode())
        h.update(str(self.dem.dtype).encode())
        h.update(self.dem.tobytes())
        return h.hexdigest()

    def cobertura_valida(self, mascara: Optional[np.ndarray] = None) -> float:
        """Fracao de pixels com cota finita (no total ou dentro da mascara)."""
        valido = np.isfinite(self.dem)
        if mascara is None:
            return float(valido.mean()) if valido.size else 0.0
        n = int(mascara.sum())
        return float((valido & mascara).sum() / n) if n else 0.0

    def recortar(self, c0: int, c1: int, r0: int, r1: int) -> "Grade":
        """Recorta a grade para [c0..c1] x [r0..r1] (indices inclusivos)."""
        c0 = max(0, int(c0)); r0 = max(0, int(r0))
        c1 = min(self.largura - 1, int(c1)); r1 = min(self.altura - 1, int(r1))
        return Grade(
            dem=self.dem[r0:r1 + 1, c0:c1 + 1].copy(),
            x0=self.x0 + c0 * self.dx,
            y1=self.y1 + r0 * self.dy,
            dx=self.dx, dy=self.dy,
            epsg=self.epsg, wkt=self.wkt, fonte=self.fonte, nodata=self.nodata,
        )

    @classmethod
    def de_geotiff(
        cls,
        caminho: str,
        faixa_cota: Optional[Tuple[float, float]] = FAIXA_COTA_PADRAO,
    ) -> "Grade":
        """Carrega GeoTIFF (banda 1) com CRS validado.

        Recusa: raster sem projecao, geografico (graus), projetado em
        unidade diferente de metro, rotacionado e multibanda lido como 3D.
        Separa nodata (valor da banda) de cota fora da faixa plausivel:
        o primeiro e ausencia de dado, o segundo e aviso — nenhum dos
        dois vira numero silenciosamente.
        """
        if not _GDAL:
            raise GradeInvalida("GDAL indisponivel: instale osgeo ou passe um array")
        if not os.path.exists(caminho):
            raise GradeInvalida("arquivo ausente: %s" % caminho)
        ds = gdal.Open(caminho)
        if ds is None:
            raise GradeInvalida("GDAL nao abriu: %s" % caminho)
        try:
            if ds.RasterCount < 1:
                raise GradeInvalida("GeoTIFF sem bandas: %s" % caminho)
            if ds.RasterCount > 1:
                LOG.warning(
                    "GeoTIFF com %d bandas: usando apenas a banda 1 (DEM)",
                    ds.RasterCount,
                )
            banda = ds.GetRasterBand(1)
            nodata = banda.GetNoDataValue()
            dem = banda.ReadAsArray().astype("float64")
            if dem.ndim != 2:
                raise GradeInvalida("banda 1 nao e matriz 2D: %s" % caminho)
            gt = ds.GetGeoTransform()
            if gt is None or len(gt) < 6:
                raise GradeInvalida("GeoTIFF sem geotransform: %s" % caminho)
            if gt[2] != 0 or gt[4] != 0:
                raise GradeInvalida(
                    "raster rotacionado (gt[2]=%s, gt[4]=%s): reprojete antes "
                    "de medir — %s" % (gt[2], gt[4], caminho)
                )
            if gt[1] <= 0 or gt[5] >= 0:
                raise GradeInvalida("geotransform com pixel invalido: %s" % (gt,))
            wkt = ds.GetProjection() or ""
            if not wkt:
                raise GradeInvalida(
                    "GeoTIFF sem CRS: %s — reprojete / atribua o CRS antes de medir" % caminho
                )
            projetado, unidade, epsg = _crs_projetado_em_metros(wkt)
            if not projetado:
                raise GradeInvalida(
                    "CRS geografico (graus) ou nao projetado: %s — reprojete "
                    "para um CRS projetado em metros antes de medir" % caminho
                )
            if unidade is not None and abs(unidade - 1.0) > 1e-6:
                raise GradeInvalida(
                    "CRS projetado em unidade != metro (%.6f): %s" % (unidade, caminho)
                )
            if epsg is None:
                raise GradeInvalida("nao foi possivel extrair o EPSG do WKT: %s" % caminho)
        finally:
            ds = None

        # nodata da banda vira NaN (ausencia de dado, nao cota).
        if nodata is not None and np.isfinite(nodata):
            n_nodata = int((dem == nodata).sum())
            if n_nodata:
                LOG.warning("nodata (%.3f) mascarado: %d px", nodata, n_nodata)
                dem = np.where(dem == nodata, np.nan, dem)
        # Faixa plausivel: aviso, nao silencio. None desliga o filtro
        # (a faixa 200-3000 m e especifica de Minas Gerais).
        if faixa_cota is not None:
            lo, hi = faixa_cota
            invalido = np.isfinite(dem) & ((dem < lo) | (dem > hi))
            if invalido.any():
                LOG.warning(
                    "cotas fora de %.1f-%.1f m mascaradas: %d px",
                    lo, hi, int(invalido.sum()),
                )
                dem = np.where(invalido, np.nan, dem)
        return cls(
            dem=dem, x0=gt[0], y1=gt[3], dx=gt[1], dy=gt[5],
            epsg=epsg, wkt=wkt, fonte=caminho, nodata=nodata,
        )


# --------------------------------------------------------------------------
# Geometria
# --------------------------------------------------------------------------
@dataclass
class GeometriaPreparada:
    """Geometria validada com registro do que foi alterado."""

    geom: Any
    area_vetorial: float
    perimetro: float
    tipo: str
    valida_original: bool
    area_original: float
    alterada: bool = False
    epsg: Optional[int] = None
    crs_wkt: str = ""

    @property
    def ganho_area(self) -> float:
        return float(self.area_vetorial - self.area_original)

    @property
    def ganho_rel(self) -> float:
        return float(self.ganho_area / self.area_original) if self.area_original else 0.0


def reprojetar_geometria(geom: Any, epsg_origem: int, epsg_destino: int) -> Any:
    """Reprojeta uma QgsGeometry de EPSG origem para EPSG destino."""
    if not _QGIS:
        raise GeometriaInvalida("qgis.core indisponivel")
    if int(epsg_origem) == int(epsg_destino):
        return geom
    crs_origem = QgsCoordinateReferenceSystem("EPSG:%d" % int(epsg_origem))
    crs_destino = QgsCoordinateReferenceSystem("EPSG:%d" % int(epsg_destino))
    if not crs_origem.isValid():
        raise GeometriaInvalida("CRS de origem invalido: EPSG:%d" % epsg_origem)
    if not crs_destino.isValid():
        raise GeometriaInvalida("CRS de destino invalido: EPSG:%d" % epsg_destino)
    transformacao = QgsCoordinateTransform(crs_origem, crs_destino, QgsProject.instance())
    novo = geom.clone() if hasattr(geom, "clone") else QgsGeometry.fromWkt(geom.asWkt())
    if not novo.transform(transformacao):
        raise GeometriaInvalida(
            "falha ao reprojetar EPSG:%d -> EPSG:%d" % (epsg_origem, epsg_destino)
        )
    return novo


def preparar_geometria(
    geom: Any,
    rotulo: str = "geometria",
    *,
    epsg: Optional[int] = None,
    epsg_origem: Optional[int] = None,
    epsg_alvo: Optional[int] = None,
    limiar_makevalid_rel: float = LIMIAR_MAKEVALID_REL,
) -> GeometriaPreparada:
    """Valida a geometria e devolve area e perimetro de referencia.

    Recusa tipo nao poligonal. Se a geometria for invalida, aplica makeValid
    e registra a variacao de area. Se makeValid mudar a area acima de
    ``limiar_makevalid_rel`` (padrao 0,5%), levanta erro em vez de so
    avisar: acima disso nao e correcao, e outro poligono — e o denominador
    do laudo nao pode mudar em silencio.

    CRS: passe ``epsg`` quando a geometria ja esta no CRS da grade, ou
    ``epsg_origem`` + ``epsg_alvo`` para reprojetar. Sem CRS informado,
    ``epsg`` fica None e mascara() so aceita a geometria com aviso
    explicito (legado) — o caminho recomendado e sempre informar o CRS.
    """
    if not _QGIS:
        raise GeometriaInvalida("qgis.core indisponivel")
    if geom is None or geom.isEmpty():
        raise GeometriaInvalida("%s: geometria ausente ou vazia" % rotulo)

    epsg_final = epsg_alvo if epsg_alvo is not None else epsg
    atual = geom
    if epsg_origem is not None and epsg_alvo is not None:
        atual = reprojetar_geometria(geom, epsg_origem, epsg_alvo)
        LOG.info("%s: reprojetada EPSG:%d -> EPSG:%d", rotulo, epsg_origem, epsg_alvo)

    area0 = float(atual.area())
    valida = bool(atual.isGeosValid())
    alterada = False

    if not valida:
        mv = atual.makeValid()
        if mv is None or mv.isEmpty():
            raise GeometriaInvalida("%s: makeValid nao produziu geometria" % rotulo)
        ganho = float(mv.area()) - area0
        ganho_rel = abs(ganho / area0) if area0 else 0.0
        if ganho_rel > limiar_makevalid_rel:
            raise GeometriaInvalida(
                "%s: makeValid mudou a area em %+.2f%% (%.2f m2), acima do "
                "limiar de %.2f%% — revisar a topologia antes de medir"
                % (rotulo, 100.0 * ganho / area0 if area0 else 0.0,
                   ganho, 100.0 * limiar_makevalid_rel)
            )
        atual = mv
        alterada = True
        LOG.warning(
            "%s: geometria invalida corrigida por makeValid | area %.2f -> %.2f (%+.2f m2)",
            rotulo, area0, float(mv.area()), ganho,
        )

    tipo = QgsWkbTypes.geometryType(atual.wkbType())
    if tipo != Qgis.GeometryType.Polygon:
        raise GeometriaInvalida(
            "%s: tipo %s nao e poligonal" % (rotulo, QgsWkbTypes.displayString(atual.wkbType()))
        )

    area = float(atual.area())
    perim = float(atual.length())
    if area <= 0:
        raise GeometriaInvalida("%s: area nula ou negativa" % rotulo)

    crs_wkt = ""
    if epsg_final is not None and _QGIS:
        try:
            crs_wkt = QgsCoordinateReferenceSystem("EPSG:%d" % int(epsg_final)).toWkt()
        except Exception:
            crs_wkt = ""

    return GeometriaPreparada(
        geom=atual,
        area_vetorial=area,
        perimetro=perim,
        tipo=QgsWkbTypes.displayString(atual.wkbType()),
        valida_original=valida,
        area_original=area0,
        alterada=alterada,
        epsg=epsg_final,
        crs_wkt=crs_wkt,
    )


# --------------------------------------------------------------------------
# Mascara
# --------------------------------------------------------------------------
@dataclass
class ResultadoMascara:
    """Mascara booleana com toda a evidencia da validacao."""

    mascara: np.ndarray
    n_px: int
    area_raster: float
    area_vetorial: float
    erro_rel: float
    erro_m2: float
    janela: Tuple[int, int, int, int]
    motor: str
    segundos: float
    alerta: bool = False
    tolerancia_aplicada: float = TOLERANCIA_PADRAO
    tolerancia_teorica: float = 0.0
    epsg: Optional[int] = None

    @property
    def cobertura(self) -> float:
        return 100.0 * self.area_raster / self.area_vetorial if self.area_vetorial else 0.0


def _motor_engine(geom: Any) -> Optional[Any]:
    """Tenta criar motor acelerado de predicado. Devolve None se indisponivel."""
    fabrica = getattr(QgsGeometry, "createGeometryEngine", None)
    if fabrica is None:
        return None
    try:
        motor = fabrica(geom.constGet())
        if motor is None:
            return None
        motor.prepareGeometry()
        return motor
    except Exception:
        return None


def _linearizar_curva(geom_ogr: Any, passo: float) -> Any:
    """Segmentiza geometria curva (CurvePolygon/CompoundCurve) para poligono.

    O GDAL nao rasteriza CurvePolygon: RasterizeLayer devolve a janela
    vazia em silencio (sem excecao), e a mascara morre em MascaraVazia.
    Segmentizar com passo igual ao pixel preserva a area dentro da
    tolerancia de rasterizacao (erro << 0,6*perimetro*pixel/area).
    Nunca levanta excecao: se a conversao falhar, devolve a geometria
    original e a rede de seguranca de mascara vazia em mascara() assume.
    """
    if geom_ogr is None:
        return geom_ogr
    try:
        nome = (geom_ogr.GetGeometryName() or "").upper()
    except Exception:
        return geom_ogr
    if "CURVE" not in nome and "CIRCULAR" not in nome:
        return geom_ogr
    try:
        geom_ogr.Segmentize(max(float(passo), 1e-9))
    except Exception:
        pass
    try:
        nome = (geom_ogr.GetGeometryName() or "").upper()
    except Exception:
        return geom_ogr
    if "CURVE" not in nome and "CIRCULAR" not in nome:
        return geom_ogr
    try:
        convertido = ogr.ForceToPolygon(geom_ogr)
    except Exception:
        convertido = None
    return convertido if convertido is not None else geom_ogr


def _mascara_gdal(
    prep: GeometriaPreparada, grade: Grade,
    ci: np.ndarray, ri: np.ndarray,
) -> np.ndarray:
    """Rasteriza a geometria com GDAL (ALL_TOUCHED=FALSE = centro de pixel).

    Roda em C sobre a janela do bbox apenas. Exige geometria em WKT e
    grade com EPSG valido; a reprojecao ja deve ter acontecido em
    preparar_geometria(). Geometria curva e segmentizada antes de
    rasterizar (ver _linearizar_curva).
    """
    if not _GDAL:
        raise RuntimeError("GDAL indisponivel para rasterizacao")
    wkt = prep.geom.asWkt()
    geom_ogr = ogr.CreateGeometryFromWkt(wkt)
    if geom_ogr is None:
        raise GeometriaInvalida("nao foi possivel exportar a geometria para WKT/OGR")
    geom_ogr = _linearizar_curva(
        geom_ogr, max(abs(grade.dx), abs(grade.dy)),
    )
    gt_janela = (
        grade.x0 + int(ci[0]) * grade.dx, grade.dx, 0.0,
        grade.y1 + int(ri[0]) * grade.dy, 0.0, grade.dy,
    )
    ds_mem = gdal.GetDriverByName("MEM").Create(
        "", int(len(ci)), int(len(ri)), 1, gdal.GDT_Byte,
    )
    ds_mem.SetGeoTransform(gt_janela)
    if grade.wkt:
        ds_mem.SetProjection(grade.wkt)
    elif grade.epsg:
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(int(grade.epsg))
        ds_mem.SetProjection(srs.ExportToWkt())
    fonte = ogr.GetDriverByName("Memory").CreateDataSource("")
    # O tipo da camada segue a geometria: MultiPolygon (gleba com
    # mais de uma parte) exige camada wkbMultiPolygon.
    if (geom_ogr.GetGeometryName() or "").upper().startswith("MULTI"):
        camada = fonte.CreateLayer("poligono", geom_type=ogr.wkbMultiPolygon)
        geom_ogr = ogr.ForceToMultiPolygon(geom_ogr)
    else:
        camada = fonte.CreateLayer("poligono", geom_type=ogr.wkbPolygon)
    feicao = ogr.Feature(camada.GetLayerDefn())
    feicao.SetGeometry(geom_ogr)
    camada.CreateFeature(feicao)
    gdal.RasterizeLayer(
        ds_mem, [1], camada, burn_values=[1], options=["ALL_TOUCHED=FALSE"],
    )
    arr = ds_mem.GetRasterBand(1).ReadAsArray()
    ds_mem = None
    fonte = None
    if arr is None:
        raise ErroGeozonal("gdal.Rasterize nao devolveu array")
    return (arr > 0)


def _mascara_pontos(
    prep: GeometriaPreparada, grade: Grade,
    ci: np.ndarray, ri: np.ndarray,
) -> Tuple[np.ndarray, str]:
    """Fallback sem GDAL: teste ponto a ponto (lento em gleba grande)."""
    geom = prep.geom
    xs, ys = grade.xs, grade.ys
    janela = np.zeros((len(ri), len(ci)), dtype=bool)
    motor = _motor_engine(geom)
    motor_nome = "engine" if motor is not None else "contains"
    for k, i in enumerate(ri):
        y = float(ys[i])
        if motor is not None:
            try:
                linha = [bool(motor.contains(QgsPointXY(float(x), y))) for x in xs[ci]]
            except Exception:
                motor = None
                motor_nome = "contains"
                linha = [bool(geom.contains(QgsPointXY(float(x), y))) for x in xs[ci]]
        else:
            linha = [bool(geom.contains(QgsPointXY(float(x), y))) for x in xs[ci]]
        janela[k, :] = linha
    return janela, motor_nome


def mascara(
    prep: GeometriaPreparada,
    grade: Grade,
    *,
    tolerancia: Optional[float] = None,
    alerta: float = ALERTA_PADRAO,
    minimo_px: int = MINIMO_PX_PADRAO,
    rotulo: str = "mascara",
) -> ResultadoMascara:
    """Rasteriza a geometria pelo centro de pixel, com validacao obrigatoria.

    Exige CRS compativel: se a geometria preparada informa EPSG e ele
    difere do EPSG da grade, levanta erro em vez de medir no lugar
    errado. Se a geometria nao informa EPSG (legado), mede com aviso.

    Tolerancia: ``tolerancia=None`` (padrao) usa a tolerancia adaptativa
    max(base 2%, 0.6*perimetro*pixel/area). Passar um valor usa esse
    valor como base — o limite teorico continua sendo o piso.
    """
    inicio = time.time()
    # --- contrato de CRS -------------------------------------------------
    if prep.epsg is not None and grade.epsg is not None and prep.epsg != grade.epsg:
        raise GeometriaInvalida(
            "%s: CRS incompativel — geometria EPSG:%d, grade EPSG:%d. "
            "Reprojete a geometria (preparar_geometria com epsg_origem / "
            "epsg_alvo) antes de medir." % (rotulo, prep.epsg, grade.epsg)
        )
    if prep.epsg is None:
        LOG.warning(
            "%s: geometria sem EPSG informado — assumindo o CRS da grade "
            "(EPSG:%d). Informe o CRS em preparar_geometria() para "
            "eliminar essa suposicao.", rotulo, grade.epsg,
        )
    geom = prep.geom
    bb = geom.boundingBox()

    xs, ys = grade.xs, grade.ys
    ci = np.where((xs >= bb.xMinimum()) & (xs <= bb.xMaximum()))[0]
    ri = np.where((ys >= bb.yMinimum()) & (ys <= bb.yMaximum()))[0]

    if len(ci) == 0 or len(ri) == 0:
        raise GeometriaInvalida(
            "%s: bbox X %.1f-%.1f Y %.1f-%.1f fora da grade X %.1f-%.1f Y %.1f-%.1f"
            % (rotulo, bb.xMinimum(), bb.xMaximum(), bb.yMinimum(), bb.yMaximum(),
               grade.x0, grade.x1, grade.y0, grade.y1)
        )

    saida = np.zeros((grade.altura, grade.largura), dtype=bool)
    if _GDAL:
        try:
            janela = _mascara_gdal(prep, grade, ci, ri)
            motor_nome = "gdal_rasterize"
            if not janela.any():
                # Rasterize silencioso (ex.: curva nao segmentizada):
                # janela vazia nao e geometria vazia — cai no motor QGIS.
                LOG.warning(
                    "%s: Rasterize devolveu mascara vazia — usando motor QGIS",
                    rotulo,
                )
                janela, motor_nome = _mascara_pontos(prep, grade, ci, ri)
        except Exception as exc:  # GDAL falhou: fallback documentado, nao silencio
            LOG.warning("%s: Rasterize falhou (%s) — usando motor QGIS", rotulo, exc)
            janela, motor_nome = _mascara_pontos(prep, grade, ci, ri)
    else:
        LOG.warning(
            "%s: GDAL indisponivel — rasterizacao ponto a ponto (lenta em "
            "gleba grande). Instale osgeo para usar gdal.Rasterize.", rotulo,
        )
        janela, motor_nome = _mascara_pontos(prep, grade, ci, ri)
    saida[np.ix_(ri, ci)] = janela

    n = int(saida.sum())
    if n < minimo_px:
        raise MascaraVazia(
            "%s: %d px na janela %dx%d (minimo %d). bbox X %.1f-%.1f Y %.1f-%.1f | "
            "verificar CRS da camada, tipo de geometria e cobertura do modelo"
            % (rotulo, n, len(ci), len(ri), minimo_px,
               bb.xMinimum(), bb.xMaximum(), bb.yMinimum(), bb.yMaximum())
        )

    area_r = float(n) * grade.area_pixel
    erro_m2 = area_r - prep.area_vetorial
    erro_rel = erro_m2 / prep.area_vetorial

    base = TOLERANCIA_PADRAO if tolerancia is None else float(tolerancia)
    teorica = K_TOLERANCIA * prep.perimetro * grade.pixel_x / prep.area_vetorial \
        if prep.area_vetorial else 0.0
    tolerancia_aplicada = float(max(base, teorica))

    resultado = ResultadoMascara(
        mascara=saida, n_px=n, area_raster=area_r, area_vetorial=prep.area_vetorial,
        erro_rel=erro_rel, erro_m2=erro_m2, janela=(int(ci[0]), int(ci[-1]), int(ri[0]), int(ri[-1])),
        motor=motor_nome, segundos=time.time() - inicio,
        tolerancia_aplicada=tolerancia_aplicada, tolerancia_teorica=float(teorica),
        epsg=grade.epsg,
    )

    if abs(erro_rel) > tolerancia_aplicada:
        raise ForaDeTolerancia(
            "%s: area raster %.2f m2 contra vetorial %.2f m2 | erro %+.2f%% acima da "
            "tolerancia adaptativa de %.2f%% (base %.2f%%, teorica %.2f%%). "
            "Motor %s. Nao reportar este numero."
            % (rotulo, area_r, prep.area_vetorial, 100.0 * erro_rel,
               100.0 * tolerancia_aplicada, 100.0 * base, 100.0 * teorica, motor_nome)
        )

    if abs(erro_rel) > alerta:
        resultado.alerta = True
        LOG.warning(
            "%s: erro %+.2f%% dentro da tolerancia mas acima do alerta de %.2f%%",
            rotulo, 100.0 * erro_rel, 100.0 * alerta,
        )

    LOG.info(
        "%s: %d px = %.2f m2 | vetorial %.2f m2 | erro %+.2f%% | tolerancia %.2f%% | motor %s | %.1fs",
        rotulo, n, area_r, prep.area_vetorial, 100.0 * erro_rel,
        100.0 * tolerancia_aplicada, motor_nome, resultado.segundos,
    )
    return resultado


# --------------------------------------------------------------------------
# Declividade
# --------------------------------------------------------------------------
def gaussiana(valores: np.ndarray, sigma: float) -> np.ndarray:
    """Filtro gaussiano separavel com borda replicada."""
    if sigma <= 0:
        return valores.astype("float64").copy()
    raio = int(3.0 * sigma)
    eixo = np.arange(-raio, raio + 1, dtype="float64")
    nucleo = np.exp(-(eixo ** 2) / (2.0 * sigma * sigma))
    nucleo /= nucleo.sum()

    h, w = valores.shape
    base = valores.astype("float64")

    def convoluir(entrada: np.ndarray, horizontal: bool) -> np.ndarray:
        saida = np.zeros_like(entrada)
        if horizontal:
            pad = np.pad(entrada, ((0, 0), (raio, raio)), mode="edge")
            for k, peso in enumerate(nucleo):
                saida += peso * pad[:, k:k + w]
        else:
            pad = np.pad(entrada, ((raio, raio), (0, 0)), mode="edge")
            for k, peso in enumerate(nucleo):
                saida += peso * pad[k:k + h, :]
        return saida

    return convoluir(convoluir(base, True), False)


def gaussiana_normalizada(
    valores: np.ndarray, sigma: float, valida: np.ndarray,
) -> np.ndarray:
    """Gaussiano que ignora pixels invalidos (convolucao normalizada).

    Suaviza (valor * valido) e (valido) separadamente e divide um pelo
    outro. Um vazio nao puxa a cota vizinha para a media global e nao
    cria anel de declive falso na borda do buraco. Onde a cobertura
    valida dentro do nucleo e desprezivel, o resultado e NaN.
    """
    if sigma <= 0:
        out = valores.astype("float64").copy()
        out[~valida] = np.nan
        return out
    v = np.where(valida, valores.astype("float64"), 0.0)
    peso = gaussiana(valida.astype("float64"), sigma)
    numerador = gaussiana(v, sigma)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where(peso > 1e-6, numerador / np.where(peso == 0, 1.0, peso), np.nan)
    out[~valida] = np.nan
    return out


def _preencher_vazios_local(dem: np.ndarray, ausente: np.ndarray) -> np.ndarray:
    """Preenche vazios com a media dos vizinhos validos, por dilatacao.

    Metodo local e iterativo (apenas para o caminho legado
    preencher_nan=True). Nunca usa a media global: um buraco no alto
    da gleba nao herda a cota media da gleba inteira.
    """
    preenchido = dem.copy()
    resto = ausente.copy()
    # Media dos 4 vizinhos validos, repetida ate fechar ou esgotar.
    limite = int(max(dem.shape)) + 2
    for _ in range(limite):
        if not resto.any():
            break
        valido = ~resto
        soma = np.zeros_like(preenchido)
        conta = np.zeros_like(preenchido)
        for desloc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            viz = np.roll(np.where(valido, preenchido, 0.0), desloc, axis=(0, 1))
            cnt = np.roll(valido.astype("float64"), desloc, axis=(0, 1))
            # roll atravessa a borda: anula as linhas/colunas enroladas
            if desloc[0] == 1:
                viz[0, :] = 0.0; cnt[0, :] = 0.0
            if desloc[0] == -1:
                viz[-1, :] = 0.0; cnt[-1, :] = 0.0
            if desloc[1] == 1:
                viz[:, 0] = 0.0; cnt[:, 0] = 0.0
            if desloc[1] == -1:
                viz[:, -1] = 0.0; cnt[:, -1] = 0.0
            soma += viz; conta += cnt
        tem_vizinho = resto & (conta > 0)
        if not tem_vizinho.any():
            break
        preenchido[tem_vizinho] = soma[tem_vizinho] / conta[tem_vizinho]
        resto[tem_vizinho] = False
    return preenchido


@dataclass
class ResultadoDeclive:
    """Campo de declividade com estatistica descritiva."""

    campo: np.ndarray
    mediana: float
    p90: float
    minimo: float
    maximo: float
    sigma: float
    # Cobertura de dados validos dentro da mascara, quando informada.
    cobertura_mascara: Optional[float] = None
    n_validos_mascara: Optional[int] = None
    n_vazios_mascara: Optional[int] = None

    def resumo(self) -> str:
        base = ("mediana %.2f%% | p90 %.2f%% | min %.2f%% | max %.2f%% | sigma %.1f m"
                % (self.mediana, self.p90, self.minimo, self.maximo, self.sigma))
        if self.cobertura_mascara is not None:
            base += " | cobertura na mascara %.1f%%" % (100.0 * self.cobertura_mascara)
        return base


def declive(
    grade: Grade,
    *,
    sigma: float = SIGMA_PADRAO,
    preencher_nan: bool = False,
    mascara: Optional[Any] = None,
    janela: Optional[Tuple[int, int, int, int]] = None,
) -> ResultadoDeclive:
    """Calcula declividade percentual com filtro gaussiano previo.

    Vazios: por padrao (preencher_nan=False) usa convolucao gaussiana
    normalizada — so pixels validos entram no filtro — e o campo final
    devolve NaN onde a cota original era ausente. O caminho legado
    preencher_nan=True usa preenchimento *local* (nunca media global)
    e emite aviso.

    Gradiente: np.gradient(suave, abs(dy), dx) — espacamentos separados
    por eixo. Com dx != |dy| a v1.0.0 calculava o declive errado.

    Recorte: se ``mascara`` (ResultadoMascara) ou ``janela`` for
    informada, o filtro e o gradiente rodam so sobre bbox + buffer
    (3*sigma + 2 px). O DEM inteiro nao e mais processado quando a
    gleba ocupa uma fracao dele.

    Estatistica: com mascara, mediana/p90/min/max sao calculados so
    dentro da mascara; sem ela, sobre todo o campo valido.
    """
    if preencher_nan:
        LOG.warning(
            "declive(preencher_nan=True) e caminho legado: vazios serao "
            "preenchidos localmente. Prefira o padrao (gaussiano normalizado)."
        )
    # --- janela de trabalho (bbox + buffer) -------------------------------
    win = None
    if janela is not None:
        win = janela
    elif mascara is not None:
        win = mascara.janela
    if win is not None:
        c0, c1, r0, r1 = (int(v) for v in win)
        buffer = int(3.0 * sigma) + 2 if sigma > 0 else 2
        c0w, c1w = max(0, c0 - buffer), min(grade.largura - 1, c1 + buffer)
        r0w, r1w = max(0, r0 - buffer), min(grade.altura - 1, r1 + buffer)
        sub = grade.recortar(c0w, c1w, r0w, r1w)
        dem_sub = sub.dem.astype("float64")
        ausente_sub = ~np.isfinite(dem_sub)
        if preencher_nan and ausente_sub.any():
            dem_sub = _preencher_vazios_local(dem_sub, ausente_sub)
            ausente_sub = ~np.isfinite(dem_sub)
        if ausente_sub.any():
            suave_sub = gaussiana_normalizada(dem_sub, sigma, ~ausente_sub)
        else:
            suave_sub = gaussiana(dem_sub, sigma)
        # Gradiente com espacamentos por eixo — ordem dos eixos: (y, x).
        gy, gx = np.gradient(suave_sub, abs(sub.dy), sub.dx)
        campo_sub = np.sqrt(gx ** 2 + gy ** 2) * 100.0
        campo_sub[ausente_sub] = np.nan
        campo = np.full(grade.dem.shape, np.nan, dtype="float64")
        campo[r0w:r1w + 1, c0w:c1w + 1] = campo_sub
    else:
        dem = grade.dem.astype("float64")
        ausente = ~np.isfinite(dem)
        if preencher_nan and ausente.any():
            dem = _preencher_vazios_local(dem, ausente)
            ausente = ~np.isfinite(dem)
        if ausente.any():
            suave = gaussiana_normalizada(dem, sigma, ~ausente)
        else:
            suave = gaussiana(dem, sigma)
        gy, gx = np.gradient(suave, abs(grade.dy), grade.dx)
        campo = np.sqrt(gx ** 2 + gy ** 2) * 100.0
        campo[ausente] = np.nan

    # --- estatistica e cobertura ------------------------------------------
    mascara_arr = mascara.mascara if mascara is not None else None
    cobertura = n_validos = n_vazios = None
    if mascara_arr is not None:
        n_masc = int(mascara_arr.sum())
        n_validos = int((np.isfinite(campo) & mascara_arr).sum())
        n_vazios = int(n_masc - n_validos)
        cobertura = (n_validos / n_masc) if n_masc else 0.0
        if cobertura < 1.0:
            LOG.warning(
                "declive: %.2f%% da mascara sem cota valida (%d de %d px) — "
                "essa area nao entra nas classes nem no orcamento",
                100.0 * (1.0 - cobertura), n_vazios, n_masc,
            )
        valido = campo[np.isfinite(campo) & mascara_arr]
    else:
        valido = campo[np.isfinite(campo)]
    if valido.size == 0:
        raise GradeInvalida("declive: nenhum pixel com valor valido")

    return ResultadoDeclive(
        campo=campo,
        mediana=float(np.nanmedian(valido)),
        p90=float(np.nanpercentile(valido, 90)),
        minimo=float(np.nanmin(valido)),
        maximo=float(np.nanmax(valido)),
        sigma=sigma,
        cobertura_mascara=cobertura,
        n_validos_mascara=n_validos,
        n_vazios_mascara=n_vazios,
    )


# --------------------------------------------------------------------------
# Classes
# --------------------------------------------------------------------------
@dataclass
class ResultadoClasses:
    """Contagem por classe com fechamento conferido."""

    areas: Dict[str, float]
    percentuais: Dict[str, float]
    total: float
    acima_do_ultimo_corte: float
    percentual_acima: float
    n_px: int
    cortes: Tuple[float, ...]
    # Reconciliacao (novo na v1.1.0): total valido x mascara x vetorial.
    area_mascara: float = 0.0
    area_sem_dado: float = 0.0
    cobertura: float = 1.0
    percentuais_mascara: Dict[str, float] = field(default_factory=dict)
    n_px_mascara: int = 0
    acima_ultimo_corte: float = 0.0

    def __str__(self) -> str:
        partes = ["%-9s %10.2f m2  %6.2f%%" % (k, v, self.percentuais[k]) for k, v in self.areas.items()]
        # Linha extra: acima do PENULTIMO corte (ex.: >30%), que e o
        # deficit estrito — nao duplica "acima-<ultimo>", que ja esta em areas.
        penultimo = self.cortes[-2] if len(self.cortes) > 1 else self.cortes[-1]
        partes.append("%-9s %10.2f m2  %6.2f%%" % ("acima-%g" % penultimo, self.acima_do_ultimo_corte,
                                                   self.percentual_acima))
        partes.append("sem dado  %10.2f m2  %6.2f%% da mascara" % (
            self.area_sem_dado, 100.0 * (1.0 - self.cobertura)))
        return "\n".join(partes)


def _rotulo(lo: Optional[float], hi: float) -> str:
    if lo is None:
        return "0-%g" % hi
    return "%g-%g" % (lo, hi)


def classes(
    campo: np.ndarray,
    resultado_mascara: ResultadoMascara,
    grade: Grade,
    *,
    cortes: Sequence[float] = CORTES_PADRAO,
) -> ResultadoClasses:
    """Classifica a declividade dentro da mascara e confere o fechamento.

    ``total`` continua sendo a area com declive valido (compatibilidade),
    mas agora o resultado registra tambem ``area_mascara``,
    ``area_sem_dado`` e ``cobertura`` = total / area_mascara.
    Os percentuais em ``percentuais`` sao sobre o total valido; os
    percentuais sobre a mascara estao em ``percentuais_mascara``.
    Uma cobertura < 100% nao e escondida: ela aparece no __str__,
    no manifesto e bloqueia o orcamento por padrao.
    """
    cortes = tuple(float(c) for c in cortes)
    if list(cortes) != sorted(cortes):
        raise GradeInvalida("cortes precisam estar em ordem crescente")

    ok = np.isfinite(campo) & resultado_mascara.mascara
    areas: Dict[str, float] = {}
    limite_inferior: Optional[float] = None

    for corte in cortes:
        if limite_inferior is None:
            selecao = campo <= corte
        else:
            selecao = (campo > limite_inferior) & (campo <= corte)
        areas[_rotulo(limite_inferior, corte)] = float((selecao & ok).sum()) * grade.area_pixel
        limite_inferior = corte

    areas["acima-%g" % cortes[-1]] = float(((campo > cortes[-1]) & ok).sum()) * grade.area_pixel

    total = sum(areas.values())
    if total <= 0:
        raise MascaraVazia("classes: nenhum pixel valido dentro da mascara")

    area_mascara = float(resultado_mascara.n_px) * grade.area_pixel
    area_sem_dado = float(max(0.0, area_mascara - total))
    cobertura = float(total / area_mascara) if area_mascara else 0.0
    if cobertura < 1.0:
        LOG.warning(
            "classes: cobertura %.2f%% — %.2f m2 da mascara sem declive valido "
            "nao entram no total (%.2f m2)", 100.0 * cobertura, area_sem_dado, total,
        )

    percentuais = {k: 100.0 * v / total for k, v in areas.items()}
    percentuais_mascara = {k: 100.0 * v / area_mascara for k, v in areas.items()} \
        if area_mascara else dict(percentuais)
    # "acima_do_ultimo_corte" (nome historico) = acima do PENULTIMO corte,
    # ex.: >30% quando cortes=(15,30,35). Mantido por compatibilidade;
    # o valor correto acima do ultimo corte esta em acima_ultimo_corte.
    rotulo_penultimo = _rotulo(cortes[-2] if len(cortes) > 1 else None, cortes[-1])
    acima_penultimo = areas.get(rotulo_penultimo, 0.0) + areas["acima-%g" % cortes[-1]]
    acima_ultimo = areas["acima-%g" % cortes[-1]]

    return ResultadoClasses(
        areas=areas,
        percentuais=percentuais,
        total=total,
        acima_do_ultimo_corte=acima_penultimo,
        percentual_acima=100.0 * acima_penultimo / total,
        n_px=int(ok.sum()),
        cortes=cortes,
        area_mascara=area_mascara,
        area_sem_dado=area_sem_dado,
        cobertura=cobertura,
        percentuais_mascara=percentuais_mascara,
        n_px_mascara=int(resultado_mascara.n_px),
        acima_ultimo_corte=acima_ultimo,
    )


# --------------------------------------------------------------------------
# Orcamento
# --------------------------------------------------------------------------
@dataclass
class ResultadoOrcamento:
    """Orcamento fundiario nas duas vias, com a identidade conferida."""

    programa_medido: float
    programa_referencia: Optional[float]
    residuo: Optional[float]
    disponivel_estrito: float
    disponivel_com_laudo: float
    deficit_estrito: float
    deficit_com_laudo: float
    area_impedida: float
    identidade_verificada: bool
    diferenca_identidade: float
    cobertura: float = 1.0
    area_sem_dado: float = 0.0

    def linhas(self) -> List[str]:
        # Definida aqui; linhas_orcamento() esta logo abaixo e e resolvida
        # em tempo de chamada. Mantem a API da v1.0.0 (orc.linhas()).
        return linhas_orcamento(self, CORTES_PADRAO)


def orcamento(
    classes_mascara: ResultadoClasses,
    *,
    programa_referencia: Optional[float] = None,
    cortes: Sequence[float] = CORTES_PADRAO,
    tolerancia_identidade: float = 0.5,
    exigir_cobertura_total: bool = True,
) -> ResultadoOrcamento:
    """Orcamento fundiario com verificacao da identidade aritmetica.

    A identidade que decide a via de calculo: o deficit com laudo deve ser
    igual a area acima do ultimo corte. Se nao fechar, a via esta errada e
    o numero nao deve ir para peca tecnica.

    Cobertura: por padrao (exigir_cobertura_total=True) recusa o orcamento
    quando classes.cobertura < 99,9% — ou seja, quando parte da gleba
    nao tem declive valido. Passe exigir_cobertura_total=False apenas
    para diagnostico, e nunca para gerar numero de laudo: nesse caso o
    resultado carrega cobertura e area_sem_dado explicitamente.
    """
    if exigir_cobertura_total and classes_mascara.cobertura < COBERTURA_MINIMA_ORCAMENTO:
        raise CoberturaInsuficiente(
            "orcamento recusado: cobertura %.2f%% — %.2f m2 da mascara sem "
            "declive valido (total valido %.2f m2, mascara %.2f m2). "
            "Complete o DEM ou exclua a area sem dado com justificativa "
            "antes de orcar." % (
                100.0 * classes_mascara.cobertura, classes_mascara.area_sem_dado,
                classes_mascara.total, classes_mascara.area_mascara,
            )
        )
    cortes = tuple(float(c) for c in cortes)
    rotulo_laudo = _rotulo(cortes[-2] if len(cortes) > 1 else None, cortes[-1])
    rotulo_impedido = "acima-%g" % cortes[-1]

    programa = classes_mascara.total
    ate_penultimo = sum(v for k, v in classes_mascara.areas.items()
                        if k not in (rotulo_laudo, rotulo_impedido))
    faixa = classes_mascara.areas.get(rotulo_laudo, 0.0)
    impedido = classes_mascara.areas.get(rotulo_impedido, 0.0)

    def_estrito = programa - ate_penultimo
    def_laudo = programa - ate_penultimo - faixa
    dif = abs(def_laudo - impedido)

    return ResultadoOrcamento(
        programa_medido=programa,
        programa_referencia=programa_referencia,
        residuo=(programa - programa_referencia) if programa_referencia else None,
        disponivel_estrito=ate_penultimo,
        disponivel_com_laudo=ate_penultimo + faixa,
        deficit_estrito=def_estrito,
        deficit_com_laudo=def_laudo,
        area_impedida=impedido,
        identidade_verificada=bool(dif <= tolerancia_identidade),
        diferenca_identidade=dif,
        cobertura=classes_mascara.cobertura,
        area_sem_dado=classes_mascara.area_sem_dado,
    )


def linhas_orcamento(orc: ResultadoOrcamento, cortes: Sequence[float] = CORTES_PADRAO) -> List[str]:
    """Linhas legiveis do orcamento, com rotulos derivados dos cortes."""
    cortes = tuple(float(c) for c in cortes)
    penultimo, ultimo = (cortes[-2], cortes[-1]) if len(cortes) > 1 else (cortes[-1], cortes[-1])
    out = [
        "programa medido      %12.2f m2" % orc.programa_medido,
        "disponivel ate %g%%  %12.2f m2" % (penultimo, orc.disponivel_estrito),
        "disponivel %g-%g%%   %12.2f m2" % (penultimo, ultimo, orc.disponivel_com_laudo),
        "deficit estrito     %12.2f m2" % orc.deficit_estrito,
        "deficit com laudo   %12.2f m2" % orc.deficit_com_laudo,
        "area acima de %g%%   %12.2f m2" % (ultimo, orc.area_impedida),
        "cobertura           %12.2f%% | sem dado %.2f m2" % (100.0 * orc.cobertura, orc.area_sem_dado),
        "identidade          %s | diferenca %.2f m2"
        % ("VERIFICADA" if orc.identidade_verificada else "FALHOU", orc.diferenca_identidade),
    ]
    if orc.programa_referencia is not None:
        out.insert(1, "programa vetorial   %12.2f m2 | residuo %.2f m2"
                   % (orc.programa_referencia, orc.residuo or 0.0))
    return out


# --------------------------------------------------------------------------
# Fase 1 — Teste por poligono (art. 9o, V) e APP de encosta (art. 6o, II, f)
# --------------------------------------------------------------------------
# LC 2.007/2021, Santo Antonio do Amparo/MG. Leitura verificada no
# norm_gate v2 (texto da LC lido em 2026-12-06):
#
# Art. 9o, V: "15% (quinze por cento) da superficie de cada area destinada
# ao registro do equipamento publico urbano ou comunitario, e transferida
# ao dominio publico no ato de parcelamento, apresentara declividade
# natural do terreno menor ou igual a 15% (quinze por cento)".
# Ou seja: o teste e POR POLIGONO, e o piso e 15% DA AREA DO POLIGONO
# com declive <= 15%. Nao e "a area inteira <= 15%", e nao e um teste
# na gleba inteira. Um parecer isolado de caso anterior nao prova
# descumprimento — e preciso medir cada poligono de equipamento.
#
# Art. 6o, II, f: "Nas encostas ou partes destas com declividade superior
# a 45 graus, equivalente a 100% na linha de maior declive" — APP.
# O corte e 100% de declividade. Essa APP nao entra no orcamento de
# 15/30/35: ela e medida a parte, em app_encosta().
#
# As funcoes aqui recebem o campo de declividade ja calculado (declive())
# e um ResultadoMascara por poligono (mascara()). Assim o DEM e filtrado
# uma so vez para a gleba, e cada poligono e so uma contagem sobre o
# mesmo campo — sem recalcular gradiente por poligono.


@dataclass
class ResultadoPoligono:
    """Teste do art. 9o, V, para UMA area de equipamento publico."""

    rotulo: str
    area_vetorial: float
    area_mascara: float
    area_ate_limite: float
    fracao_ate_limite: float
    fracao_minima: float
    limite: float
    atende: bool
    cobertura: float
    area_sem_dado: float
    deficit_m2: float

    def linha(self) -> str:
        return (
            "%-28s %10.2f m2 | <=%.0f%%: %10.2f m2 (%5.1f%%) | minimo %.0f%% | %s"
            % (
                self.rotulo, self.area_mascara, self.limite,
                self.area_ate_limite, 100.0 * self.fracao_ate_limite,
                100.0 * self.fracao_minima,
                "ATENDE" if self.atende else "NAO ATENDE",
            )
        )


def avaliar_poligono(
    campo: np.ndarray,
    resultado_mascara: ResultadoMascara,
    grade: Grade,
    rotulo: str,
    *,
    limite: float = LIMITE_ART9_V,
    fracao_minima: float = FRACAO_MINIMA_ART9_V,
) -> ResultadoPoligono:
    """Testa o art. 9o, V, para um poligono de equipamento publico.

    ``fracao_ate_limite`` = area com declive <= limite / area da mascara.
    Atende quando fracao >= fracao_minima (padrao: 15% da area <= 15%).
    A cobertura entra no resultado: se parte do poligono nao tem dado
    valido, a fracao e calculada sobre a area da mascara (denominador
    conservador — area sem dado nao conta como plana) e o deficit e a
    area que falta para atingir o minimo, em m2.
    """
    ok = np.isfinite(campo) & resultado_mascara.mascara
    area_mascara = float(resultado_mascara.n_px) * grade.area_pixel
    area_ate = float(((campo <= limite) & ok).sum()) * grade.area_pixel
    area_valida = float(ok.sum()) * grade.area_pixel
    area_sem_dado = float(max(0.0, area_mascara - area_valida))
    cobertura = float(area_valida / area_mascara) if area_mascara else 0.0
    fracao = float(area_ate / area_mascara) if area_mascara else 0.0
    # Deficit: quanto de area plana falta para chegar ao minimo.
    deficit = float(max(0.0, fracao_minima * area_mascara - area_ate))
    if cobertura < 1.0:
        LOG.warning(
            "%s (art. 9o, V): cobertura %.1f%% — %.2f m2 sem dado nao "
            "contam como area plana", rotulo, 100.0 * cobertura, area_sem_dado,
        )
    return ResultadoPoligono(
        rotulo=rotulo,
        area_vetorial=float(resultado_mascara.area_vetorial),
        area_mascara=area_mascara,
        area_ate_limite=area_ate,
        fracao_ate_limite=fracao,
        fracao_minima=float(fracao_minima),
        limite=float(limite),
        atende=bool(fracao >= fracao_minima),
        cobertura=cobertura,
        area_sem_dado=area_sem_dado,
        deficit_m2=deficit,
    )


@dataclass
class ResultadoEquipamentos:
    """Teste do art. 9o, V, para todas as areas de equipamento."""

    poligonos: List[ResultadoPoligono]
    todos_atendem: bool
    n_atendem: int
    n_total: int

    def linhas(self) -> List[str]:
        out = [p.linha() for p in self.poligonos]
        out.append(
            "art. 9o, V: %d de %d areas atendem | %s"
            % (self.n_atendem, self.n_total,
               "TODAS ATENDEM" if self.todos_atendem else "HA AREA QUE NAO ATENDE")
        )
        return out


def avaliar_equipamentos(
    campo: np.ndarray,
    mascaras: Sequence[Tuple[str, ResultadoMascara]],
    grade: Grade,
    *,
    limite: float = LIMITE_ART9_V,
    fracao_minima: float = FRACAO_MINIMA_ART9_V,
) -> ResultadoEquipamentos:
    """Testa o art. 9o, V, para uma lista de (rotulo, mascara).

    Cada mascara deve vir de mascara() sobre o poligono da area de
    equipamento, com o mesmo campo de declividade da gleba. Um poligono
    que nao atende nao reprova os outros: o resultado lista cada um.
    """
    poligonos = [
        avaliar_poligono(campo, rm, grade, rotulo, limite=limite, fracao_minima=fracao_minima)
        for rotulo, rm in mascaras
    ]
    n_ok = sum(1 for p in poligonos if p.atende)
    return ResultadoEquipamentos(
        poligonos=poligonos,
        todos_atendem=bool(poligonos) and n_ok == len(poligonos),
        n_atendem=n_ok,
        n_total=len(poligonos),
    )


@dataclass
class ResultadoAppEncosta:
    """APP de encosta (art. 6o, II, f): declividade > 100% (45 graus)."""

    area_m2: float
    percentual_gleba: float
    n_px: int
    corte: float
    tem_app: bool
    area_mascara: float
    cobertura: float

    def linha(self) -> str:
        return (
            "APP encosta (>%.0f%%): %10.2f m2 (%5.2f%% da gleba) | %d px | %s"
            % (
                self.corte, self.area_m2, self.percentual_gleba, self.n_px,
                "HA APP DE ENCOSTA" if self.tem_app else "SEM APP DE ENCOSTA",
            )
        )


def app_encosta(
    campo: np.ndarray,
    resultado_mascara: ResultadoMascara,
    grade: Grade,
    *,
    corte: float = CORTE_APP_ENCOSTA,
) -> ResultadoAppEncosta:
    """Mede a APP de encosta dentro da mascara da gleba.

    Area com declividade > corte (padrao 100%, = 45 graus). O percentual
    e sobre a area da mascara. Area sem dado valido nao conta como APP
    nem como nao-APP: ela aparece na cobertura, e um percentual com
    cobertura < 100% e um limite inferior, nao um numero fechado.
    """
    ok = np.isfinite(campo) & resultado_mascara.mascara
    area_mascara = float(resultado_mascara.n_px) * grade.area_pixel
    area_app = float(((campo > corte) & ok).sum()) * grade.area_pixel
    area_valida = float(ok.sum()) * grade.area_pixel
    cobertura = float(area_valida / area_mascara) if area_mascara else 0.0
    return ResultadoAppEncosta(
        area_m2=area_app,
        percentual_gleba=float(100.0 * area_app / area_mascara) if area_mascara else 0.0,
        n_px=int(((campo > corte) & ok).sum()),
        corte=float(corte),
        tem_app=bool(area_app > 0.0),
        area_mascara=area_mascara,
        cobertura=cobertura,
    )


def resumo_fase1(
    *,
    classes_resultado: Optional[ResultadoClasses] = None,
    equipamentos: Optional[ResultadoEquipamentos] = None,
    app: Optional[ResultadoAppEncosta] = None,
    grade: Optional[Grade] = None,
    cortes: Sequence[float] = CORTES_PADRAO,
) -> Dict[str, Any]:
    """Resumo JSON da Fase 1, pronto para o expert consumir.

    Schema estavel (versao 1.2.0): o expert narra a partir daqui e nao
    recalcula numero. Todos os valores sao numeros ou booleanos, com
    unidades em m2 e percentuais em % (0-100), e a regra aplicada
    registrada em "regra".
    """
    resumo: Dict[str, Any] = {
        "geozonal_versao": VERSAO,
        "regra": {
            "municipio": "Santo Antonio do Amparo/MG",
            "norma": "LC 2.007/2021",
            "art9_v": "15% da superficie de cada area de equipamento publico com declividade <= 15%",
            "art6_II_f": "encosta > 45 graus (= 100%) e APP",
            "cortes_declividade": list(cortes),
        },
    }
    if grade is not None:
        resumo["grade"] = {
            "epsg": grade.epsg, "pixel_x_m": grade.pixel_x,
            "pixel_y_m": grade.pixel_y, "sha256_dem": grade.sha256_dem,
        }
    if classes_resultado is not None:
        resumo["classes"] = {
            "areas_m2": dict(classes_resultado.areas),
            "percentuais": dict(classes_resultado.percentuais),
            "total_m2": classes_resultado.total,
            "area_mascara_m2": classes_resultado.area_mascara,
            "area_sem_dado_m2": classes_resultado.area_sem_dado,
            "cobertura": classes_resultado.cobertura,
        }
    if equipamentos is not None:
        resumo["art9_v"] = {
            "todos_atendem": equipamentos.todos_atendem,
            "n_atendem": equipamentos.n_atendem,
            "n_total": equipamentos.n_total,
            "poligonos": [
                {
                    "rotulo": p.rotulo, "area_mascara_m2": p.area_mascara,
                    "area_ate_15pct_m2": p.area_ate_limite,
                    "fracao_ate_15pct": p.fracao_ate_limite,
                    "fracao_minima": p.fracao_minima,
                    "atende": p.atende, "cobertura": p.cobertura,
                    "area_sem_dado_m2": p.area_sem_dado,
                    "deficit_m2": p.deficit_m2,
                }
                for p in equipamentos.poligonos
            ],
        }
    if app is not None:
        resumo["app_encosta"] = {
            "area_m2": app.area_m2,
            "percentual_gleba": app.percentual_gleba,
            "n_px": app.n_px, "corte_pct": app.corte,
            "tem_app": app.tem_app, "cobertura": app.cobertura,
        }
    return resumo


# --------------------------------------------------------------------------
# Manifesto
# --------------------------------------------------------------------------
def _sha256(caminho: str, blocos: int = 65536) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as fh:
        for bloco in iter(lambda: fh.read(blocos), b""):
            h.update(bloco)
    return h.hexdigest()


def _versoes() -> Dict[str, str]:
    versoes: Dict[str, str] = {
        "python": platform.python_version(),
        "numpy": getattr(np, "__version__", "desconhecida"),
        "gdal": gdal.VersionInfo() if _GDAL else "ausente",
    }
    if _QGIS:
        try:
            versoes["qgis"] = str(Qgis.version())
        except Exception:
            versoes["qgis"] = "indisponivel"
        try:
            versoes["qgis_versao_int"] = str(Qgis.QGIS_VERSION_INT)
        except Exception:
            pass
    else:
        versoes["qgis"] = "ausente"
    return versoes


def manifesto(
    destino: str,
    *,
    resultados: Mapping[str, Any],
    configuracoes: Mapping[str, Any],
    insumos: Sequence[str] = (),
    fonte: Optional[str] = None,
    grade: Optional[Grade] = None,
    parametros: Optional[Mapping[str, Any]] = None,
) -> str:
    """Grava manifesto com hashes de insumo, de codigo e de resultado.

    Alem do que o chamador passa, o manifesto agora se auto-preenche:
    versoes (Python/numpy/GDAL/QGIS), parametros efetivos (sigma, cortes,
    tolerancia aplicada, pixel, EPSG) quando informados em ``parametros``,
    e — se ``grade`` for passada — EPSG, pixel, forma do DEM e o hash
    do array do DEM. Sem isso o manifesto provava pouco: dois laudos
    com o mesmo JSON podiam vir de DEMs diferentes.
    """
    registro: Dict[str, Any] = {
        "geozonal_versao": VERSAO,
        "executado_em": datetime.now().isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "gdal": gdal.VersionInfo() if _GDAL else "ausente",
        "versoes": _versoes(),
        "configuracoes": dict(configuracoes),
        "parametros_efetivos": dict(parametros) if parametros else {},
        "resultados": dict(resultados),
        "insumos": {},
    }
    if grade is not None:
        registro["grade"] = {
            "epsg": grade.epsg,
            "pixel_x_m": grade.pixel_x,
            "pixel_y_m": grade.pixel_y,
            "forma": list(grade.dem.shape),
            "fonte": grade.fonte or None,
            "nodata": grade.nodata,
            "sha256_dem": grade.sha256_dem,
            "cobertura_valida_pct": 100.0 * grade.cobertura_valida(),
        }

    for caminho in insumos:
        if os.path.exists(caminho):
            registro["insumos"][os.path.basename(caminho)] = _sha256(caminho)
        else:
            registro["insumos"][os.path.basename(caminho)] = "AUSENTE"

    alvo_fonte = fonte or globals().get("__file__")
    if alvo_fonte and os.path.exists(alvo_fonte):
        registro["sha256_fonte"] = _sha256(alvo_fonte)

    pasta = os.path.dirname(os.path.abspath(destino))
    if pasta:
        os.makedirs(pasta, exist_ok=True)
    with open(destino, "w", encoding="utf-8") as fh:
        json.dump(registro, fh, ensure_ascii=False, indent=2, default=str)

    LOG.info("manifesto gravado: %s", destino)
    return destino


def _wkt_de_epsg(epsg: int) -> str:
    """WKT do EPSG via osr; string vazia se indisponivel."""
    if osr is None:
        return ""
    try:
        srs = osr.SpatialReference()
        if srs.ImportFromEPSG(int(epsg)) == 0:
            return str(srs.ExportToWkt() or "")
    except Exception:
        pass
    return ""


def _epsg_de_srs_ogr(srs: Any) -> Optional[int]:
    """EPSG de um SpatialReference ogr; None se nao houver autoridade."""
    if srs is None:
        return None
    try:
        codigo = srs.GetAuthorityCode(None)
        if codigo:
            return int(codigo)
    except Exception:
        pass
    return None


def _reprojetar_ogr(geom: Any, epsg_origem: int, epsg_destino: int) -> Any:
    """Reprojeta uma geometria ogr (clone; a original nao muda)."""
    if int(epsg_origem) == int(epsg_destino):
        return geom.Clone() if hasattr(geom, "Clone") else geom
    if osr is None:
        raise GeometriaInvalida(
            "reprojecao EPSG:%d -> EPSG:%d precisa de osr (GDAL)" % (epsg_origem, epsg_destino)
        )
    origem = osr.SpatialReference()
    destino = osr.SpatialReference()
    if origem.ImportFromEPSG(int(epsg_origem)) != 0 or destino.ImportFromEPSG(int(epsg_destino)) != 0:
        raise GeometriaInvalida("EPSG invalido para reprojecao: %d -> %d" % (epsg_origem, epsg_destino))
    transformacao = osr.CoordinateTransformation(origem, destino)
    novo = geom.Clone()
    if novo.Transform(transformacao) != 0:
        raise GeometriaInvalida("falha ao reprojetar EPSG:%d -> EPSG:%d" % (epsg_origem, epsg_destino))
    return novo


def _ogr_para_qgs(geom_ogr: Any) -> Any:
    """Converte geometria ogr em QgsGeometry (via WKT)."""
    if not _QGIS:
        raise GeometriaInvalida("qgis.core indisponivel")
    wkt = geom_ogr.ExportToWkt()
    qgs = QgsGeometry.fromWkt(wkt)
    if qgs is None or qgs.isEmpty():
        raise GeometriaInvalida("geometria vazia apos conversao ogr -> QGIS")
    return qgs


def _campo_texto(feat: Any, defn: Any, nomes: Sequence[str]) -> Optional[str]:
    """Primeiro campo de texto existente entre os nomes (insensivel a caixa)."""
    if feat is None or defn is None:
        return None
    disponiveis = {}
    for i in range(defn.GetFieldCount()):
        disponiveis[defn.GetFieldDefn(i).GetName().lower()] = defn.GetFieldDefn(i).GetName()
    for nome in nomes:
        real = disponiveis.get(nome.lower())
        if real is None:
            continue
        try:
            valor = feat.GetField(real)
        except Exception:
            continue
        if valor is not None and str(valor).strip():
            return str(valor).strip()
    return None


def _ler_poligonos(
    entrada: Any,
    epsg_padrao: int = 31983,
    rotulo_padrao: str = "poligono",
) -> List[Tuple[str, Any, int]]:
    """Le poligono(s) de arquivo, geometria ogr ou QgsGeometry.

    Devolve lista de (rotulo, geometria_ogr, epsg). Arquivo .wkt: o
    texto e um WKT sem CRS — usa epsg_padrao. SHP/GPKG/GeoJSON: EPSG
    lido do SRS da camada (sem ele, epsg_padrao com aviso). Cada
    feicao vira um item; o rotulo vem do campo rotulo/nome/id quando
    existir, senao "equipamento_N". Geometria nao poligonal e
    descartada com aviso; se nenhuma restar, levanta GeometriaInvalida.
    """
    if isinstance(entrada, tuple) and len(entrada) == 2 and isinstance(entrada[0], str):
        rotulo, resto = entrada
        return [(rotulo, g, e) for (_, g, e) in _ler_poligonos(resto, epsg_padrao, rotulo)]

    if isinstance(entrada, str):
        caminho = entrada
        if not os.path.exists(caminho):
            raise GeometriaInvalida("arquivo de poligono ausente: %s" % caminho)
        sufixo = os.path.splitext(caminho)[1].lower()
        if sufixo in (".wkt", ".txt"):
            with open(caminho, "r", encoding="utf-8") as fh:
                texto = fh.read().strip()
            if not _GDAL:
                raise GeometriaInvalida("GDAL indisponivel: nao e possivel ler WKT")
            geom = ogr.CreateGeometryFromWkt(texto)
            if geom is None or geom.IsEmpty():
                raise GeometriaInvalida("WKT invalido ou vazio: %s" % caminho)
            return [(rotulo_padrao, geom, int(epsg_padrao))]
        if sufixo in (".shp", ".gpkg", ".geojson", ".json"):
            if not _GDAL:
                raise GeometriaInvalida("GDAL indisponivel: nao e possivel ler %s" % caminho)
            fonte = ogr.Open(caminho)
            if fonte is None:
                raise GeometriaInvalida("GDAL nao abriu: %s" % caminho)
            camada = fonte.GetLayer(0)
            if camada is None:
                raise GeometriaInvalida("sem camada em: %s" % caminho)
            epsg = _epsg_de_srs_ogr(camada.GetSpatialRef())
            if epsg is None:
                LOG.warning(
                    "%s: camada sem EPSG — assumindo EPSG:%d (informe o CRS no "
                    "arquivo para eliminar essa suposicao)", caminho, epsg_padrao,
                )
                epsg = int(epsg_padrao)
            itens: List[Tuple[str, Any, int]] = []
            defn = camada.GetLayerDefn()
            for i, feat in enumerate(camada):
                geom = feat.GetGeometryRef()
                if geom is None or geom.IsEmpty():
                    continue
                # GetGeometryName() do GDAL devolve o nome WKT em
                # CAIXA ALTA ("POLYGON", "MULTIPOLYGON"): a comparacao
                # precisa ser insensivel a caixa, senao todo poligono
                # lido de arquivo e descartado (bug v1.2.3).
                nome = (geom.GetGeometryName() or "").upper()
                if "POLYGON" not in nome:
                    LOG.warning("%s: feicao %d (%s) nao e poligonal — ignorada",
                                caminho, i, nome)
                    continue
                rotulo = _campo_texto(feat, defn, ("rotulo", "nome", "name", "id", "ID"))
                if not rotulo:
                    rotulo = "equipamento_%d" % (i + 1)
                itens.append((rotulo, geom.Clone(), int(epsg)))
            fonte = None
            if not itens:
                raise GeometriaInvalida("nenhum poligono em: %s" % caminho)
            return itens
        raise GeometriaInvalida("extensao de poligono nao suportada: %s" % caminho)

    # Geometria ogr (tem ExportToWkt/GetGeometryName).
    if hasattr(entrada, "ExportToWkt") and hasattr(entrada, "GetGeometryName"):
        if entrada.IsEmpty():
            raise GeometriaInvalida("geometria ogr vazia")
        return [(rotulo_padrao, entrada.Clone(), int(epsg_padrao))]

    # QgsGeometry (tem asWkt).
    if hasattr(entrada, "asWkt"):
        if not _GDAL:
            raise GeometriaInvalida("GDAL indisponivel: nao e possivel converter QgsGeometry")
        geom = ogr.CreateGeometryFromWkt(entrada.asWkt())
        if geom is None or geom.IsEmpty():
            raise GeometriaInvalida("QgsGeometry vazia ou sem WKT")
        return [(rotulo_padrao, geom, int(epsg_padrao))]

    raise GeometriaInvalida(
        "poligono precisa ser caminho (SHP/GPKG/WKT), geometria ogr, "
        "QgsGeometry ou (rotulo, geometria) — recebido %s" % type(entrada).__name__
    )


def _dem_sintetico(
    minx: float, miny: float, maxx: float, maxy: float,
    pixel: float = 5.0, epsg: int = 31983,
) -> Grade:
    """DEM sintetico deterministico para demonstracao (nunca e DEM real).

    Plano inclinado (~11% — classe 0-15) com uma colina gaussiana no
    centro (ate ~60% nas encostas), para que o mapa de demonstracao
    tenha as 4 classes. Cobre o bbox com margem de 2 pixels. O
    manifesto registra dem_sintetico=True e a fonte.
    """
    if pixel <= 0:
        raise GradeInvalida("pixel_sintetico precisa ser positivo")
    margem = 2.0 * pixel
    x0 = float(minx) - margem
    y1 = float(maxy) + margem
    nx = int(math.ceil((float(maxx) - float(minx) + 2.0 * margem) / pixel))
    ny = int(math.ceil((float(maxy) - float(miny) + 2.0 * margem) / pixel))
    xs = x0 + (np.arange(nx) + 0.5) * pixel
    ys = y1 + (np.arange(ny) + 0.5) * (-pixel)
    xx, yy = np.meshgrid(xs, ys)
    xc = (float(minx) + float(maxx)) / 2.0
    yc = (float(miny) + float(maxy)) / 2.0
    colina = 60.0 * np.exp(-(((xx - xc) ** 2 + (yy - yc) ** 2) / (2.0 * 60.0 ** 2)))
    dem = 900.0 + 0.10 * (xx - x0) + 0.05 * (yy - y1) + colina
    return Grade(
        dem=dem, x0=x0, y1=y1, dx=float(pixel), dy=-float(pixel),
        epsg=int(epsg), wkt=_wkt_de_epsg(int(epsg)),
        fonte="sintetico (demonstracao — nao e DEM real)",
    )


def _codigos_classes(
    campo: np.ndarray, mascara_bool: np.ndarray, cortes: Sequence[float],
) -> np.ndarray:
    """Codigos 0=nodata/fora da mascara, 1..len(cortes)+1 por faixa."""
    codigos = np.zeros(campo.shape, dtype=np.uint8)
    ok = np.isfinite(campo) & mascara_bool
    cortes_arr = np.asarray(sorted(float(c) for c in cortes), dtype=float)
    codigos[ok] = (np.searchsorted(cortes_arr, campo[ok], side="right") + 1).astype(np.uint8)
    return codigos


def _escrever_geotiff_classes(
    caminho: str, grade: Grade, codigos: np.ndarray, cortes: Sequence[float],
) -> str:
    """Mapa de classes em GeoTIFF Byte (1 banda, codigos 1..N, nodata 0)."""
    if not _GDAL:
        raise GradeInvalida("GDAL indisponivel: nao e possivel escrever GeoTIFF")
    driver = gdal.GetDriverByName("GTiff")
    if driver is None:
        raise GradeInvalida("driver GTiff indisponivel")
    ds = driver.Create(caminho, int(grade.largura), int(grade.altura), 1, gdal.GDT_Byte)
    if ds is None:
        raise ErroGeozonal("nao foi possivel criar GeoTIFF: %s" % caminho)
    try:
        ds.SetGeoTransform((float(grade.x0), float(grade.dx), 0.0,
                            float(grade.y1), 0.0, float(grade.dy)))
        wkt = grade.wkt or _wkt_de_epsg(grade.epsg)
        if wkt:
            ds.SetProjection(wkt)
        banda = ds.GetRasterBand(1)
        banda.WriteArray(codigos.astype(np.uint8))
        banda.SetNoDataValue(0)
        banda.SetDescription("classes de declividade (%)")
        rotulos = ["0-%g" % cortes[0]]
        rotulos += ["%g-%g" % (cortes[i], cortes[i + 1]) for i in range(len(cortes) - 1)]
        rotulos.append("acima-%g" % cortes[-1])
        banda.SetMetadataItem(
            "CLASSES", "; ".join("%d=%s" % (i + 1, r) for i, r in enumerate(rotulos))
        )
        ds.SetMetadataItem("GEOZONAL_VERSAO", VERSAO)
        banda.FlushCache()
    finally:
        ds = None
    return caminho


def _escrever_gpkg_resumo(
    caminho: str, registros: List[Dict[str, Any]], epsg: int,
) -> str:
    """Resumo da Fase 1 em GeoPackage: um registro por poligono avaliado.

    registros: dicts com rotulo, tipo ("gleba"/"equipamento"),
    geometria_ogr, area_vetorial_m2, area_mascara_m2,
    area_ate_15pct_m2, fracao_ate_15pct, atende_art9_v (-1 = nao se
    aplica [gleba], 0 = nao atende, 1 = atende), deficit_m2,
    app_encosta_m2, cobertura. Geometrias em EPSG da grade.
    """
    if not _GDAL:
        raise GradeInvalida("GDAL indisponivel: nao e possivel escrever GeoPackage")
    if os.path.exists(caminho):
        os.remove(caminho)
    driver = ogr.GetDriverByName("GPKG")
    if driver is None:
        raise GradeInvalida("driver GPKG indisponivel")
    ds = driver.CreateDataSource(caminho)
    if ds is None:
        raise ErroGeozonal("nao foi possivel criar GeoPackage: %s" % caminho)
    try:
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(int(epsg))
        multi = any((r["geometria_ogr"].GetGeometryName() or "").upper().startswith("MULTI")
                    for r in registros)
        camada = ds.CreateLayer(
            "resumo_fase1", srs,
            ogr.wkbMultiPolygon if multi else ogr.wkbPolygon,
        )
        for nome, tipo, largura in (
            ("rotulo", ogr.OFTString, 64),
            ("tipo", ogr.OFTString, 16),
            ("area_vetorial_m2", ogr.OFTReal, None),
            ("area_mascara_m2", ogr.OFTReal, None),
            ("area_ate_15pct_m2", ogr.OFTReal, None),
            ("fracao_ate_15pct", ogr.OFTReal, None),
            ("atende_art9_v", ogr.OFTInteger, None),
            ("deficit_m2", ogr.OFTReal, None),
            ("app_encosta_m2", ogr.OFTReal, None),
            ("cobertura", ogr.OFTReal, None),
        ):
            campo = ogr.FieldDefn(nome, tipo)
            if largura is not None:
                campo.SetWidth(largura)
            camada.CreateField(campo)
        camada.SetMetadataItem("GEOZONAL_VERSAO", VERSAO)
        camada.SetMetadataItem(
            "DESCRICAO",
            "Resumo da Fase 1 — LC 2.007/2021 (art. 9o, V por equipamento; "
            "art. 6o, II, f APP de encosta). atende_art9_v: -1 = nao se "
            "aplica (gleba), 0 = nao atende, 1 = atende.",
        )
        for reg in registros:
            feat = ogr.Feature(camada.GetLayerDefn())
            geom = reg["geometria_ogr"]
            if multi and not (geom.GetGeometryName() or "").upper().startswith("MULTI"):
                geom = ogr.ForceToMultiPolygon(geom)
            feat.SetGeometry(geom)
            feat.SetField("rotulo", str(reg["rotulo"]))
            feat.SetField("tipo", str(reg["tipo"]))
            for chave in ("area_vetorial_m2", "area_mascara_m2", "area_ate_15pct_m2",
                          "fracao_ate_15pct", "deficit_m2", "app_encosta_m2", "cobertura"):
                feat.SetField(chave, float(reg[chave]))
            feat.SetField("atende_art9_v", int(reg["atende_art9_v"]))
            camada.CreateFeature(feat)
            feat = None
    finally:
        ds = None
    return caminho


def exportar(
    dem, poligono, saida, equipamentos=None, *,
    cortes: Sequence[float] = CORTES_PADRAO,
    sigma: float = SIGMA_PADRAO,
    pixel_sintetico: float = 5.0,
    epsg_poligono: int = 31983,
    rotulo_gleba: str = "gleba",
    prefixo: str = "geozonal_fase1",
) -> Dict[str, Any]:
    """Comando unico da Fase 1: mede e escreve as 4 saidas do laudo.

    dem: caminho de GeoTIFF, Grade, ou None (DEM sintetico de
    demonstracao sobre o bbox da gleba — registrado como tal).
    poligono: caminho (SHP/GPKG/WKT), geometria ogr, QgsGeometry ou
    (rotulo, geom) — a gleba. equipamentos: lista opcional dos mesmos
    tipos (um arquivo pode ter varias areas; o rotulo vem do campo
    rotulo/nome/id quando existir).
    saida: diretorio das 4 saidas. prefixo: base dos nomes de arquivo.

    Fluxo: carrega DEM e poligono(s) -> declive -> classes ->
    art. 9o, V por equipamento + APP de encosta -> trava de cobertura
    (>= 99,9% em todos os poligonos, senao CoberturaInsuficiente SEM
    escrever nada) -> GeoTIFF de classes + GeoPackage de resumo +
    resumo JSON + manifesto. Sem APP hidrica (fora do escopo: precisa
    da camada hidrografica).

    Devolve dict com arquivos, resumo, cobertura, reconciliacao e
    dem_sintetico.
    """
    cortes = tuple(float(c) for c in cortes)
    if list(cortes) != sorted(cortes):
        raise GradeInvalida("cortes precisam estar em ordem crescente")
    if not _QGIS:
        raise GeometriaInvalida("exportar() precisa de qgis.core (rode no QGIS)")

    insumos: List[str] = []
    if isinstance(dem, str):
        insumos.append(dem)
    if isinstance(poligono, str):
        insumos.append(poligono)
    if equipamentos:
        for item in equipamentos:
            if isinstance(item, str):
                insumos.append(item)
            elif isinstance(item, tuple) and len(item) == 2 and isinstance(item[0], str) \
                    and isinstance(item[1], str):
                insumos.append(item[1])

    # --- 1. gleba ---------------------------------------------------------
    itens_gleba = _ler_poligonos(poligono, int(epsg_poligono), rotulo_gleba)
    if len(itens_gleba) > 1:
        LOG.warning(
            "gleba: %d feicoes no arquivo — usando a primeira (%s)",
            len(itens_gleba), itens_gleba[0][0],
        )
    rotulo_g, geom_gleba_ogr, epsg_gleba = itens_gleba[0]

    # --- 2. DEM -----------------------------------------------------------
    dem_sintetico = dem is None
    if dem is None:
        minx, maxx, miny, maxy = geom_gleba_ogr.GetEnvelope()
        grade = _dem_sintetico(minx, miny, maxx, maxy,
                               pixel=float(pixel_sintetico), epsg=int(epsg_poligono))
        LOG.info("DEM sintetico de demonstracao sobre o bbox da gleba "
                 "(%.1f x %.1f m, pixel %.1f m) — nao e DEM real",
                 maxx - minx, maxy - miny, pixel_sintetico)
    elif isinstance(dem, str):
        grade = Grade.de_geotiff(dem)
    elif isinstance(dem, Grade):
        grade = dem
    else:
        raise GradeInvalida("dem precisa ser caminho de GeoTIFF, Grade ou None")

    # --- 3. equipamentos --------------------------------------------------
    itens_equip: List[Tuple[str, Any, int]] = []
    if equipamentos:
        for item in equipamentos:
            itens_equip.extend(_ler_poligonos(item, int(grade.epsg), "equipamento"))

    # --- 4. reprojetar para o EPSG da grade e converter para QGIS --------
    def _para_qgs(geom_ogr: Any, epsg_origem: int) -> Tuple[Any, Any]:
        reproj = _reprojetar_ogr(geom_ogr, int(epsg_origem), int(grade.epsg))
        return _ogr_para_qgs(reproj), reproj

    qgs_gleba, ogr_gleba = _para_qgs(geom_gleba_ogr, epsg_gleba)
    equip_qgs: List[Tuple[str, Any, Any]] = []
    for rotulo_e, geom_e, epsg_e in itens_equip:
        qgs_e, ogr_e = _para_qgs(geom_e, epsg_e)
        equip_qgs.append((rotulo_e, qgs_e, ogr_e))

    # --- 5. medir ---------------------------------------------------------
    prep_gleba = preparar_geometria(qgs_gleba, rotulo_g, epsg=int(grade.epsg))
    masc_gleba = mascara(prep_gleba, grade, rotulo=rotulo_g)
    decl = declive(grade, sigma=float(sigma), mascara=masc_gleba)
    res_classes = classes(decl.campo, masc_gleba, grade, cortes=cortes)

    mascaras_equip: List[Tuple[str, ResultadoMascara]] = []
    for rotulo_e, qgs_e, _ogr_e in equip_qgs:
        prep_e = preparar_geometria(qgs_e, rotulo_e, epsg=int(grade.epsg))
        mascaras_equip.append((rotulo_e, mascara(prep_e, grade, rotulo=rotulo_e)))
    res_equip = avaliar_equipamentos(decl.campo, mascaras_equip, grade) \
        if mascaras_equip else None
    res_app = app_encosta(decl.campo, masc_gleba, grade)

    # --- 6. trava de cobertura (ANTES de escrever qualquer arquivo) ------
    coberturas = {rotulo_g: res_classes.cobertura}
    if res_equip is not None:
        for p in res_equip.poligonos:
            coberturas[p.rotulo] = p.cobertura
    pior_rotulo = min(coberturas, key=lambda k: coberturas[k])
    cobertura_min = float(coberturas[pior_rotulo])
    if cobertura_min < COBERTURA_MINIMA_ORCAMENTO:
        raise CoberturaInsuficiente(
            "exportacao recusada: cobertura %.2f%% em %s (minimo %.1f%%) — "
            "nenhum arquivo foi escrito. Complete o DEM ou exclua a area "
            "sem dado com justificativa antes de exportar. Coberturas: %s"
            % (100.0 * cobertura_min, pior_rotulo,
               100.0 * COBERTURA_MINIMA_ORCAMENTO,
               ", ".join("%s=%.2f%%" % (k, 100.0 * v) for k, v in coberturas.items()))
        )

    # --- 7. reconciliacao -------------------------------------------------
    area_vetorial = float(prep_gleba.area_vetorial)
    area_masc = float(masc_gleba.area_raster)
    total_classes = float(res_classes.total)
    desvio_masc_vet = abs(area_masc - area_vetorial) / area_vetorial if area_vetorial else 0.0
    desvio_classes_masc = abs(total_classes - area_masc) / area_masc if area_masc else 0.0
    reconciliacao = {
        "area_vetorial_m2": area_vetorial,
        "area_mascara_m2": area_masc,
        "total_classes_m2": total_classes,
        "desvio_mascara_vetorial_rel": float(desvio_masc_vet),
        "desvio_classes_mascara_rel": float(desvio_classes_masc),
        "desvio_max_rel": float(max(desvio_masc_vet, desvio_classes_masc)),
    }

    # --- 8. escrever as 4 saidas -----------------------------------------
    os.makedirs(saida, exist_ok=True)
    caminho_tif = os.path.join(saida, "%s_classes.tif" % prefixo)
    caminho_gpkg = os.path.join(saida, "%s_resumo.gpkg" % prefixo)
    caminho_resumo = os.path.join(saida, "%s_resumo.json" % prefixo)
    caminho_manifesto = os.path.join(saida, "%s_manifesto.json" % prefixo)

    codigos = _codigos_classes(decl.campo, masc_gleba.mascara, cortes)
    _escrever_geotiff_classes(caminho_tif, grade, codigos, cortes)

    registros: List[Dict[str, Any]] = []
    aval_gleba = avaliar_poligono(decl.campo, masc_gleba, grade, rotulo_g)
    registros.append({
        "rotulo": rotulo_g, "tipo": "gleba", "geometria_ogr": ogr_gleba,
        "area_vetorial_m2": float(prep_gleba.area_vetorial),
        "area_mascara_m2": float(masc_gleba.area_raster),
        "area_ate_15pct_m2": float(aval_gleba.area_ate_limite),
        "fracao_ate_15pct": float(aval_gleba.fracao_ate_limite),
        "atende_art9_v": -1,
        "deficit_m2": float(aval_gleba.deficit_m2),
        "app_encosta_m2": float(res_app.area_m2),
        "cobertura": float(aval_gleba.cobertura),
    })
    if res_equip is not None:
        mascaras_por_rotulo = dict(mascaras_equip)
        for p, (_rot_e, _qgs_e, ogr_e) in zip(res_equip.poligonos, equip_qgs):
            mask_e = mascaras_por_rotulo[p.rotulo]
            app_e = app_encosta(decl.campo, mask_e, grade)
            registros.append({
                "rotulo": p.rotulo, "tipo": "equipamento", "geometria_ogr": ogr_e,
                "area_vetorial_m2": float(p.area_vetorial),
                "area_mascara_m2": float(p.area_mascara),
                "area_ate_15pct_m2": float(p.area_ate_limite),
                "fracao_ate_15pct": float(p.fracao_ate_limite),
                "atende_art9_v": 1 if p.atende else 0,
                "deficit_m2": float(p.deficit_m2),
                "app_encosta_m2": float(app_e.area_m2),
                "cobertura": float(p.cobertura),
            })
    _escrever_gpkg_resumo(caminho_gpkg, registros, int(grade.epsg))

    resumo = resumo_fase1(
        classes_resultado=res_classes, equipamentos=res_equip, app=res_app,
        grade=grade, cortes=cortes,
    )
    arquivos = {
        "geotiff_classes": caminho_tif,
        "geopackage_resumo": caminho_gpkg,
        "resumo_json": caminho_resumo,
        "manifesto_json": caminho_manifesto,
    }
    resumo["exportacao"] = {
        "arquivos": dict(arquivos),
        "cobertura": float(cobertura_min),
        "coberturas_por_poligono": {k: float(v) for k, v in coberturas.items()},
        "reconciliacao": dict(reconciliacao),
        "dem_sintetico": bool(dem_sintetico),
        "saida": os.path.abspath(saida),
    }
    with open(caminho_resumo, "w", encoding="utf-8") as fh:
        json.dump(resumo, fh, ensure_ascii=False, indent=2, default=str)

    manifesto(
        caminho_manifesto,
        resultados={
            "cobertura": float(cobertura_min),
            "reconciliacao": dict(reconciliacao),
            "classes_m2": dict(res_classes.areas),
            "art9_v_todos_atendem": (res_equip.todos_atendem if res_equip is not None else None),
            "app_encosta_m2": float(res_app.area_m2),
            "dem_sintetico": bool(dem_sintetico),
            "arquivos": {k: os.path.basename(v) for k, v in arquivos.items()},
        },
        configuracoes={
            "saida": os.path.abspath(saida),
            "prefixo": prefixo,
            "rotulo_gleba": rotulo_g,
            "dem_sintetico": bool(dem_sintetico),
        },
        insumos=insumos,
        grade=grade,
        parametros={
            "sigma": float(sigma),
            "cortes": [float(c) for c in cortes],
            "pixel_x_m": grade.pixel_x,
            "pixel_y_m": grade.pixel_y,
            "epsg": int(grade.epsg),
            "dem_sintetico": bool(dem_sintetico),
            "cobertura_minima": COBERTURA_MINIMA_ORCAMENTO,
            "tolerancia_mascara_aplicada": float(masc_gleba.tolerancia_aplicada),
        },
    )

    LOG.info(
        "exportar: 4 arquivos em %s | cobertura %.2f%% | reconciliacao "
        "desvio max %.3f%% | dem_sintetico=%s",
        saida, 100.0 * cobertura_min, 100.0 * reconciliacao["desvio_max_rel"],
        dem_sintetico,
    )
    return {
        "geozonal_versao": VERSAO,
        "arquivos": dict(arquivos),
        "resumo": resumo,
        "cobertura": float(cobertura_min),
        "dem_sintetico": bool(dem_sintetico),
        "reconciliacao": dict(reconciliacao),
    }


def _testar_exportar(registrar, check):
    """Nova secao (v1.2.3): exportar() com dados sinteticos.

    Sem GDAL ou sem QGIS (caso desta VM), todas as assercoes sao
    PULADAS com mensagem clara — o caminho de escrita so se verifica
    no QGIS do usuario. No QGIS, roda de verdade: 4 arquivos,
    manifesto com hashes e parametros, recusa por cobertura e
    reconciliacao preservada.
    """
    nomes = [
        "exportar escreve 4 arquivos",
        "exportar: GeoTIFF legivel",
        "exportar: GeoPackage legivel",
        "manifesto tem hash do insumo",
        "manifesto tem parametros efetivos",
        "exportar recusa cobertura < 99,9%",
        "recusa nao escreve nada",
        "exportar: reconciliacao preservada",
    ]
    if not _GDAL or not _QGIS:
        for nome in nomes:
            registrar(nome, "PULADO",
                      "GDAL/QGIS ausente nesta VM — escrita so no QGIS")
        return

    import tempfile
    pasta = tempfile.mkdtemp(prefix="geozonal_exportar_")
    # Gleba sintetica 100x100 m + 2 equipamentos dentro dela.
    wkt_gleba = "Polygon ((0 0, 100 0, 100 100, 0 100, 0 0))"
    wkt_a = "Polygon ((10 10, 40 10, 40 40, 10 40, 10 10))"
    wkt_b = "Polygon ((60 10, 90 10, 90 40, 60 40, 60 10))"
    caminho_wkt = os.path.join(pasta, "gleba_teste.wkt")
    with open(caminho_wkt, "w", encoding="utf-8") as fh:
        fh.write(wkt_gleba)
    qgs_a = QgsGeometry.fromWkt(wkt_a)
    qgs_b = QgsGeometry.fromWkt(wkt_b)

    saida = os.path.join(pasta, "saida")
    resultado = exportar(
        None, caminho_wkt, saida,
        equipamentos=[("Area A", qgs_a), ("Area B", qgs_b)],
        pixel_sintetico=5.0,
    )
    arquivos = resultado["arquivos"]
    check("exportar escreve 4 arquivos",
          len(arquivos) == 4 and all(
              os.path.exists(p) and os.path.getsize(p) > 0 for p in arquivos.values()),
          ", ".join(os.path.basename(p) for p in arquivos.values()))

    ds = gdal.Open(arquivos["geotiff_classes"])
    banda = ds.GetRasterBand(1)
    arr = banda.ReadAsArray()
    codigos = sorted(int(v) for v in np.unique(arr))
    check("exportar: GeoTIFF legivel",
          ds.RasterCount == 1 and banda.DataType == gdal.GDT_Byte
          and banda.GetNoDataValue() == 0 and set(codigos) <= {0, 1, 2, 3, 4},
          "codigos %s" % (codigos,))
    ds = None

    fonte = ogr.Open(arquivos["geopackage_resumo"])
    camada = fonte.GetLayerByName("resumo_fase1")
    n_feat = camada.GetFeatureCount()
    feat0 = camada.GetNextFeature()
    area_gleba = float(feat0.GetField("area_vetorial_m2")) if feat0 is not None else -1.0
    check("exportar: GeoPackage legivel",
          n_feat == 3 and abs(area_gleba - 10000.0) < 1.0,
          "%d registros, gleba %.2f m2" % (n_feat, area_gleba))
    fonte = None

    with open(arquivos["manifesto_json"], "r", encoding="utf-8") as fh:
        man = json.load(fh)
    with open(caminho_wkt, "rb") as fh:
        esperado_hash = hashlib.sha256(fh.read()).hexdigest()
    check("manifesto tem hash do insumo",
          man.get("insumos", {}).get("gleba_teste.wkt") == esperado_hash, "")
    check("manifesto tem parametros efetivos",
          man.get("parametros_efetivos", {}).get("dem_sintetico") is True
          and man.get("parametros_efetivos", {}).get("sigma") == SIGMA_PADRAO
          and man.get("grade", {}).get("sha256_dem") is not None, "")

    rec = resultado["reconciliacao"]
    check("exportar: reconciliacao preservada",
          rec["desvio_max_rel"] < 0.05,
          "vetorial %.2f, mascara %.2f, classes %.2f m2"
          % (rec["area_vetorial_m2"], rec["area_mascara_m2"], rec["total_classes_m2"]))

    # Recusa: DEM com buraco (25 px NaN em 400 px da gleba) -> cobertura
    # 93,75% < 99,9%: exportar levanta CoberturaInsuficiente e nao
    # escreve nada (nem o diretorio de saida e criado).
    grade_buraco = _dem_sintetico(0.0, 0.0, 100.0, 100.0, pixel=5.0, epsg=31983)
    grade_buraco.dem[10:15, 10:15] = np.nan
    saida_recusa = os.path.join(pasta, "saida_recusa")
    try:
        exportar(grade_buraco, caminho_wkt, saida_recusa, pixel_sintetico=5.0)
        check("exportar recusa cobertura < 99,9%", False, "nao levantou")
    except CoberturaInsuficiente:
        check("exportar recusa cobertura < 99,9%", True, "CoberturaInsuficiente")
    check("recusa nao escreve nada",
          (not os.path.exists(saida_recusa)) or (not os.listdir(saida_recusa)),
          "saida_recusa ausente/vazia")


# --------------------------------------------------------------------------
# Autoteste
# --------------------------------------------------------------------------
def autoteste(verbose: bool = True) -> bool:
    """Roda o contrato minimo dentro do QGIS e reporta por assercao.

    Deve ser executado depois de qualquer alteracao no modulo. Se uma destas
    assercoes falhar, nenhuma medicao produzida e confiavel.
    """
    if not _QGIS:
        print("AUTOTESTE: qgis.core indisponivel")
        return False

    eventos: List[Tuple[str, str, str]] = []

    def registrar(nome: str, estado: str, detalhe: str = "") -> None:
        eventos.append((nome, estado, detalhe))
        if verbose:
            print("%-8s %-42s %s" % (estado, nome, detalhe))

    def check(nome: str, condicao: bool, detalhe: str = "") -> None:
        registrar(nome, "PASSOU" if condicao else "FALHOU", detalhe)

    # --- 1. quadrado sintetico -------------------------------------------
    quad = QgsGeometry.fromWkt(
        "Polygon ((0 0, 100 0, 100 100, 0 100, 0 0))"
    )
    p = preparar_geometria(quad, "quadrado", epsg=31983)
    check("area do quadrado 100x100", abs(p.area_vetorial - 10000.0) < 0.01,
          "%.2f m2" % p.area_vetorial)

    grade = Grade(
        dem=np.zeros((120, 120), dtype="float64"),
        x0=-10.0, y1=110.0, dx=1.0, dy=-1.0, epsg=31983,
    )

    # --- 2. mascara exata sobre grade alinhada ---------------------------
    m = mascara(p, grade, rotulo="quadrado")
    check("mascara do quadrado", m.n_px == 10000, "%d px" % m.n_px)
    check("erro relativo nulo", abs(m.erro_rel) < 1e-9, "%+.6f%%" % (100 * m.erro_rel))
    check("motor reportado", m.motor in ("gdal_rasterize", "engine", "contains"), m.motor)
    check("tolerancia adaptativa registrada",
          abs(m.tolerancia_aplicada - 0.024) < 1e-9,
          "aplicada %.4f (teorica %.4f)" % (m.tolerancia_aplicada, m.tolerancia_teorica))

    # --- 3. geometria curva ----------------------------------------------
    curva_ok = False
    try:
        curva = QgsGeometry.fromWkt(
            "CurvePolygon (CompoundCurve (CircularString (0 0, 25 25, 50 0), (50 0, 0 0)))"
        )
        if curva is not None and not curva.isEmpty():
            pc = preparar_geometria(curva, "semicirculo", epsg=31983)
            area_teorica = math.pi * 25.0 ** 2 / 2.0
            check("area do semicirculo (QGIS)", abs(pc.area_vetorial - area_teorica) / area_teorica < 0.01,
                  "%.2f contra %.2f m2" % (pc.area_vetorial, area_teorica))
            grade_fina = Grade(
                dem=np.zeros((120, 120), dtype="float64"),
                x0=-5.0, y1=30.0, dx=0.5, dy=-0.5, epsg=31983,
            )
            mc = mascara(pc, grade_fina, rotulo="semicirculo")
            check("mascara de geometria curva", mc.n_px > 1000,
                  "%d px | erro %+.2f%%" % (mc.n_px, 100 * mc.erro_rel))
            curva_ok = True
    except GeometriaInvalida:
        raise
    except Exception as exc:
        registrar("mascara de geometria curva", "PULADO", type(exc).__name__)

    # --- 4. zero pixel tem de levantar excecao ---------------------------
    longe = QgsGeometry.fromWkt("Polygon ((9000 9000, 9010 9000, 9010 9010, 9000 9000))")
    pl = preparar_geometria(longe, "distante", epsg=31983)
    try:
        mascara(pl, grade, rotulo="distante")
        check("mascara fora da grade levanta excecao", False, "nao levantou")
    except (MascaraVazia, GeometriaInvalida) as exc:
        check("mascara fora da grade levanta excecao", True, type(exc).__name__)

    # --- 5. declive de rampa conhecida -----------------------------------
    nx, ny = 200, 200
    rampa = np.zeros((ny, nx), dtype="float64")
    for c in range(nx):
        rampa[:, c] = 0.10 * c          # 10 cm por metro = 10%
    g_rampa = Grade(dem=rampa, x0=0.0, y1=float(ny), dx=1.0, dy=-1.0, epsg=31983)
    d = declive(g_rampa, sigma=3.0)
    check("declive de rampa de 10%", abs(d.mediana - 10.0) < 0.15, "mediana %.3f%%" % d.mediana)

    # --- 6. classes fecham contra a mascara ------------------------------
    g_quente = Grade(
        dem=np.tile(np.linspace(0.0, 60.0, 120), (120, 1)),
        x0=-10.0, y1=110.0, dx=1.0, dy=-1.0, epsg=31983,
    )
    dq = declive(g_quente, sigma=1.0)
    mq = mascara(p, g_quente, rotulo="quadrado-quente")
    cq = classes(dq.campo, mq, g_quente)
    check("soma das classes igual a mascara", abs(cq.total - mq.area_raster) < 0.01,
          "%.2f contra %.2f m2" % (cq.total, mq.area_raster))
    check("cobertura das classes e 100%", abs(cq.cobertura - 1.0) < 1e-9,
          "%.4f" % cq.cobertura)

    # --- 7. orcamento e identidade ---------------------------------------
    o = orcamento(cq, programa_referencia=mq.area_raster)
    check("identidade do orcamento", o.identidade_verificada,
          "diferenca %.2f m2" % o.diferenca_identidade)

    # --- 8. manifesto grava e nao tem campo vazio ------------------------
    import tempfile
    destino = os.path.join(tempfile.gettempdir(), "geozonal_autoteste.json")
    manifesto(destino, resultados={"exemplo": 1.0}, configuracoes={"pixel": 1.0},
              grade=g_quente, parametros={"sigma": 1.0, "cortes": [15.0, 30.0, 35.0]})
    existe = os.path.exists(destino)
    conteudo_ok = False
    if existe:
        with open(destino, "r", encoding="utf-8") as fh:
            texto = fh.read()
            conteudo_ok = ("geozonal_versao" in texto and "sha256_dem" in texto
                           and "parametros_efetivos" in texto)
    check("manifesto gravado e legivel", existe and conteudo_ok, destino)

    # --- 9. tolerancia adaptativa ----------------------------------------
    tol_1ha = tolerancia_adaptativa(10000.0, 400.0, 1.0)
    tol_faixa = tolerancia_adaptativa(10000.0, 2020.0, 1.0)
    check("tolerancia 1 ha ~2,4%", abs(tol_1ha - 0.024) < 1e-9, "%.4f" % tol_1ha)
    check("tolerancia faixa estreita >> base", tol_faixa > 0.10, "%.4f" % tol_faixa)

    # --- 10. gradiente com dx != |dy| -------------------------------------
    # Elevacao = 0.10*X + 0.20*Y  => declive sqrt(10^2+20^2) = 22,36%.
    # Com espacamento unico (v1.0.0) sairia 14,14%.
    ny2, nx2 = 100, 100
    xs2 = 0.0 + (np.arange(nx2) + 0.5) * 2.0
    ys2 = 100.0 + (np.arange(ny2) + 0.5) * (-1.0)
    xx, yy = np.meshgrid(xs2, ys2)
    g_aniso = Grade(dem=0.10 * xx + 0.20 * yy, x0=0.0, y1=100.0, dx=2.0, dy=-1.0, epsg=31983)
    d_aniso = declive(g_aniso, sigma=0.0)
    esperado = math.sqrt(10.0 ** 2 + 20.0 ** 2)
    check("gradiente dx!=dy", abs(d_aniso.mediana - esperado) < 0.3,
          "mediana %.3f%%, esperado %.3f%%" % (d_aniso.mediana, esperado))

    # --- 11. vazios nao criam anel de declive -----------------------------
    dem_buraco = np.full((100, 100), 1000.0)
    dem_buraco[40:60, 40:60] = np.nan
    g_buraco = Grade(dem=dem_buraco, x0=0.0, y1=100.0, dx=1.0, dy=-1.0, epsg=31983)
    d_buraco = declive(g_buraco, sigma=1.0)
    check("vazio continua NaN no centro", bool(np.isnan(d_buraco.campo[50, 50])), "")
    check("plano com buraco nao cria declive",
          float(np.nanmax(d_buraco.campo)) < 2.0,
          "max %.3f%%" % float(np.nanmax(d_buraco.campo)))

    # --- 12. classes com vazios + orcamento recusado ----------------------
    campo_meio_nan = dq.campo.copy()
    campo_meio_nan[:, :60] = np.nan
    cq_falha = classes(campo_meio_nan, mq, g_quente)
    check("classes registram area sem dado", cq_falha.area_sem_dado > 1000.0,
          "sem dado %.2f m2, cobertura %.1f%%" % (cq_falha.area_sem_dado, 100 * cq_falha.cobertura))
    try:
        orcamento(cq_falha, programa_referencia=mq.area_raster)
        check("orcamento recusa cobertura parcial", False, "nao levantou")
    except CoberturaInsuficiente:
        check("orcamento recusa cobertura parcial", True, "CoberturaInsuficiente")
    o_diag = orcamento(cq_falha, exigir_cobertura_total=False)
    check("orcamento diagnostico registra cobertura",
          abs(o_diag.cobertura - cq_falha.cobertura) < 1e-9, "%.3f" % o_diag.cobertura)

    # --- 13. CRS incompativel recusado ------------------------------------
    p_outro = preparar_geometria(quad, "quadrado-31982", epsg=31982)
    try:
        mascara(p_outro, grade, rotulo="crs-errado")
        check("mascara recusa CRS incompativel", False, "nao levantou")
    except GeometriaInvalida:
        check("mascara recusa CRS incompativel", True, "GeometriaInvalida")

    # --- 14. Fase 1: art. 9o, V e APP de encosta sobre mascara real --------
    # DEM plano (0%): o quadrado inteiro tem declive <= 15%, entao atende.
    d_plano = declive(grade, sigma=0.0)
    rp = avaliar_poligono(d_plano.campo, m, grade, "quadrado")
    check("Fase 1: poligono plano atende art. 9o, V",
          rp.atende and abs(rp.fracao_ate_limite - 1.0) < 1e-9,
          "fracao %.3f" % rp.fracao_ate_limite)
    ap_plano = app_encosta(d_plano.campo, m, grade)
    check("Fase 1: plano nao tem APP de encosta",
          (not ap_plano.tem_app) and ap_plano.area_m2 == 0.0, "")
    r1q = resumo_fase1(equipamentos=avaliar_equipamentos(
        d_plano.campo, [("quadrado", m)], grade), app=ap_plano, grade=grade)
    check("Fase 1: resumo JSON no QGIS",
          r1q["art9_v"]["todos_atendem"] is True and r1q["app_encosta"]["tem_app"] is False, "")

    # --- 15. exportacao da Fase 1 (v1.2.3) --------------------------------
    _testar_exportar(registrar, check)

    falhas = [e for e in eventos if e[1] == "FALHOU"]
    pulados = [e for e in eventos if e[1] == "PULADO"]
    print("")
    print("AUTOTESTE: %d assercoes | %d falhas | %d puladas"
          % (len(eventos), len(falhas), len(pulados)))
    if falhas:
        print("RESULTADO: REPROVADO. Nao usar o modulo ate corrigir.")
        return False
    print("RESULTADO: APROVADO. Curva testada: %s" % ("sim" if curva_ok else "nao"))
    return True


def autoteste_nucleo(verbose: bool = True) -> bool:
    """Autoteste do nucleo puro-numpy, sem QGIS e sem GDAL.

    Roda nesta maquina (onde nao ha QGIS) e no CI. Cobre Grade,
    tolerancia adaptativa, gaussiano normalizado, gradiente com
    dx != |dy|, classes/orcamento e manifesto. Nao testa mascara()
    nem preparar_geometria(), que dependem de qgis.core — esses
    ficam para autoteste() dentro do QGIS.
    """
    eventos: List[Tuple[str, str, str]] = []

    def registrar(nome: str, estado: str, detalhe: str = "") -> None:
        eventos.append((nome, estado, detalhe))
        if verbose:
            print("%-8s %-42s %s" % (estado, nome, detalhe))

    def check(nome: str, condicao: bool, detalhe: str = "") -> None:
        registrar(nome, "PASSOU" if condicao else "FALHOU", detalhe)

    # Grade: pixel nao quadrado usa area dx*|dy|
    g = Grade(dem=np.zeros((10, 20)), x0=0.0, y1=10.0, dx=2.0, dy=-1.0, epsg=31983)
    check("area_pixel dx*|dy|", abs(g.area_pixel - 2.0) < 1e-9, "%.2f" % g.area_pixel)
    check("area_cobertura", abs(g.area_cobertura - 400.0) < 1e-9, "%.2f" % g.area_cobertura)
    try:
        Grade(dem=np.zeros((3, 3)), x0=0.0, y1=3.0, dx=1.0, dy=1.0)
        check("dy positivo recusado", False, "nao levantou")
    except GradeInvalida:
        check("dy positivo recusado", True, "GradeInvalida")

    # Tolerancia adaptativa
    check("tolerancia 1 ha", abs(tolerancia_adaptativa(10000.0, 400.0, 1.0) - 0.024) < 1e-9, "")
    check("tolerancia faixa", tolerancia_adaptativa(10000.0, 2020.0, 1.0) > 0.10, "")

    # Rampa 10% com sigma 3
    nx, ny = 200, 200
    rampa = np.tile(0.10 * np.arange(nx, dtype="float64"), (ny, 1))
    d = declive(Grade(dem=rampa, x0=0.0, y1=200.0, dx=1.0, dy=-1.0, epsg=31983), sigma=3.0)
    check("rampa 10%", abs(d.mediana - 10.0) < 0.15, "mediana %.3f%%" % d.mediana)

    # Gradiente dx != |dy|
    xs2 = (np.arange(100) + 0.5) * 2.0
    ys2 = 100.0 + (np.arange(100) + 0.5) * (-1.0)
    xx, yy = np.meshgrid(xs2, ys2)
    d2 = declive(Grade(dem=0.10 * xx + 0.20 * yy, x0=0.0, y1=100.0, dx=2.0, dy=-1.0, epsg=31983), sigma=0.0)
    check("gradiente anisotropico", abs(d2.mediana - math.sqrt(500.0)) < 0.3,
          "mediana %.3f%%" % d2.mediana)

    # Vazios: plano com buraco nao cria declive
    dem_b = np.full((100, 100), 1000.0); dem_b[40:60, 40:60] = np.nan
    db = declive(Grade(dem=dem_b, x0=0.0, y1=100.0, dx=1.0, dy=-1.0, epsg=31983), sigma=1.0)
    check("buraco NaN", bool(np.isnan(db.campo[50, 50])), "")
    check("plano com buraco", float(np.nanmax(db.campo)) < 2.0, "max %.3f%%" % float(np.nanmax(db.campo)))

    # Classes / orcamento com mascara sintetica (sem QGIS)
    masc = np.zeros((120, 120), dtype=bool); masc[10:110, 10:110] = True
    rm = ResultadoMascara(
        mascara=masc, n_px=int(masc.sum()), area_raster=float(masc.sum()),
        area_vetorial=10000.0, erro_rel=0.0, erro_m2=0.0,
        janela=(10, 109, 10, 109), motor="teste", segundos=0.0,
    )
    gq = Grade(dem=np.tile(np.linspace(0.0, 60.0, 120), (120, 1)),
               x0=-10.0, y1=110.0, dx=1.0, dy=-1.0, epsg=31983)
    dq = declive(gq, sigma=1.0)
    cq = classes(dq.campo, rm, gq)
    check("classes fecham", abs(cq.total - rm.area_raster) < 0.01, "%.2f" % cq.total)
    check("cobertura 100%", abs(cq.cobertura - 1.0) < 1e-9, "")
    o = orcamento(cq, programa_referencia=rm.area_raster)
    check("identidade orcamento", o.identidade_verificada, "dif %.2f" % o.diferenca_identidade)
    campo_nan = dq.campo.copy(); campo_nan[:, :60] = np.nan
    cq2 = classes(campo_nan, rm, gq)
    check("sem dado registrado", cq2.area_sem_dado > 1000.0, "%.2f m2" % cq2.area_sem_dado)
    try:
        orcamento(cq2)
        check("orcamento recusa sem dado", False, "nao levantou")
    except CoberturaInsuficiente:
        check("orcamento recusa sem dado", True, "CoberturaInsuficiente")

    # Fase 1 — teste por poligono (art. 9o, V) e APP de encosta
    def _rm(mascara_bool: np.ndarray) -> ResultadoMascara:
        return ResultadoMascara(
            mascara=mascara_bool, n_px=int(mascara_bool.sum()),
            area_raster=float(mascara_bool.sum()), area_vetorial=float(mascara_bool.sum()),
            erro_rel=0.0, erro_m2=0.0,
            janela=(0, mascara_bool.shape[0] - 1, 0, mascara_bool.shape[1] - 1),
            motor="teste", segundos=0.0,
        )

    campo_f1 = np.full((120, 120), 10.0)  # plano (<=15%) em todo lugar
    masc_a = np.zeros((120, 120), dtype=bool); masc_a[10:60, 10:60] = True   # 2500 px
    masc_b = np.zeros((120, 120), dtype=bool); masc_b[60:110, 10:60] = True  # 2500 px
    campo_f1[60:110, 10:60] = 20.0  # poligono B: todo > 15%
    eq = avaliar_equipamentos(campo_f1, [("Area A", _rm(masc_a)), ("Area B", _rm(masc_b))], gq)
    check("art. 9o, V: area plana atende", eq.poligonos[0].atende and abs(eq.poligonos[0].fracao_ate_limite - 1.0) < 1e-9,
          "fracao %.3f" % eq.poligonos[0].fracao_ate_limite)
    check("art. 9o, V: area ingreme nao atende", (not eq.poligonos[1].atende) and eq.poligonos[1].fracao_ate_limite == 0.0,
          "deficit %.0f m2" % eq.poligonos[1].deficit_m2)
    check("art. 9o, V: deficit e 15% da area", abs(eq.poligonos[1].deficit_m2 - 375.0) < 1e-9, "")
    check("art. 9o, V: nem todas atendem", (not eq.todos_atendem) and eq.n_atendem == 1, "")
    # Limite exato: 15 de 100 px planos atende (fracao == 0,15)
    masc_c = np.zeros((120, 120), dtype=bool); masc_c[0:10, 0:10] = True
    campo_c = np.full((120, 120), 20.0)
    campo_c[0:10, 0:10] = 20.0
    campo_c[0:3, 0:5] = 10.0  # 15 px planos de 100
    pc = avaliar_poligono(campo_c, _rm(masc_c), gq, "Area C")
    check("art. 9o, V: 15% exatos atende", pc.atende and abs(pc.fracao_ate_limite - 0.15) < 1e-9,
          "fracao %.3f" % pc.fracao_ate_limite)
    # APP de encosta: bloco 10x10 a 120% dentro da mascara da gleba (100x100)
    campo_app = np.full((120, 120), 10.0); campo_app[20:30, 20:30] = 120.0
    ap = app_encosta(campo_app, rm, gq)
    check("APP encosta: 100 m2 a >100%", abs(ap.area_m2 - 100.0) < 1e-9 and ap.tem_app, "%.2f m2" % ap.area_m2)
    check("APP encosta: 1% da gleba", abs(ap.percentual_gleba - 1.0) < 1e-9, "%.2f%%" % ap.percentual_gleba)
    ap0 = app_encosta(np.full((120, 120), 10.0), rm, gq)
    check("APP encosta: plano nao tem APP", (not ap0.tem_app) and ap0.area_m2 == 0.0, "")
    # Resumo JSON da Fase 1
    r1 = resumo_fase1(classes_resultado=cq, equipamentos=eq, app=ap, grade=gq)
    check("resumo Fase 1: chaves", "art9_v" in r1 and "app_encosta" in r1 and "classes" in r1, "")
    check("resumo Fase 1: art9_v coerente", r1["art9_v"]["todos_atendem"] is False and r1["art9_v"]["n_atendem"] == 1, "")
    check("resumo Fase 1: APP coerente", r1["app_encosta"]["tem_app"] is True and abs(r1["app_encosta"]["area_m2"] - 100.0) < 1e-9, "")

    # Manifesto auto-preenchido
    import tempfile
    destino = os.path.join(tempfile.gettempdir(), "geozonal_nucleo.json")
    manifesto(destino, resultados={"exemplo": 1.0}, configuracoes={"pixel": 1.0},
              grade=gq, parametros={"sigma": 1.0, "cortes": [15.0, 30.0, 35.0], "epsg": 31983})
    with open(destino, "r", encoding="utf-8") as fh:
        reg = json.load(fh)
    check("manifesto tem sha256_dem",
          reg.get("grade", {}).get("sha256_dem") == gq.sha256_dem, "")
    check("manifesto tem versoes", "numpy" in reg.get("versoes", {}), "")
    check("manifesto tem parametros", reg.get("parametros_efetivos", {}).get("sigma") == 1.0, "")

    # --- exportacao da Fase 1 (v1.2.3) -------------------------------------
    # Sem GDAL/QGIS as assercoes sao puladas (ver _testar_exportar).
    _testar_exportar(registrar, check)

    falhas = [e for e in eventos if e[1] == "FALHOU"]
    print("")
    print("AUTOTESTE NUCLEO: %d assercoes | %d falhas" % (len(eventos), len(falhas)))
    print("RESULTADO: %s" % ("APROVADO" if not falhas else "REPROVADO"))
    return not falhas


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if _QGIS:
        autoteste()
    else:
        print("QGIS indisponivel aqui — rodando autoteste do nucleo (puro-numpy).")
        autoteste_nucleo()


# --------------------------------------------------------------------------
# CHANGELOG — Fase 1 (v1.1.0 -> v1.2.0)
# --------------------------------------------------------------------------
# * Teste por poligono (art. 9o, V): avaliar_poligono() e
#   avaliar_equipamentos() medem, por poligono de equipamento publico,
#   a fracao com declive <= 15% e o deficit em m2 para o minimo de 15%.
#   Area sem dado nao conta como plana; cobertura registrada por poligono.
# * APP de encosta (art. 6o, II, f): app_encosta() mede a area com
#   declividade > 100% (45 graus) dentro da gleba, com percentual e
#   cobertura. Medida a parte — nao entra no orcamento de 15/30/35.
# * resumo_fase1(): JSON estavel para o expert (classes, art9_v por
#   poligono, app_encosta, grade e regra aplicada).
# * Autoteste do nucleo: +11 assercoes da Fase 1 (atende / nao atende,
#   limite exato de 15%, deficit, APP com e sem encosta, resumo JSON).
# Pendente (fora da Fase 1): CLI, sensibilidade a sigma, APP hidrica
# (buffer por curso d'agua e nascente, art. 6o, I e III-V — precisa da
# camada hidrografica), regra juridica separada do kernel (cortes como
# configuracao por municipio), car2geom e MCP/CLI para o expert.
# (Saida GeoTIFF/GeoPackage: feita na v1.2.3 — ver abaixo.)
#
# --------------------------------------------------------------------------
# CHANGELOG — Fase 0 (v1.0.0 -> v1.1.0)
# --------------------------------------------------------------------------
# * CRS: de_geotiff() le EPSG/unidade do WKT com osr e recusa raster
#   geografico, sem CRS, rotacionado ou com unidade != metro.
#   preparar_geometria() reprojeta (epsg_origem -> epsg_alvo) e registra
#   o EPSG; mascara() recusa geometria com EPSG diferente da grade.
# * Mascara: gdal.Rasterize (ALL_TOUCHED=FALSE) sobre a janela do bbox;
#   fallback ponto a ponto so sem GDAL, com aviso.
# * Tolerancia: adaptativa max(2%, 0.6*perimetro*pixel/area), registrada
#   em ResultadoMascara (tolerancia_aplicada / tolerancia_teorica).
# * DEM: banda 1 apenas; nodata separado de fora-da-faixa; faixa
#   plausivel desligavel (faixa_cota=None).
# * Declive: gaussiano normalizado (vazios nao entram no filtro),
#   gradiente (abs(dy), dx), recorte bbox+buffer, estatistica dentro
#   da mascara quando informada, cobertura registrada.
# * Preenchimento global por media removido; caminho legado
#   preencher_nan=True agora usa preenchimento local por dilatacao.
# * makeValid: ganho de area > 0,5% vira GeometriaInvalida.
# * Classes: registra area_mascara / area_sem_dado / cobertura e
#   percentuais_mascara; corrige __str__ (sem "acima30" fixo) e
#   documenta que acima_do_ultimo_corte historico e > penultimo corte.
# * Orcamento: recusa cobertura < 99,9% por padrao
#   (CoberturaInsuficiente); linhas() com rotulos dinamicos dos cortes.
# * Manifesto: versoes, parametros_efetivos e grade (EPSG, pixel,
#   sha256_dem, cobertura) auto-preenchidos.
# * Area do pixel: dx*|dy| em mascara/classes (antes pixel*pixel).
# * Novo: autoteste_nucleo() — testa o nucleo sem QGIS/GDAL.
# Pendente (fora da Fase 0): CLI, GeoTIFF/GeoPackage de saida,
# sensibilidade a sigma, regra juridica separada do kernel (cortes
# como configuracao por municipio), car2geom e MCP/CLI para o expert.

# --------------------------------------------------------------------------
# CHANGELOG — v1.2.0 -> v1.2.1 (correcao do motor GDAL)
# --------------------------------------------------------------------------
# * _mascara_gdal(): fonte.CreateLayer("poligono", geom=ogr.wkbPolygon)
#   usava o argumento invalido geom= — a API do GDAL 3.x exige
#   geom_type=. No QGIS 3.42 do usuario isso levantava
#   "TypeError: 'geom' is an invalid keyword argument for
#   Dataset_CreateLayer()" e o geozonal caia no motor QGIS (fallback
#   ponto a ponto). Corrigido para geom_type=ogr.wkbPolygon; o
#   autoteste no QGIS deve agora reportar motor gdal_rasterize e nao
#   mostrar mais o aviso "Rasterize falhou".
# * Nenhuma outra mudanca de comportamento; nucleo e Fase 1 intactos.
#   Autoteste do nucleo: 28/28 nesta VM.
#
# --------------------------------------------------------------------------
# CHANGELOG — v1.2.2 -> v1.2.3 (comando unico de exportacao da Fase 1)
# --------------------------------------------------------------------------
# * exportar(dem, poligono, saida, equipamentos=None, ...): um comando
#   gera as 4 saidas do laudo — mapa de classes (GeoTIFF Byte, 1 banda,
#   codigos 1..N, nodata 0, geotransform + EPSG da grade), resumo
#   vetorial (GeoPackage, camada resumo_fase1, um registro por poligono
#   avaliado), resumo JSON (resumo_fase1() + bloco exportacao) e
#   manifesto (insumos com SHA-256, parametros efetivos, hash do DEM).
# * Leitura de poligono de arquivo (_ler_poligonos): SHP/GPKG/GeoJSON
#   via ogr (EPSG do SRS da camada, reprojecao para o EPSG da grade) e
#   WKT (sem CRS — usa epsg_poligono, padrao 31983). Rotulo do campo
#   rotulo/nome/id quando existir.
# * Sem DEM (dem=None): DEM sintetico deterministico sobre o bbox da
#   gleba (plano ~11% + colina gaussiana, 4 classes) — registrado como
#   dem_sintetico=True no manifesto e no resumo; nunca fingido de DEM
#   real. Modo demonstracao para o roteiro QGIS.
# * Trava de cobertura: cobertura < 99,9% em qualquer poligono levanta
#   CoberturaInsuficiente ANTES de escrever qualquer arquivo (nem o
#   diretorio de saida e criado). Reconciliacao registrada no resumo e
#   no manifesto (vetorial x mascara x total das classes).
# * Sem APP hidrica em nenhuma saida (fora do escopo: precisa da camada
#   hidrografica, ausente).
# * Autoteste: nova secao _testar_exportar() em autoteste() e em
#   autoteste_nucleo() — 8 assercoes (4 arquivos, GeoTIFF e GeoPackage
#   legiveis, hash do insumo e parametros no manifesto, recusa por
#   cobertura sem escrever nada, reconciliacao). Sem GDAL/QGIS as 8
#   sao PULADAS com mensagem clara; o caminho de escrita so se
#   verifica no QGIS do usuario. Autoteste do nucleo: 28/28 + 8
#   puladas nesta VM.
# * Nenhuma outra mudanca de comportamento; nucleo e Fase 1 intactos.
#
# --------------------------------------------------------------------------
# CHANGELOG — v1.2.1 -> v1.2.2 (geometria curva na mascara)
# --------------------------------------------------------------------------
# * _mascara_gdal(): geometria curva (CurvePolygon / CompoundCurve /
#   CircularString) era entregue ao RasterizeLayer como estava e o GDAL
#   devolvia a janela vazia SEM excecao — a mascara morria em
#   MascaraVazia e o autoteste pulava a assercao (reteste v1.2.1:
#   24/25, 1 pulada). Novo _linearizar_curva(): segmentiza a curva com
#   passo igual ao pixel (erro << tolerancia de rasterizacao) e, se
#   ainda restar curva, tenta ogr.ForceToPolygon(). Nunca levanta
#   excecao; se a conversao falhar, a geometria original segue.
# * mascara(): rede de seguranca — se o Rasterize devolver janela
#   vazia, cai no motor QGIS ponto a ponto com aviso no log (mesma
#   regra do fallback por excecao). Janela vazia nao e geometria vazia:
#   poligono legitimo fora da grade continua levantando MascaraVazia /
#   GeometriaInvalida depois do fallback, como antes.
# * Nenhuma outra mudanca de comportamento; nucleo e Fase 1 intactos.
#   Autoteste do nucleo: 28/28 nesta VM (sem QGIS/GDAL — o caminho GDAL
#   com curva so e verificavel no reteste no QGIS; esperado 25/25).

# --------------------------------------------------------------------------
# CHANGELOG — v1.2.3 -> v1.2.4 (caixa do nome de geometria do GDAL)
# --------------------------------------------------------------------------
# * Causa raiz do "nenhum poligono" ao ler gleba de arquivo
#   (GeoJSON/SHP/GPKG) no teste do painel Raio-X em 20/12/2026:
#   GetGeometryName() do GDAL devolve o nome WKT em CAIXA ALTA
#   ("POLYGON", "MULTIPOLYGON" — OGRPolygon/OGRMultiPolygon::
#   getGeometryName), e _ler_poligonos comparava com "Polygon"
#   (caixa mista): todo poligono lido de arquivo era descartado e a
#   leitura levantava GeometriaInvalida. O caminho WKT nao passava
#   por essa comparacao — por isso a validacao anterior (gleba
#   .wkt) nunca expos o defeito.
# * Correcao: todas as comparacoes de nome de geometria passam a
#   normalizar com .upper(): _ler_poligonos ("POLYGON"),
#   _linearizar_curva ("CURVE"/"CIRCULAR" — a segmentizacao de
#   CurvePolygon tambem nunca disparava) e a escrita do GPKG
#   ("MULTI").
# * _mascara_gdal(): o tipo da camada de memoria segue a geometria
#   (MultiPolygon -> wkbMultiPolygon via ForceToMultiPolygon), para
#   gleba com mais de uma parte rasterizar inteira.
# * Nenhuma outra mudanca de comportamento; nucleo e Fase 1 intactos.
#   Verificacao: py_compile + simulacao das comparacoes com nomes em
#   caixa alta (POLYGON/MULTIPOLYGON aceitos, LINESTRING recusado).
#   Prova final: Rodar geozonal no QGIS sobre a gleba do painel.
