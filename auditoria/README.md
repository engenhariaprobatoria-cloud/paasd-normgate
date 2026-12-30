# Auditoria dos casos anonimizados

Verifica se os arquivos de casos anonimizados do pipeline carregam identificação direta do imóvel. Roda sem rede, sem dependência externa.

## Resultado em 30/12/2026

* Total de arquivos verificados: **79**
* Vazamentos de `nome_imovel` ou `codigo_car`: **0**

| Status | Quantidade |
| --- | ---: |
| COMPLETO_PARA_REVISAO | 37 |
| PENDENTE_COM_DEFICIT | 31 |
| PENDENTE_COM_LACUNA | 10 |
| SEM_CRUZAMENTO_LACUNA_TOTAL | 1 |

Resumo completo em [`resumo_auditoria_normgate.md`](resumo_auditoria_normgate.md).

## O que o teste verifica

Presença dos campos `nome_imovel` e `codigo_car` dentro do bloco `identificacao` de cada JSON, e a distribuição de `diagnostico.status_geral`.

## O que o teste NÃO verifica — declarado

* **Não é teste de re-identificação.** Um imóvel descrito por município, área e centróide é potencialmente re-identificável na base pública do SICAR, e o teste não mede isso.
* Não verifica `municipio`, `area`, `centroide`, `codigo_ret` nem outros campos.
* Não verifica `sha256` nem rastro de origem do arquivo.
* Não cobre manifestos com outro schema (por exemplo o da segunda porta, que usa `caso` e `detector_regime`): apontado para eles, o teste devolve 0 vazamentos por vacuidade, porque as chaves não existem.

## Como rodar

```bash
python3 auditoria/auditar_casos.py <pasta_dos_json> auditoria/resumo_auditoria_normgate.md
```

## OPSEC

Publica-se este README, o script e o resumo agregado. **Não se publica** a planilha de ligação entre casos anonimizados e imóveis reais: com nome, código CAR e centróide ela desfaz a anonimização.
