# PAASD MCP — normas como ferramentas chamáveis por agentes

Pacote MCP (Model Context Protocol) que expõe **NormGate**, **car2geom** e
**geozonal** como ferramentas chamáveis por agentes. Qualquer agente consulta
a regra antes de medir — e nenhuma resposta assume padrão em silêncio.

## O contrato de toda resposta

Cada chamada devolve:

- **status**: `VERIFICADO` (regra e camada suficientes para afirmar),
  `PARCIAL` (indicação — faixa normativa pendente de decisão, cobertura
  incompleta ou tema ausente) ou `LACUNA` (falta camada ou regra; nada é
  presumido);
- **artigo e evidência legal citados** (nas regras normativas);
- **base de área, camada, CRS de medição (EPSG:31983), método e limite**
  declarados.

Uma **LACUNA** nomeia a evidência que falta e como resolver — em linguagem de
peça técnica, é a lista de "documentos e levantamentos a apresentar". Ela
nunca vira número: curso d'água sem regra no normpack não recebe 30 m
presumidos; DEM ausente não vira DEM sintético.

## Instalação e execução (local)

```bash
cd paasd-mcp
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/paasd-mcp        # servidor MCP via stdio (um JSON por linha)
```

Dependências: `shapely`, `pyproj`, `numpy`. Sem QGIS.

Para conectar num cliente MCP (ex.: configuração de servidor stdio):

```json
{
  "mcpServers": {
    "paasd": {"command": "/caminho/paasd-mcp/.venv/bin/paasd-mcp"}
  }
}
```

Testes: `.venv/bin/python tests/test_paasd_mcp.py` (ver `TESTES.md`).

## Ferramentas

### 1. `normgate_check` — regra do normpack com artigo + evidência

Normpack embutido: **Santo Antônio do Amparo/MG v1.0.0** (LC 2.007/2021,
Decretos 2.134/2025 e 2.135/2025). Regras: `APP-CURSO`,
`AREAS-PUBLICAS-35`, `EQUIP-15`, `PRACA-5`, `EQUIP-DECLIVIDADE`,
`DECLIVIDADE-GLEBA`.

Chamada (APP do Ribeirão do Amparo, largura única de 30 m):

```json
{"regra_id": "APP-CURSO",
 "gleba_wkt": "POLYGON((0 0, 200 0, 200 100, 0 100, 0 0))",
 "hidro": [{"nome": "Ribeirão do Amparo", "wkt": "LINESTRING(-50 50, 250 50)"}]}
```

Resposta (trecho):

```json
{"regra": "APP-CURSO", "artigo": "Art. 6º", "status": "VERIFICADO",
 "evidencia_legal": "APPs locais: ... Ribeirão do Amparo 30 m; ...",
 "cursos": [{"curso": "Ribeirão do Amparo", "largura_m": 30,
             "status": "VERIFICADO", "area_m2": 12000.0}],
 "total_verificado_m2": 12000.0, "crs_medicao": "EPSG:31983"}
```

Comportamentos que o contrato garante:

- **Faixa 15–30 m** (José Resende, Laranjeira, Fonte do Mato): status
  `PARCIAL`, área medida nos dois extremos — a largura depende de decisão
  do CODEMA e o motor nunca escolhe em silêncio.
- **Curso sem regra**: `LACUNA` com a evidência que falta.
- **Percentuais** (art. 8º, 9º II, 9º IV): área do tema dentro da gleba ÷
  área da gleba, com exigido e déficit em m².
- **Art. 9º, V**: superfície dos equipamentos com declividade ≤15% ÷
  superfície total dos equipamentos (não a área inteira ≤15%).
- **Declividade da gleba**: >35% não atende sem exceção; 30–35% é
  `PARCIAL` (laudo geotécnico + ART a apresentar).

### 2. `car2geom_measure` — tríade A/B/C + sobreposição

Mede **A** (perímetro), **B** (área consolidada declarada) e
**C = A − RL legal (20% de A) − APP**, com o motor do car2geom v0.1.5.
Sobreposição com vizinhos é reportada **por vizinho e no total, em ha e
% de A, como alerta** para revisão do IEF — nunca como bloqueio (não há
base legal para travar por percentual; o aceite do SICAR não valida a
geometria).

```json
{"perimetro_wkt": "POLYGON((0 0, 1000 0, 1000 1000, 0 1000, 0 0))",
 "temas": [{"tema": "Área Consolidada", "wkt": "..."},
           {"tema": "Área de Reserva Legal Total", "wkt": "..."},
           {"tema": "APP Total", "wkt": "..."}],
 "vizinhos": [{"codigo_car": "MG-...", "wkt": "..."}]}
```

Ou `"zip_path"` com o ZIP de feições do SICAR (modo offline; GeoJSON dentro
do ZIP é lido sem GDAL). Tema ausente não é inventado: B ausente vira
`B=null` com alerta e C segue calculado (status `PARCIAL`).

### 3. `geozonal_declivity` — classes de declividade sobre DEM

Motor do geozonal v1.2.3: filtro gaussiano + gradiente por eixo, classes
por centro de pixel dentro da máscara, cobertura conferida contra a
máscara. Entrada: grade de cotas (`dem`), `pixel_m`, origem e
`poligono_wkt` opcional. Sem DEM → `LACUNA` declarada. A leitura normativa
das classes é do `normgate_check` (art. 9º, V; Anexo VI, item 7).

## Gabaritos de validação (números públicos)

- APP do Ribeirão do Amparo: **9.648,19 m²** medidos pelo pacote contra o
  gabarito de **9.651,43 m²** (Δ 0,034%) — reproduz o plugin QGIS.
- Art. 9º, V: déficit de **296,14 m²** (equipamentos 3.701,95 m²;
  ≤15% = 259,15 m²; exigido 555,29 m²) — NÃO ATENDE.

Detalhes e comandos em `TESTES.md`.

## Limites do pacote

- Só o normpack de Santo Antônio do Amparo já público; nenhum dado de
  cliente, geometria de caso ou material probatório.
- Medição sempre em EPSG:31983; entradas em outro CRS são reprojetadas e
  isso é declarado na resposta.
- `VERIFICADO` afirma dentro da base apresentada (camada e gleba da
  chamada); `PARCIAL` é indicação; `LACUNA` não sustenta opinião.
- Publicação: este pacote é local. Qualquer publicação ou atualização
  pública depende de aprovação expressa do conteúdo final.
