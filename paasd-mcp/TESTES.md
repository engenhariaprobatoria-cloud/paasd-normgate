# Relatório de testes — PAASD MCP v0.1.0

Data: 19/12/2026 · Ambiente: Python 3.12, shapely 2.2.0, pyproj 3.8.0,
numpy 2.5.5 (venv local de teste) · Comando:
`python tests/test_paasd_mcp.py` → **TODOS OS TESTES APROVADOS** (24 checagens).

## (a) NormGate reproduz o gabarito da APP — com status e artigo

| Checagem | Resultado |
|---|---|
| APP sintética (gleba 200×100 m, Ribeirão do Amparo 30 m) | **12.000,00 m²** exatos (valor analítico 200 × 60), status VERIFICADO, Art. 6º citado |
| Gabarito real Ecoville DEC-001 (gleba + hidrografia BHO, fixture local fora do pacote) | **9.648,19 m²** medidos contra o gabarito de **9.651,43 m²** → **Δ 0,034%** (tolerância aceita ≤ 0,5%) |
| Referência cruzada | o plugin QGIS mediu 9.648,19 m² — o pacote MCP reproduz o número do plugin |
| Art. 9º, V (gabarito público) | déficit **296,14 m²** (equipamentos 3.701,95 m²; ≤15% = 259,15 m²; exigido 555,29 m²) → NÃO ATENDE, status VERIFICADO |

## (b) Sem a camada necessária → LACUNA declarada

| Chamada | Resposta |
|---|---|
| APP-CURSO sem hidrografia | LACUNA — "camada de hidrografia", com como resolver; nenhum buffer presumido |
| APP-CURSO com curso sem regra no normpack | LACUNA — total verificado 0,00 m²; o curso não recebe 30 m silenciosos |
| APP-CURSO com José Resende (faixa 15–30 m) | PARCIAL — 6.000,00 m² (15 m) a 12.000,00 m² (30 m), aguardando decisão do CODEMA |
| geozonal_declivity sem DEM | LACUNA — nenhum DEM sintético substituído |

## (c) car2geom reporta sobreposição sem bloquear

Fixture sintética: A = 100 ha; vizinho sobrepõe 25 ha.

- Tríade: **A = 100,00 ha · B = 50,00 ha · C = 70,00 ha** (C = A − RL legal 20 − APP 10)
- Sobreposição: **25,00 ha = 25,00% de A**, por vizinho (código registrado) e no total
- Resposta completa com tríade + sobreposição como alerta — **sem bloqueio**

## (d) geozonal e protocolo

- Plano inclinado de 20%: mediana **20,00%**, classe 15–30 = **100%** dos pixels da máscara
- Protocolo MCP via stdio: `initialize` → `tools/list` (3 ferramentas) →
  `tools/call` devolve `structuredContent` com status + artigo

## Notas de método

- Buffer com `resolution=8`, espelhando o `SEGMENTS=8` do QGIS — é o que
  faz o Δ fechar em 0,034% contra o gabarito.
- Trechos de cabeceira sem nome herdam o curso por prefixo de
  `cocursodag`, como no core do plugin.
- A fixture real do gabarito (geometria de caso) é lida do disco de quem
  testa (`PAASD_GABARITO_DIR`) e **não** faz parte do pacote; as fixtures
  embarcadas são sintéticas.
