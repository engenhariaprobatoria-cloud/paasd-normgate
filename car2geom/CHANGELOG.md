# Changelog — car2geom

## v0.1.6 — rota pública temática

- Medição completa pela rota pública do CAR (WFS `consulta_publica`,
  sem login/captcha/sessão): perímetro, área consolidada, remanescente,
  reserva legal (proposta + averbada + aprovada não averbada) e APP
  (união das camadas `app_*`) por filtro `cod_imovel`.
- Manifesto em toda saída: fonte, vintage da base (17/12/2026), data de
  leitura, CRS de medição (EPSG:31983) e limites declarados.
- Camadas de impedimento com geometria na base pública (área
  embargada, terra indígena, unidade de conservação) com alertas de
  impedimento MCR 2.9 a confirmar no órgão.
- Sobreposição por vizinho e no total via bbox do perímetro — alerta de
  revisão do IEF, nunca bloqueio.
- Escopo validado declarado: 8 municípios de MG; fora de escopo mede
  com alerta `FORA_DE_ESCOPO`.
- Acompanha `fila_pendencias` v0.1.0 (Estágio 3): fila de pendências
  tipificadas a partir dos resumos do car2geom.

## v0.1.5 — ZIP offline + sobreposição não verificada declarada

- Modo offline a partir do ZIP de feições do SICAR, com a tríade A/B/C
  e sobreposição reportada por vizinho quando a vizinhança está no ZIP.
- Quando a vizinhança não está disponível, a sobreposição é declarada
  **não verificada** (lacuna), nunca zero presumido.

## v0.1.4 — ZIP offline validada

- Primeira versão validada do modo offline: leitura do ZIP de feições
  (GeoJSON interno, sem GDAL), medição da tríade A/B/C em EPSG:31983 e
  tema ausente como `null` com alerta (status parcial, sem invenção).
