# -*- coding: utf-8 -*-
"""
Bloco "3. Ferramentas PAASD" para o raiox_panel.py (Raio-X Panel v0.1.0).

Como instalar:
  1. Faca backup do raiox_panel.py atual (copia com data no nome).
  2. Cole este bloco no raiox_panel.py: os metodos dentro da classe do
     painel (dock), e a montagem da secao no __init__/setupUi onde as
     outras secoes sao montadas.
  3. Confira a extensao exata dos arquivos (sem .py.py) e apague
     __pycache__ da pasta do plugin.
  4. Reinicie o QGIS (fechar so a janela de Complementos nao recarrega
     plugin que falhou).
  5. No console Python do QGIS, confira as versoes antes do primeiro
     clique: print(modulo.VERSAO) -> car2geom 0.1.5, geozonal 1.2.4.

Assinaturas reais usadas (lidas no codigo em 20/12/2026):
  car2geom.executar(codigo, *, saida=".", nome=None, offline_tsv=None,
                    offline_zip=None, tolerancia_area=...,
                    verificar_vizinhos=True, escrever_arquivos=True)
      -> devolve o resumo (dict); erros levantam ErroCar2Geom com
         codigo estavel. Sobreposicao e medida e reportada, nunca bloqueia.
  geozonal.exportar(dem, poligono, saida, equipamentos=None, *,
                    epsg_poligono=31983, rotulo_gleba="gleba",
                    prefixo="geozonal_fase1")
      -> devolve dict com arquivos, resumo, cobertura, reconciliacao e
         dem_sintetico. Sem DEM (None), usa DEM sintetico DECLARADO
         como tal no manifesto.

Disciplina PAASD embutida neste bloco:
  - A triade oficial e a do car2geom em EPSG:31983. A area elipsoidal
    GRS80 do painel e conferencia rotulada, nunca substitui a triade.
  - Erro vira LACUNA nomeada (codigo + mensagem), nunca excecao seca.
  - A sintese por LLM e travada no manifesto: so cita o JSON, com
    VERIFICADO / PARCIAL / LACUNA por afirmacao.
  - Nenhuma chave de API neste arquivo: a chave do Gemini continua no
    campo do painel, digitada pelo usuario, nunca em codigo.
"""

import importlib.util
import json
import os
import sys

from qgis.core import QgsProject, QgsVectorLayer
from qgis.PyQt.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


PROMPT_SINTESE_TRAVADO = (
    "Sintetize apenas a partir do JSON abaixo, em portugues objetivo. "
    "Cada numero citado precisa trazer base (EPSG:31983), fonte e limite. "
    "Use os status VERIFICADO (medido na fonte), PARCIAL (indicacao ou "
    "suposicao declarada) e LACUNA (dado ausente, nunca vira opiniao). "
    "Sobreposicao de CAR e alerta para revisao do IEF, nunca bloqueio. "
    "Nao afirme estagio sucessional. Se um campo nao estiver no JSON, "
    "declare LACUNA em vez de estimar.\n\nJSON:\n{json_texto}"
)


def _carregar_modulo(caminho_py, nome):
    """Carrega um .py por caminho (importlib), sem gateway nem YAML."""
    caminho_py = (caminho_py or "").strip()
    if not caminho_py or not os.path.isfile(caminho_py):
        raise FileNotFoundError("arquivo nao encontrado: %r" % caminho_py)
    spec = importlib.util.spec_from_file_location(nome, caminho_py)
    if spec is None or spec.loader is None:
        raise ImportError("nao consegui montar o modulo de %r" % caminho_py)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nome] = modulo
    spec.loader.exec_module(modulo)
    return modulo


class SecaoFerramentasPAASD(QWidget):
    """Secao 3 do painel: botoes Rodar car2geom / Rodar geozonal.

    `painel` e a instancia do dock (para escrever na caixa de saida e
    reusar a chamada de sintese ja existente). Ajuste os dois pontos
    ligados aos nomes reais do raiox_panel.py (txt_out, consultar_ia).
    """

    def __init__(self, painel, parent=None):
        super().__init__(parent)
        self.painel = painel
        self.mod_car2geom = None
        self.mod_geozonal = None
        self.ultimo_resumo = None
        self.ultimo_manifesto_caminho = None
        self.ultima_gleba_caminho = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("3. Ferramentas PAASD (car2geom / geozonal)"))

        self.campo_car2geom_py = QLineEdit()
        self.campo_car2geom_py.setPlaceholderText(
            r"Caminho do car2geom.py (ex.: C:\projetos\paasd\py\car2geom.py)"
        )
        layout.addWidget(self.campo_car2geom_py)

        self.campo_geozonal_py = QLineEdit()
        self.campo_geozonal_py.setPlaceholderText(
            r"Caminho do geozonal.py v1.2.4 (mesma pasta)"
        )
        layout.addWidget(self.campo_geozonal_py)

        self.campo_codigo_car = QLineEdit()
        self.campo_codigo_car.setPlaceholderText(
            "Codigo CAR (UF + 7 digitos IBGE + 32 hex) — ou exemplo sintetico na demonstracao"
        )
        layout.addWidget(self.campo_codigo_car)

        self.campo_zip = QLineEdit()
        self.campo_zip.setPlaceholderText(
            "ZIP de feicoes do SICAR (opcional; vazio = consulta online)"
        )
        layout.addWidget(self.campo_zip)

        self.campo_dem = QLineEdit()
        self.campo_dem.setPlaceholderText(
            "DEM GeoTIFF para o geozonal (opcional; vazio = sintetico declarado)"
        )
        layout.addWidget(self.campo_dem)

        linha = QHBoxLayout()
        self.botao_car2geom = QPushButton("Rodar car2geom")
        self.botao_car2geom.clicked.connect(self.rodar_car2geom)
        linha.addWidget(self.botao_car2geom)

        self.botao_geozonal = QPushButton("Rodar geozonal")
        self.botao_geozonal.clicked.connect(self.rodar_geozonal)
        linha.addWidget(self.botao_geozonal)

        self.botao_sintese = QPushButton("Sintetizar (travado no manifesto)")
        self.botao_sintese.clicked.connect(self.sintetizar_travado)
        linha.addWidget(self.botao_sintese)
        layout.addLayout(linha)

    # -- saida ---------------------------------------------------------
    def _escrever(self, texto):
        # Ligado a caixa real do RaioXDock (txt_out, QTextEdit).
        caixa = getattr(self.painel, "txt_out", None)
        if caixa is not None:
            caixa.append(texto)
        else:
            print(texto)

    def _lacuna(self, codigo, mensagem):
        self._escrever("[LACUNA] %s — %s" % (codigo, mensagem))

    # -- car2geom ------------------------------------------------------
    def rodar_car2geom(self):
        try:
            self.mod_car2geom = _carregar_modulo(
                self.campo_car2geom_py.text(), "car2geom_painel"
            )
        except Exception as exc:  # arquivo errado/ausente: lacuna nomeada
            self._lacuna("MODULO_CAR2GEOM", str(exc))
            return

        versao = getattr(self.mod_car2geom, "VERSAO", "?")
        self._escrever("car2geom v%s carregado." % versao)

        codigo = self.campo_codigo_car.text().strip()
        if not codigo:
            self._lacuna("SEM_CODIGO_CAR", "informe o codigo CAR antes de rodar.")
            return

        zip_offline = self.campo_zip.text().strip() or None
        saida = os.path.join(os.path.expanduser("~"), "paasd_saidas")
        os.makedirs(saida, exist_ok=True)

        # Chamada adaptativa: so passa os parametros que a versao
        # carregada aceita (v0.1.4 nao tem offline_zip; v0.1.5 tem).
        import inspect
        params = inspect.signature(self.mod_car2geom.executar).parameters
        kwargs = {}
        if "saida" in params:
            kwargs["saida"] = saida
        if "offline_zip" in params:
            kwargs["offline_zip"] = zip_offline
        elif zip_offline:
            self._lacuna(
                "ZIP_SEM_SUPORTE",
                "a versao carregada do car2geom nao aceita ZIP offline; "
                "rode online ou atualize para a v0.1.5.",
            )
            return
        try:
            resumo = self.mod_car2geom.executar(codigo, **kwargs)
        except Exception as exc:
            # v0.1.4: o escritor de shapefile pode receber geometria
            # LINESTRING num layer POLYGON. A medicao nao depende dos
            # arquivos: repete sem escrever e declara a lacuna.
            if "escrever_arquivos" in params and kwargs.get("escrever_arquivos", True):
                self._lacuna(
                    "ESCRITA_SHAPEFILE",
                    "%s — repetindo a medicao sem escrever arquivos." % exc,
                )
                kwargs2 = dict(kwargs)
                kwargs2["escrever_arquivos"] = False
                try:
                    resumo = self.mod_car2geom.executar(codigo, **kwargs2)
                except Exception as exc2:
                    codigo_erro = getattr(exc2, "codigo", exc2.__class__.__name__)
                    self._lacuna(codigo_erro, str(exc2))
                    return
            else:
                codigo_erro = getattr(exc, "codigo", exc.__class__.__name__)
                self._lacuna(codigo_erro, str(exc))
                return

        self.ultimo_resumo = resumo
        self._mostrar_triade(resumo)
        self._carregar_camadas(resumo)

    def _mostrar_triade(self, resumo):
        triade = resumo.get("triade") or resumo.get("resultados") or {}
        self._escrever("Triade (EPSG:31983, fonte: car2geom):")
        for chave in (
            "area_total_ha", "area_consolidada_ha", "area_util_ha",
            "rl_legal_ha", "app_total_ha", "remanescente_ha",
        ):
            if chave in triade:
                valor = triade[chave]
                if valor is None:
                    self._escrever("  %s: LACUNA (ausente nesta rota)" % chave)
                else:
                    self._escrever("  %s: %.4f ha [VERIFICADO]" % (chave, valor))
        sobre = resumo.get("sobreposicao") or {}
        total = sobre.get("total_ha")
        if total is not None:
            self._escrever(
                "  sobreposicao total: %.4f ha — ALERTA para revisao do IEF, "
                "nunca bloqueio." % total
            )
        for alerta in resumo.get("alertas") or []:
            self._escrever("  [ALERTA] %s" % alerta)
        self._escrever(
            "Nota: a area elipsoidal GRS80 do painel e conferencia rotulada; "
            "a triade oficial e esta, em EPSG:31983."
        )

    def _carregar_camadas(self, resumo):
        arquivos = resumo.get("arquivos") or {}
        projeto = QgsProject.instance()
        for rotulo, caminho in arquivos.items():
            if not caminho or not os.path.isfile(str(caminho)):
                continue
            if str(caminho).lower().endswith((".geojson", ".gpkg", ".shp")):
                camada = QgsVectorLayer(str(caminho), "car2geom_%s" % rotulo, "ogr")
                if camada.isValid():
                    projeto.addMapLayer(camada)
                    if "perimetro" in str(rotulo) or "gleba" in str(rotulo):
                        self.ultima_gleba_caminho = str(caminho)
                else:
                    self._lacuna("CAMADA_INVALIDA", str(caminho))
            if str(caminho).lower().endswith("_manifesto.json"):
                self.ultimo_manifesto_caminho = str(caminho)

    # -- geozonal ------------------------------------------------------
    def _gleba_da_camada_do_painel(self):
        """Reserva: usa a camada de gleba selecionada no Bloco 1 do
        painel (ex.: area_do_imovel) e a exporta para GeoJSON
        temporario em EPSG:31983, para o geozonal medir sobre ela."""
        painel = self.painel
        combo = getattr(painel, "cmb_gleba", None)
        if combo is None:
            return None
        nome = combo.currentText().split(" [")[0].strip()
        camadas = QgsProject.instance().mapLayersByName(nome)
        if not camadas:
            return None
        # Exporta so as partes poligonais, ja reprojetadas para
        # EPSG:31983 (o geozonal espera o poligono nessa base).
        from qgis.core import (
            QgsCoordinateReferenceSystem,
            QgsCoordinateTransform,
            QgsCoordinateTransformContext,
            QgsFeature,
            QgsGeometry,
            QgsVectorFileWriter,
            QgsVectorLayer,
            QgsWkbTypes,
        )
        camada = camadas[0]
        crs_destino = QgsCoordinateReferenceSystem("EPSG:31983")
        transform = None
        if camada.crs() != crs_destino:
            transform = QgsCoordinateTransform(
                camada.crs(), crs_destino, QgsCoordinateTransformContext()
            )
        # Uma unica feicao MultiPolygon com TODAS as partes: o
        # exportar() do geozonal usa a primeira feicao do arquivo
        # como gleba — feicoes separadas mediriam so a primeira
        # parte. (O leitor do geozonal >= v1.2.4 aceita
        # MULTIPOLYGON; a v1.2.3 rejeitava qualquer poligono de
        # arquivo por comparar o nome em caixa mista.)
        partes = []
        for feicao in camada.getFeatures():
            geom = feicao.geometry()
            if geom is None or geom.isEmpty():
                continue
            geom = geom.makeValid()
            if transform is not None:
                geom.transform(transform)
            # Partes poligonais via asMultiPolygon/asPolygon
            # (extractParts nao existe nesta versao do PyQGIS).
            if geom.type() != QgsWkbTypes.PolygonGeometry:
                continue
            if geom.isMultipart():
                partes.extend(a for a in geom.asMultiPolygon() if a)
            else:
                anel = geom.asPolygon()
                if anel:
                    partes.append(anel)
        if not partes:
            self._lacuna(
                "GLEBA_SEM_POLIGONO",
                "a camada '%s' nao tem parte poligonal valida." % nome,
            )
            return None
        memoria = QgsVectorLayer(
            "MultiPolygon?crs=EPSG:31983", "gleba_painel", "memory"
        )
        provedor = memoria.dataProvider()
        nova = QgsFeature()
        nova.setGeometry(QgsGeometry.fromMultiPolygonXY(partes))
        provedor.addFeatures([nova])
        memoria.updateExtents()
        saida = os.path.join(os.path.expanduser("~"), "paasd_saidas")
        os.makedirs(saida, exist_ok=True)
        destino = os.path.join(saida, "gleba_painel.geojson")
        opcoes = QgsVectorFileWriter.SaveVectorOptions()
        opcoes.driverName = "GeoJSON"
        erro = QgsVectorFileWriter.writeAsVectorFormatV3(
            memoria, destino, QgsCoordinateTransformContext(), opcoes
        )[0]
        if erro == QgsVectorFileWriter.NoError:
            self._escrever(
                "Gleba do geozonal: camada '%s' do Bloco 1, %d parte(s) "
                "poligonal(is) em EPSG:31983 (reserva declarada)."
                % (nome, len(partes))
            )
            return destino
        return None

    def rodar_geozonal(self):
        if not self.ultima_gleba_caminho:
            self.ultima_gleba_caminho = self._gleba_da_camada_do_painel()
        if not self.ultima_gleba_caminho:
            self._lacuna(
                "SEM_GLEBA",
                "rode o car2geom primeiro ou selecione a gleba no Bloco 1.",
            )
            return
        try:
            self.mod_geozonal = _carregar_modulo(
                self.campo_geozonal_py.text(), "geozonal_painel"
            )
        except Exception as exc:
            self._lacuna("MODULO_GEOZONAL", str(exc))
            return

        self._escrever(
            "geozonal v%s carregado." % getattr(self.mod_geozonal, "VERSAO", "?")
        )
        dem = self.campo_dem.text().strip() or None
        saida = os.path.join(os.path.expanduser("~"), "paasd_saidas", "geozonal")
        os.makedirs(saida, exist_ok=True)

        try:
            resultado = self.mod_geozonal.exportar(
                dem,
                self.ultima_gleba_caminho,
                saida,
                epsg_poligono=31983,
                rotulo_gleba="gleba_car2geom",
            )
        except Exception as exc:
            codigo_erro = getattr(exc, "codigo", exc.__class__.__name__)
            self._lacuna(codigo_erro, str(exc))
            return

        if resultado.get("dem_sintetico"):
            self._escrever(
                "[PARCIAL] DEM sintetico de demonstracao — declarado no "
                "manifesto do geozonal; nao sustenta peca tecnica."
            )
        cobertura = resultado.get("cobertura")
        if cobertura is not None:
            self._escrever("Cobertura do geozonal: %s" % cobertura)
        self._escrever("geozonal concluido. Arquivos: %s" % (resultado.get("arquivos"),))

    # -- sintese travada ----------------------------------------------
    def sintetizar_travado(self):
        if self.ultimo_resumo is None:
            self._lacuna("SEM_RESUMO", "rode o car2geom antes de sintetizar.")
            return
        json_texto = json.dumps(self.ultimo_resumo, ensure_ascii=False, indent=2, default=str)
        prompt = PROMPT_SINTESE_TRAVADO.format(json_texto=json_texto)
        # Ligado a chamada real do RaioXDock: consultar_ia() le
        # txt_prompt + ultimo_resumo. O prompt travado substitui a
        # instrucao livre e o JSON vira o "resultado" enviado.
        painel = self.painel
        if hasattr(painel, "txt_prompt") and hasattr(painel, "consultar_ia"):
            painel.txt_prompt.setPlainText(prompt)
            painel.ultimo_resumo = json_texto
            painel.consultar_ia()
        else:
            self._lacuna(
                "SEM_CHAMADA_IA",
                "metodos txt_prompt/consultar_ia nao encontrados no painel.",
            )
            self._escrever(prompt)
