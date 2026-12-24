# -*- coding: utf-8 -*-
"""PAASD NormGate — plugin QGIS (MVP v0.1.0).

Um botão: rodar o norm gate municipal sobre a gleba ativa.
Sem limite de tarefas, sem nuvem: o motor é local e determinístico.
"""
from qgis.PyQt.QtWidgets import QAction, QInputDialog, QMessageBox
from qgis.core import QgsProject

from . import normgate_core

MUNICIPIOS = [
    ("saa", "Santo Antônio do Amparo/MG"),
    ("perdoes", "Perdões/MG (faixa do lago da UHE Funil)"),
]


class PaasdNormGate:
    def __init__(self, iface):
        self.iface = iface
        self.action = None

    def initGui(self):
        self.action = QAction("PAASD NormGate — rodar norm gate", self.iface.mainWindow())
        self.action.triggered.connect(self.rodar)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("PAASD NormGate", self.action)

    def unload(self):
        self.iface.removeToolBarIcon(self.action)
        self.iface.removePluginMenu("PAASD NormGate", self.action)

    def rodar(self):
        projeto = QgsProject.instance()
        gleba = self._camada(projeto, "gleba")
        hidro = self._camada(projeto, "hidro")
        if gleba is None or hidro is None:
            QMessageBox.warning(
                self.iface.mainWindow(), "PAASD NormGate",
                "Carregue as camadas da gleba (nome contendo 'gleba') e da "
                "hidrografia (nome contendo 'hidro', campo noriocomp) em EPSG:31983.")
            return
        rotulos = [rotulo for _, rotulo in MUNICIPIOS]
        escolha, ok = QInputDialog.getItem(
            self.iface.mainWindow(), "PAASD NormGate",
            "Município do pacote normativo:", rotulos, 0, False)
        if not ok:
            return
        municipio = MUNICIPIOS[rotulos.index(escolha)][0]
        pack = normgate_core.carregar_normpack(municipio=municipio)
        manifesto = normgate_core.medir_app(gleba, hidro, pack)
        texto = normgate_core.relatorio_md(manifesto, pack)
        nomes_camadas = ", ".join(sorted(c.name() for c in projeto.mapLayers().values()))
        if municipio == "saa":
            resultados = [
                normgate_core.verificar_percentual(pack, "AREAS-PUBLICAS-35", gleba,
                                                   self._camada(projeto, "public")),
                normgate_core.verificar_percentual(pack, "EQUIP-15", gleba,
                                                   self._camada(projeto, "equip")),
                normgate_core.verificar_percentual(pack, "PRACA-5", gleba,
                                                   self._camada(projeto, "pra")),
                normgate_core.verificar_declividade_equipamentos(
                    pack, gleba, self._camada(projeto, "equip"),
                    self._camada(projeto, "decliv")),
            ]
            texto += normgate_core.relatorio_regras_md(resultados)
        else:
            texto += (
                "\nLACUNA DECLARADA: neste município a tela carrega o pacote "
                "e declara as lacunas de APP por curso (sem largura municipal "
                "própria e sem largura do curso na camada, não se inventa "
                "buffer federal); as demais regras do pacote ainda não têm "
                "mapeamento de camadas na interface e não foram verificadas "
                "nesta rodada.")
        texto += "\nCamadas no projeto: " + nomes_camadas
        QMessageBox.information(self.iface.mainWindow(), "PAASD NormGate — resultado", texto)

    @staticmethod
    def _camada(projeto, trecho):
        # Casa pelo nome da camada OU pelo nome do arquivo-fonte
        # (o QGIS nem sempre usa o nome do arquivo como nome da camada).
        for camada in projeto.mapLayers().values():
            if trecho in camada.name().lower() or trecho in camada.source().lower():
                return camada
        return None


def classFactory(iface):
    return PaasdNormGate(iface)
