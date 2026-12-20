# Relatório de testes — car2geom v0.1.6 + fila_pendencias v0.1.0

Data: 20/12/2026 · Ambiente: Python 3.12.3, shapely 2.2.0, pyproj 3.8.0
· Todas as fixtures embarcadas são sintéticas; nenhum código ou nome de
imóvel real faz parte dos testes (omissão por OPSEC, declarada).

## (a) Testes offline — sem rede

Comando: `python tests/test_offline.py` → **8/8 testes aprovados**.

| Checagem | Resultado |
|---|---|
| Versões (`car2geom` 0.1.6, `fila_pendencias` 0.1.0) | OK |
| Área de polígono conhecido (100×100 m = 1,0000 ha; 1.000×1.000 m = 100,0000 ha) | exato |
| Ausência de geometria | `None` (lacuna), nunca zero |
| Projeção EPSG:4674 → EPSG:31983 (quadrado de 0,001° ≈ 1,2 ha) | dentro da faixa analítica |
| Interseção robusta (metade de 100 ha = 50,0000 ha; geometria inválida em laço) | OK, sem exceção |
| União com feição quebrada | feição válida unida; falha contada e declarada (1) |
| Regressão da tríade sintética | A=100, B=50, APP=10, RL exigida=20, **C=70 ha**; sobreposição de 25 ha aciona `SOBREPOSICAO_ALERTA` — alerta, sem bloqueio |
| Fila: lacuna nunca vira número | tema ausente → `TEMA_AUSENTE`; sobreposição não verificada → lacuna; déficit desconhecido (`None`) não aciona `DEFICIT_RL` |

## (b) Autoteste da fila de pendências

Comando: `python fila_pendencias.py --autoteste` → **OK (7 itens)**.

A fixture é 100% sintética (código
`MG-3138203-00000000000000000000000000000000`, números inventados) e
valida a ordem de severidade completa: `NOTIFICACAO_PRAZO`,
`DEFICIT_RL`, `DIVERGENCIA`, `SOBREPOSICAO_ALERTA`, `TEMA_AUSENTE`,
`SOBREPOSICAO_NAO_VERIFICADA`, `RETIFICACOES_ALTAS` — todos com estado
`acionada`, rota de resolução e evidência de fechamento.

## (c) Teste de rede (opcional, desligado por padrão)

Comando padrão: `python tests/test_live.py` → **SKIP** (requer
`CAR2GEOM_LIVE=1`). O teste live não usa nenhum código de cliente: ele
obtém um código genérico da própria base pública (primeira feição da
camada `iru`), mede o imóvel e confere apenas a estrutura do manifesto,
sem registrar o código.

Tentativa executada em 20/12/2026 (noite, ambiente de preparo deste
pacote): `CAR2GEOM_LIVE=1 python tests/test_live.py` → **falha de
conexão** (`RemoteDisconnected`: o servidor do WFS fechou a conexão sem
resposta; repetido também via `curl`, HTTP 000). É falha de transporte
do serviço no momento da tentativa, não do código de medição — a rota
havia respondido no mesmo dia durante a validação cruzada abaixo.
Segunda tentativa na mesma noite (20/12/2026, ~19:28): mesmo
`RemoteDisconnected` — o WFS seguia inacessível desta rede, embora a
rota tivesse respondido mais cedo no dia (validação cruzada de
6.564 imóveis). Reexecutar quando o serviço estiver acessível; até lá, o estado live
desta rodada fica declarado como **não confirmado**, sem sucesso
inventado.

## (d) Validação cruzada agregada (20/12/2026)

Medição municipal pela rota pública (vintage 17/12/2026, EPSG:31983)
contra os agregados oficiais do **Painel da Regularização Ambiental**
(SFB/MMA, fonte SICAR). Total: **6.564 imóveis em 4 municípios**;
divergência de **1–3 imóveis** por município, explicada por filtro de
situação do painel e vintage — não escondida.

Município conferido em detalhe (agregados, sem dado por imóvel):

| Grandeza | Painel SFB (dez/2026) | Rota pública (17/12/2026) | Leitura |
|---|---|---|---|
| Imóveis | 2.300 | 2.302 | Δ2 — filtro de situação do painel |
| Área total | 52.897,05 ha | 52.903,73 ha | Δ0,01% |
| Aguardando análise | 1.642 | 1.642 | exato |
| Em conformidade | 335 | 335 | exato |
| Aguardando notificação | 276 | 273 | Δ3 — vintage/filtro |
| Reserva legal total | 10.337,98 ha | 10.284,55 ha (declarada) | Δ0,5% |
| Vegetação nativa | 11.539,58 ha | 11.504,39 ha | Δ0,3% |
| Área consolidada | 33.333,65 ha | 33.766,03 ha | Δ1,3% |
| APP total | 5.435,63 ha | 5.281,09 ha (temas declarados) | Δ2,8% |

Notas de método: o passivo de RL do painel (recompor) usa método
distinto (remoção de vegetação sobre base depurada) e não é o mesmo
número que o déficit declarada × 20% medido imóvel a imóvel — os dois
métodos são declarados e não devem ser confundidos. No imóvel, a APP
desenhada pelo declarante pode subestimar a APP oficial calculada; o
confronto calculado pertence ao Raio-X completo, fora deste módulo.

## (e) Gabaritos por imóvel (agregado, sem identificação)

Medições de referência previamente calculadas (modo offline/painel)
reproduzidas pela rota pública com **Δ ≤ 0,0001 ha** em A, B,
remanescente, RL declarada, RL exigida, APP e C. Códigos, nomes e
geometrias dos imóveis de gabarito são omitidos por OPSEC; a
reprodução foi conferida sobre os arquivos de referência do autor,
fora deste pacote.

## Como reproduzir

```bash
pip install -r requirements.txt
python tests/test_offline.py          # 8/8, sem rede
python fila_pendencias.py --autoteste # OK (7 itens)
CAR2GEOM_LIVE=1 python tests/test_live.py  # opcional, requer rede
```
