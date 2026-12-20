# car2geom — medição do CAR pela rota pública, sem login

`car2geom` v0.1.6 mede um imóvel do Cadastro Ambiental Rural (CAR) a
partir de um único dado de entrada — o código do CAR
(`MG-<IBGE>-<32hex>`) — usando somente a **rota pública temática** da
plataforma de consulta do CAR (`consulta.car.gov.br`, WFS
`consulta_publica`). Sem login, sem captcha, sem senha, sem sessão:
quem tem o código, mede.

A saída é um resumo JSON com a tríade **A/B/C**, reserva legal declarada
× exigida, APP, remanescente, sobreposições por vizinho, impedimentos
com geometria na base pública e um **manifesto** com fonte, vintage,
recorte e limites de cada número.

## O contrato de toda medição

- **Ausência é LACUNA declarada, nunca zero.** Tema que a base pública
  não retorna vem `null` com alerta nomeado (`B_AUSENTE`,
  `APP_AUSENTE`). Nada é presumido: lacuna não vira número.
- **Sobreposição é alerta de revisão do IEF, nunca bloqueio.** A
  sobreposição é medida por vizinho e no total (ha e % de A) e reportada
  como alerta. Não há base legal para travar a análise por percentual
  de sobreposição (correção registrada em 06/12/2026); o aceite do
  SICAR não valida a geometria declarada.
- **Medição em EPSG:31983** (SIRGAS 2000 / UTM 23S), com reprojeção
  declarada a partir do EPSG:4674 da fonte.
- **Número só com fonte, vintage e limite.** Todo resultado carrega o
  manifesto: fonte (WFS público), vintage da base, data de leitura,
  CRS de medição e os limites que valem para aquela rodada.

## O que é medido

| Grandeza | Definição |
|---|---|
| **A** — área total | Área do perímetro declarado (camada `iru`) |
| **B** — área consolidada | Área consolidada declarada dentro de A |
| **C** — área útil | `C = A − RL exigida (20% de A) − APP` |
| Reserva legal | Declarada (união de proposta, averbada e aprovada não averbada) × exigida (20% de A), com déficit |
| APP | União das camadas `app_*` declaradas, dentro de A |
| Remanescente | Vegetação nativa declarada dentro de A |
| Sobreposição | Interseção com perímetros vizinhos (recorte por bbox), por vizinho e no total |
| Impedimentos (MCR 2.9) | Área embargada, terra indígena e unidade de conservação com geometria na base pública |

A interseção é robusta: geometria inválida passa por `make_valid` e,
como último recurso, `buffer(0)` — falha de feição vira contagem de
falhas declarada, nunca descarte silencioso.

## Instalação e uso

```bash
pip install -r requirements.txt   # shapely, pyproj

# CLI: imprime o resumo JSON completo
python car2geom.py MG-3138203-00000000000000000000000000000000
```

O código acima é sintético (exemplo de formato); use o código real do
imóvel a medir.

Como biblioteca:

```python
import car2geom

resumo = car2geom.medir("MG-3138203-00000000000000000000000000000000")
print(resumo["area_total_ha"], resumo["area_util_ha"])
print(resumo["manifesto"]["vintage_base"], resumo["alertas"])
```

Código não encontrado na base pública retorna `erro:
CODIGO_NAO_ENCONTRADO` com a vintage consultada — ausência declarada,
não exceção silenciosa.

## Escopo validado

A rota pública é nacional, mas a **validação declarada** desta versão
cobre 8 municípios de Minas Gerais (IBGE):

| Município | IBGE |
|---|---|
| Bom Sucesso | 3108008 |
| Campo Belo | 3111200 |
| Cana Verde | 3111903 |
| Candeias | 3112000 |
| Lavras | 3138203 |
| Oliveira | 3145604 |
| Perdões | 3149903 |
| Santo Antônio do Amparo | 3159902 |

Código fora desse escopo é medido mesmo assim, com o alerta
`FORA_DE_ESCOPO` declarado no resultado.

## Validação

- **Validação cruzada municipal:** 6.564 imóveis de 4 municípios
  medidos pela rota pública e cruzados com os agregados oficiais do
  **Painel da Regularização Ambiental** (Serviço Florestal Brasileiro,
  fonte SICAR). Divergência de **1–3 imóveis** por município
  (filtro de situação e vintage explicam o delta; contagens de
  condição de análise exatas no município conferido em detalhe).
- **Gabaritos por imóvel:** medições de referência reproduzidas a
  **Δ ≤ 0,0001 ha** em A, B, remanescente, RL, APP e C. Os códigos e
  nomes dos imóveis de gabarito são **omitidos por OPSEC** (dados de
  cliente não entram em pacote público); os deltas agregados estão em
  `TESTES.md`.
- **Testes offline** com geometrias sintéticas de área conhecida:
  8/8 aprovados (ver `TESTES.md`).

## Limites honestos

- **Vintage da base: 17/12/2026.** A cadência de atualização do
  serviço não é declarada pela plataforma — lacuna registrada. Cada
  rodada carimba a data de leitura no manifesto.
- **Licença do WFS:** o Capabilities do serviço declara
  `AccessConstraints: NONE` / `Fees: NONE`; a página da plataforma
  exibe texto provisório de licença. O uso deve respeitar os termos
  vigentes da plataforma — ressalva declarada, não resolvida aqui.
- **Geometria declarada, não validada.** A base pública reproduz o que
  o cadastrante declarou; o órgão não validou a geometria. A APP
  declarada pode subestimar a APP oficial calculada por hidrografia —
  o confronto calculado entra no Raio-X completo, fora deste módulo.
- **Situação do cadastro:** o WFS traz `status_imovel` e
  `situacao_analise` como campos da feição, mas a situação que vale
  para certidões é a do **demonstrativo** do imóvel; este módulo não
  substitui o demonstrativo.
- **Recorte de vizinhança:** sobreposição é medida contra perímetros
  retornados pela bbox do imóvel na base pública; vizinho fora do
  recorte ou de outra vintage pode escapar — o recorte vai declarado
  no resultado.

## Relação com `fila_pendencias` e com a Consulta do produtor

`car2geom` é o **Estágio 2** (medição) de um pipeline de três estágios:
rota pública (Estágio 1) → medição (Estágio 2) → **fila de pendências**
(Estágio 3, `fila_pendencias.py`, neste pacote). A fila lê os resumos
do car2geom e aciona pendências tipificadas — déficit de RL,
divergência, sobreposição como alerta, tema ausente como lacuna,
notificação, situação bloqueante — cada uma com rota de resolução,
responsável e evidência de fechamento. Fechamento só com evidência;
quem retifica e assina é o cadastrante.

O mesmo motor alimenta a **Consulta do produtor**, aplicativo público
de diagnóstico por código do CAR ("sem gov.br, sem captcha, sem
senha"), do qual este pacote é a base de medição aberta.

## Contexto

Este pacote é a base técnica da solução preparada para o **Desafio 3
(acesso a dados do CAR) do InovaCAR Ciclo 1**: acesso sem login →
medição com manifesto → pendência acionável. O código é publicado com
fixtures 100% sintéticas; nenhum dado de cliente, código real ou
geometria de caso faz parte do pacote.

## Licença

MIT — ver `LICENSE` (proposta; confirmação do autor na publicação).
