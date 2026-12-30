# Mapa dos motores

Onde cada módulo vive, em que versão, com que licença e em que estado de versionamento. Auditoria feita sobre a árvore do repositório em 30/12/2026 (commit `9b832d2`).

| Motor | Onde vive | Versão | Licença | Estado |
| --- | --- | --- | --- | --- |
| NormGate (plugin QGIS) | `paasd_normgate/` | v0.2.6 | GPL-2.0-or-later | versionado, 2 normpacks |
| car2geom (medição do CAR) | `car2geom/car2geom.py` | v0.1.6 | MIT | versionado |
| fila de pendências | `car2geom/fila_pendencias.py` | — | MIT | versionado |
| geozonal (declividade zonal) | `raiox-panel/geozonal_v1.2.4.py` | v1.2.4 | a declarar | versionado fora de pasta própria |
| geozonal (cópia do MCP) | `paasd-mcp/paasd_mcp/geozonal.py` | divergente | ver `paasd-mcp/` | **duas cópias no repo** |
| car2geom (cópia do MCP) | `paasd-mcp/paasd_mcp/car2geom.py` | — | ver `paasd-mcp/` | cópia no MCP |
| MCP PAASD | `paasd-mcp/` | v0.1.0 | ver `paasd-mcp/` | versionado |
| Raio-X Panel | `raiox-panel/` | — | a declarar | versionado |
| segunda porta (Falta isso) | `falta-isso/` | v0.2.2 (tradutor) | em definição | versionado |
| **foto2geo** (foto → ponto) | — | v0.1.1 (local) | — | **NÃO versionado — LACUNA** |

## Divergência declarada: geozonal em duas cópias

O módulo existe em duas cópias com tamanhos diferentes: `raiox-panel/geozonal_v1.2.4.py` (118.127 bytes) e `paasd-mcp/paasd_mcp/geozonal.py` (115.975 bytes). São 2.152 bytes de diferença — as duas não são a mesma versão.

Até a consolidação, vale como canônica a de `raiox-panel/geozonal_v1.2.4.py`, que traz o CHANGELOG até a v1.2.4. A cópia do MCP deve ser sincronizada ou substituída por import do arquivo canônico.

## LACUNA declarada: foto2geo

O `foto2geo` (fotos de campo → CSV + GeoJSON em EPSG:31983 + manifesto) está em uso local na versão 0.1.1 e **não está neste repositório**. Também não há versão dele em `paasd-mcp/`.

Enquanto não entrar, o pacote público não reproduz a camada 1 da arquitetura (a porta da porteira). Subir em três linhas, de dentro do clone:

```bash
mkdir -p foto2geo && cp <caminho-local>/foto2geo.py foto2geo/foto2geo.py
git add foto2geo/foto2geo.py foto2geo/README.md foto2geo/LICENSE
git commit -m "feat(foto2geo): M1 da perícia fotográfica — fotos de campo para CSV, GeoJSON e manifesto"
```

Depois, `bash scripts/gerar_sha256sums.sh` e commitar o `SHA256SUMS` gerado.

## Regra de nomenclatura

Cada motor em sua pasta, um arquivo principal, `VERSAO` igual ao nome do arquivo quando houver sufixo de versão, `LICENSE` e `README.md` próprios. Versão em dois lugares é dívida: uma das cópias fica sempre atrás.
