# Falta isso — segunda porta (demonstração)

Tela offline de conferência item a item da pendência do CAR: diagnóstico, documento, decisão e manifesto. Sem coleta, sem senha/gov.br, zero URL externa.

## Arquivos

- `falta-isso.html` — tela com **caso de demonstração sintético** embutido (24,60 ha demonstrativos; nenhum imóvel real, nenhum dado de cliente).
- `tradutor_para_terra.py` v0.2.2 — cola car2geom → objeto `caso` da tela. Campo ausente vira `LACUNA`, nunca zero; sobreposição é alerta, nunca bloqueio; regime só com prova. Autoteste: `python3 tradutor_para_terra.py --autoteste` (9/9 em 30/12/2026, log ao lado).
- `caso-sintetico.json` — manifesto de demonstração no schema da tela.

## Como conferir

```bash
python3 tradutor_para_terra.py --autoteste   # 9 asserções, 9/9 em 30/12/2026
```

## Auditoria da carteira — 79 casos anonimizados

Uma auditoria automatizada percorreu **79 arquivos** de casos anonimizados do pipeline e verificou dois campos do bloco de identificação: `nome_imovel` e `codigo_car`. Resultado: **0 ocorrências**.

| Status do caso | Quantidade | Leitura |
| --- | ---: | --- |
| COMPLETO_PARA_REVISAO | 37 | 46,8% — pode ir para revisão |
| PENDENTE_COM_DEFICIT | 31 | 39,2% — déficit quantificável a resolver |
| PENDENTE_COM_LACUNA | 10 | 12,7% — lacuna nomeada, não zero |
| SEM_CRUZAMENTO_LACUNA_TOTAL | 1 | 1,3% — imóvel sem correspondência na base: entrou como lacuna declarada |
| **Total verificado** | **79** | |

O caso `SEM_CRUZAMENTO` é a regra de ouro funcionando no dado real: o imóvel sem código de correspondência na base entrou como lacuna declarada, não como zero. A ausência de dado virou documento, não opinião.

Os 79 casos estão distribuídos em **11 municípios**. A base pública embutida na consulta cobre **8 municípios e 13.896 imóveis** — são conjuntos distintos e estão declarados como distintos.

### Limite do teste — declarado

O teste verifica presença dos campos `nome_imovel` e `codigo_car` no bloco de identificação. **Não é** um teste de re-identificação por combinação de município, área e centróide: essa é a lacuna declarada. Um imóvel descrito por município, área e centróide é potencialmente re-identificável na base pública, e o teste atual não mede isso.

### OPSEC da auditoria

O relatório e o script são publicáveis. A planilha de ligação entre os casos anonimizados e os imóveis reais **não é**: com nome, código CAR e centróide ela desfaz a anonimização. Publica-se o resumo agregado; o vínculo fica local.

## O que ainda não é auditável (declarado)

- O manifesto **não grava** `sha256_insumo` (hash do `resumo` de origem) nem `sha256_codigo` (hash do próprio tradutor). Enquanto isso não existir, não se prova que o caso exibido veio daquele `resumo`.
- O autoteste roda sobre fixture sintético: cobre as regras de mapeamento, não a reprodutibilidade de uma medição real.
- Não há arquivo de somas SHA-256 da pasta.
- O caso real anonimizado **não é publicado** (OPSEC). O que está aqui é demonstração.

## Limites

Protótipo funcional/MVP. Não é integração oficial SICAR/MIR nem transmissão de retificação. O ato oficial continua no canal do órgão, com protocolo. Quem analisa e decide o CAR é o órgão competente; crédito é decisão da instituição financeira.
