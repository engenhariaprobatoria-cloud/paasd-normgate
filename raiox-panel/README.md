# Raio-X Panel — Seção 3: Ferramentas PAASD (car2geom · geozonal · síntese travada)

Painel nativo do QGIS que fecha, dentro do próprio QGIS, o ciclo de
medição territorial do PAASD 4.0: o **car2geom** mede o imóvel do CAR,
o **geozonal** mede a declividade sobre a gleba e a **síntese por LLM**
só pode citar o que o manifesto mediu.

Autor: Max Lino Machado — biólogo (CRBio 076313/04-D), consultor
ambiental. Licença: MIT.

## O ciclo

1. **Rodar car2geom** — lê o código do CAR, mede a tríade territorial
   em EPSG:31983 (área total A, área consolidada B, área útil
   C = A − RL legal − APP) e as sobreposições por vizinho, em hectares
   e % de A. Sobreposição é **alerta para revisão do IEF, nunca
   bloqueio** — o aceite do SICAR não valida a geometria.
2. **Rodar geozonal** — mede as classes de declividade sobre a gleba
   (GeoTIFF de classes, GeoPackage de resumo, JSON e manifesto), com
   cobertura conferida contra a área vetorial: cobertura insuficiente
   recusa a exportação em vez de produzir número.
3. **Sintetizar (travado no manifesto)** — a síntese por LLM recebe
   apenas o JSON medido e é instruída a citar cada número com base
   (EPSG:31983), fonte e limite, marcando **VERIFICADO** (medido na
   fonte), **PARCIAL** (indicação ou suposição declarada) ou
   **LACUNA** (dado ausente — nunca vira opinião).

Disciplina embutida: erro vira LACUNA nomeada (código + mensagem),
nunca exceção seca nem número inventado; a área elipsoidal exibida
pelo painel é conferência rotulada — a tríade oficial é a do car2geom
em EPSG:31983; nenhuma chave de API fica no código (a chave é digitada
pelo usuário no campo do painel).

## A causa raiz corrigida na v1.2.4 do geozonal

O GDAL devolve o nome da geometria em caixa alta (`"POLYGON"`,
`"MULTIPOLYGON"`). O leitor da v1.2.3 comparava com `"Polygon"` em
caixa mista — e, em Python, a comparação é sensível à caixa: **todo
polígono lido de arquivo era descartado** e a leitura terminava em
"nenhum polígono". A validação anterior não pegou porque a gleba
entrava por WKT, caminho que não passa por essa comparação.

A v1.2.4 normaliza as comparações com `.upper()` (leitura,
linearização de curvas e escrita do GeoPackage) e aceita
MultiPolygon na máscara. Autoteste do núcleo: 36 asserções, 0 falhas.
No painel, a gleba é exportada como uma única feição MultiPolygon com
todas as partes — medir só a primeira parte em silêncio não é opção.

## Como instalar

Pré-requisitos: QGIS 3.4x, o painel Raio-X (dock) já instalado, e os
módulos `car2geom.py` e `geozonal.py` (v1.2.4, incluído aqui) em uma
pasta de módulos Python.

1. Faça backup do `raiox_panel.py` atual (cópia com data no nome).
2. Copie `painel_botoes_car2geom_geozonal.py` para a pasta do plugin
   e ligue a seção no dock: importe
   `SecaoFerramentasPAASD` e adicione
   `self.secao_ferramentas = SecaoFerramentasPAASD(self)` ao layout
   principal, depois das seções existentes.
3. Confira a extensão exata dos arquivos (sem `.py.py`) e apague o
   `__pycache__` da pasta do plugin.
4. Reinicie o QGIS (fechar só a janela de Complementos não recarrega
   plugin que falhou).
5. Antes do primeiro clique, confira as versões no console Python do
   QGIS: `print(modulo.VERSAO)` → geozonal 1.2.4.
6. Nos campos da Seção 3, informe os caminhos dos módulos e o código
   do CAR; o campo do ZIP de feições é opcional (vazio = consulta
   online) e o do DEM também (vazio = DEM sintético declarado).

## Limites declarados

- **O WFS público do SICAR só publica perímetros.** As camadas
  temáticas (área consolidada, vegetação nativa, APP, RL) retornam
  erro na consulta pública por imóvel. A rota online entrega área
  total e sobreposições; a tríade completa (B, APP, RL medidos)
  exige o ZIP de feições do CAR. Quando um tema não vem, o painel
  declara `B_AUSENTE`/`APP_AUSENTE` — ausência nunca vira zero.
- **DEM sintético é demonstração.** Sem DEM informado, o geozonal
  gera um DEM sintético registrado como tal no manifesto
  (`dem_sintetico=True`, status PARCIAL). Fecha o ciclo, mas não
  sustenta peça técnica.
- **A síntese só cita o manifesto.** Se um campo não está no JSON, a
  síntese declara LACUNA em vez de estimar; estágio sucessional nunca
  é afirmado sem inventário de campo.
- **A prova é por gabarito.** Na validação de 20/12/2026, sobre um
  imóvel rural real em Minas Gerais, o painel mediu ~55 ha de
  sobreposição em 10 vizinhos (alerta), com os dois vizinhos
  internos batendo exatamente com a medição independente anterior, e
  o geozonal fechou com cobertura 1.0 sobre a gleba inteira.

## Arquivos

- `painel_botoes_car2geom_geozonal.py` — a Seção 3 do painel
  (botões, chamada adaptativa por assinatura, síntese travada).
- `geozonal_v1.2.4.py` — medição zonal de declividade v1.2.4.

O car2geom e o NormGate vivem neste mesmo repositório
(`paasd-mcp/` e o plugin NormGate): medir, julgar a norma e
sintetizar sem inventar — cada número com base, fonte e limite.
