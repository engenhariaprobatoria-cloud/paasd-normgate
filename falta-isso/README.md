# Falta isso — segunda porta (demonstração)

Tela offline de conferência item a item da pendência do CAR: diagnóstico, documento, decisão e manifesto. Sem coleta, sem senha/gov.br, zero URL externa.

- `falta-isso.html` — tela com **caso de demonstração sintético** embutido (24,60 ha demonstrativos; nenhum imóvel real, nenhum dado de cliente).
- `tradutor_para_terra.py` v0.2.2 — cola car2geom → objeto `caso` da tela. Campo ausente vira `LACUNA`, nunca zero; sobreposição é alerta, nunca bloqueio; regime só com prova. Autoteste: `python3 tradutor_para_terra.py --autoteste` (9/9 em 30/12/2026, log ao lado).
- `caso-sintetico.json` — manifesto de demonstração no schema da tela.

Limites: protótipo funcional/MVP; não é integração oficial SICAR/MIR nem transmissão de retificação. O ato oficial continua no canal do órgão, com protocolo.
