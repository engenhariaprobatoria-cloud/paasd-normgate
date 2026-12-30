# PAASD NormGate

Verificação normativa para o QGIS: normas municipais como dado, medição determinística e status com lastro.

> O sistema **verifica e mede**. Quem interpreta a norma e decide é o órgão competente.
> Esta linha é a fronteira: tudo abaixo é prova, não parecer.

## Status (30/12/2026)

* **NormGate v0.2.6** (Santo Antônio do Amparo + Perdões, seletor de município): enviado ao repositório oficial de plugins do QGIS em 24/12/2026, checagens automáticas 4/5, aguardando aprovador — ainda não é versão pública no plugins.qgis.org.
* **CONAMA 521/2026** (nascente/olho d'água, APP de 50 m): regra nacional conferida no texto oficial do DOU em 25/12/2026, status VERIFICADO — ver [`notas/conama-521-2026.md`](notas/conama-521-2026.md). Ainda não incorporada ao plugin enquanto a v0.2.6 aguarda aprovação.
* **Falta isso** (segunda porta): tela offline de conferência item a item da pendência do CAR + tradutor car2geom → tela (v0.2.2, autoteste 9/9, log datado ao lado do código) — ver [`falta-isso/`](falta-isso/). Protótipo/MVP; não é integração oficial SICAR/MIR nem transmissão de retificação.
* **Auditoria da carteira**: 79 casos anonimizados verificados, 0 vazamentos em identificação direta (nome_imovel / codigo_car) — ver [`auditoria/`](auditoria/).
* **Mapa dos motores**: ver [`MODULOS.md`](MODULOS.md) — onde cada módulo vive, em que versão, com que licença e o que ainda está em LACUNA.

## Princípios

* **Norma como dado**: atender um município novo é estruturar a lei dele uma vez; o motor não muda.
* **Medição como manifesto**: o kernel mede com ferramentas determinísticas e devolve diagnóstico reproduzível (feições, buffers, distâncias). Zero declara se é zero verdadeiro ou falha.
* **Status com lastro**: cada verificação retorna **VERIFICADO** (com citação), **PARCIAL** (faixa normativa pendente de decisão competente — mede-se nos dois extremos) ou **LACUNA** (não vira opinião; vira documento a apresentar). Nunca um padrão silencioso.

## Pacotes normativos e cobertura declarada (v0.2.6)

| Pacote | Norma | Regras estruturadas | Gabarito medido | Não estruturado (LACUNA declarada) |
| --- | --- | ---: | --- | --- |
| Santo Antônio do Amparo/MG v1.0.0 | LC nº 2.007/2021; Decretos nº 2.134/2025 e 2.135/2025 | 6 (APP por curso d'água; áreas públicas 35%; equipamentos 15%; praça 5%; declividade de equipamentos; declividade da gleba) | 1 caso real (loteamento 6,46 ha) | — |
| Perdões/MG v0.2.0 | Leis nº 2.295/2003 e 2.296/2003 (faixa de expansão urbana do lago da UHE Funil) | 32 | **pendente** (nenhum caso medido) | perímetro urbano comum (aguarda Plano Diretor e COEP); texto integral da Lei 2.295/2003 não obtido |

Cobertura não é "número de regras": é **regras estruturadas / regras existentes no texto da norma / regras com gabarito medido**. Onde o total de dispositivos da lei não foi auditado, está escrito LACUNA, não estimado.

Santo Antônio do Amparo: 6 regras, 1 caso validado. Perdões: 32 regras estruturadas, 0 casos medidos. Um município validado não é escala — é o primeiro ponto.

## Validação

**NormGate (Santo Antônio do Amparo).** Caso real de loteamento (6,46 ha, EPSG:31983, hidrografia BHO/ANA): APP do curso principal medida com Δ de 0,03% contra o gabarito independente; teste de declividade do art. 9º, V reproduzido exatamente (259,15 m² ≤15% contra 555,29 m² exigidos). Trechos de cabeceira sem nome na base hidrográfica são atribuídos ao curso pela ottocodificação (prefixo do código), com a herança declarada no diagnóstico.

**car2geom (medição do CAR pela rota pública).**

* Validação cruzada municipal: **6.564 imóveis de 4 municípios** medidos pela rota pública e cruzados com os agregados oficiais do **Painel da Regularização Ambiental** (Serviço Florestal Brasileiro, fonte SICAR). Divergência de **1–3 imóveis por município** (filtro de situação e vintage explicam o delta).
* Gabaritos por imóvel: A, B, remanescente, RL, APP e C reproduzidos a **Δ ≤ 0,0001 ha**. Códigos e nomes dos imóveis de gabarito **omitidos por OPSEC**; os deltas agregados estão em [`car2geom/TESTES.md`](car2geom/TESTES.md).
* Testes offline com geometrias sintéticas: **8/8 aprovados**.
* Geometria inválida passa por `make_valid` e, como último recurso, `buffer(0)` — falha de feição vira **contagem de falhas declarada**, nunca descarte silencioso.

**Maturidade dos testes (declarado).** `car2geom`: 8/8 offline, em `TESTES.md`. `tradutor_para_terra`: autoteste 9/9, log datado de 30/12/2026. **Não há pipeline de integração contínua (CI)** rodando a cada commit — é lacuna declarada, não afirmação de qualidade.

## Como conferir

```bash
# 1. autoteste do tradutor (9 asserções)
python3 falta-isso/tradutor_para_terra.py --autoteste

# 2. medir um imóvel pela rota pública e ver o manifesto
python3 -c "import sys; sys.path.insert(0,'car2geom'); import car2geom; r=car2geom.medir('<CÓDIGO_CAR>'); print(r['area_total_ha'], r['manifesto'])"

# 3. gerar as somas SHA-256 do pacote (script no repositório)
bash scripts/gerar_sha256sums.sh
```

## O que é auditável hoje — e o que ainda não é

**É auditável:**

* o motor é determinístico: mesma entrada, mesma saída, sem LLM no caminho;
* a norma está no pacote, com o artigo citado em cada regra;
* o status de cada verificação é VERIFICADO / PARCIAL / LACUNA — nunca padrão silencioso;
* as medições reproduzem o agregado oficial do SFB (6.564 imóveis, 1–3 de divergência);
* 79 casos anonimizados auditados: 0 vazamentos em identificação direta, 37 completos para revisão;
* o autoteste do tradutor tem log datado em disco;
* a tela da segunda porta não carrega fonte, script, imagem nem rastreador externo (zero URL externa).

**Ainda não é:**

* o manifesto da segunda porta não guarda `sha256_insumo` nem `sha256_codigo` — sem isso não se prova que o caso exibido veio daquele `resumo`;
* não há `SHA256SUMS` commitado (o script gerador existe; o arquivo depende dos módulos locais);
* o `foto2geo` não está versionado neste repositório — ver `MODULOS.md`;
* o `geozonal` vive em `raiox-panel/geozonal_v1.2.4.py` e tem cópia divergente em `paasd-mcp/` — ver `MODULOS.md`;
* a medição real depende do estado do serviço público na data da leitura (vintage é declarado, insumo bruto não está congelado com hash);
* o autoteste cobre as regras de mapeamento sobre caso sintético, não a reprodutibilidade de uma medição real;
* a auditoria verifica dois campos do bloco de identificação — não é teste de re-identificação por município, área e centróide;
* a auditoria formal de acessibilidade (eMAG / WCAG 2.2 AA) ainda não foi emitida.

Declarar o que falta é o que separa laudo de propaganda.

## Licenças — e a razão de cada uma

| Peça | Licença | Por quê |
| --- | --- | --- |
| `paasd_normgate/` (plugin QGIS) | GPL-2.0-or-later | copyleft: o que se distribui continua aberto, inclusive derivados |
| `car2geom/` (núcleo de medição) | MIT | incorporação por terceiros sem trava jurídica |
| `raiox-panel/` | ver pasta | painel de bancada; licença a declarar |
| LF Tools | GPL (ao lado) | usada como referência para memorial descritivo; **não** copiada para o núcleo MIT |
| `falta-isso/` (tela + tradutor) | em definição | até a definição, uso e conferência são livres |

A escolha não é neutra. A GPL protege o plugin de ser fechado e é o que um órgão estadual quer; a MIT facilita a incorporação por sistemas proprietários, que é justamente quem o Desafio 3 nomeia (crédito rural, mercado financeiro). As duas coexistem por decisão, não por descuido.

## OPSEC

Dados de cliente não entram em pacote público. Os imóveis de gabarito são citados apenas por deltas agregados (`TESTES.md`); o caso real anonimizado da segunda porta **não é publicado por desenho** — o repositório traz apenas o caso sintético de demonstração (24,60 ha). A planilha de ligação da auditoria (nome, código CAR, centróide) fica local; publica-se o resumo agregado.

## Autor

Max Lino Machado — biólogo, consultoria ambiental, Minas Gerais.
