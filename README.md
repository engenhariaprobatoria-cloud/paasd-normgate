# PAASD NormGate

Sistema de decisão normativa para o QGIS: normas municipais estruturadas como dado, medição determinística e status com lastro.

O NormGate carrega um **pacote normativo** (normpack) — a legislação local estruturada por artigo, com regras executáveis e a evidência legal colada em cada regra — e executa as verificações sobre as camadas do projeto, devolvendo um relatório em que cada resultado cita o artigo que o fundamenta.

## Princípios

- **Norma como dado**: atender um município novo é estruturar a lei dele uma vez; o motor não muda.
- **Medição como manifesto**: o kernel mede com ferramentas determinísticas e devolve diagnóstico reproduzível (feições, buffers, distâncias). Zero declara se é zero verdadeiro ou falha.
- **Status com lastro**: cada verificação retorna **VERIFICADO** (com citação), **PARCIAL** (faixa normativa pendente de decisão competente — mede-se nos dois extremos) ou **LACUNA** (não vira opinião; vira documento a apresentar). Nunca um padrão silencioso.

## Pacote normativo incluído

**Santo Antônio do Amparo/MG v1.0.0** — Lei Complementar nº 2.007/2021 e Decretos nº 2.134/2025 e 2.135/2025:

| Regra | Fundamento | Verificação |
|---|---|---|
| APP-CURSO | LC art. 6º | APP por curso d'água, com largura por curso; faixa 15–30 m medida nos dois extremos (PARCIAL) |
| AREAS-PUBLICAS-35 | LC art. 8º | Mínimo de 35% da gleba para áreas públicas |
| EQUIP-15 | LC art. 9º, II | Mínimo de 15% para equipamentos públicos e áreas livres |
| PRACA-5 | LC art. 9º, IV | Praça mínima de 5%, incluída nos 15% |
| EQUIP-DECLIVIDADE | LC art. 9º, V | ≥15% da superfície de **cada** área de equipamento com declividade ≤15% |
| DECLIVIDADE-GLEBA | LC art. 4º, VII + Anexo VI, item 7 | 30–35% com laudo geotécnico + ART; acima de 35%, sem exceção |

## Como usar

1. Instale o plugin no QGIS (Complementos → Gerenciar e Instalar Complementos → Instalar a partir de ZIP).
2. Carregue no projeto: a gleba (camada com "gleba" no nome), a hidrografia (com "hidro" no nome, campos de nome do curso e código de ottobacia) e, para as demais regras, as camadas de áreas públicas, equipamentos, praça e declividades classificadas.
3. Clique no botão **PAASD NormGate**. O relatório abre com artigo citado, medição, diagnóstico e status por regra; as camadas de APP resultantes entram no projeto.

## Validação

Validado contra caso real de loteamento (6,46 ha, EPSG:31983, hidrografia BHO/ANA): APP do curso principal medida com Δ de 0,03% contra o gabarito independente; teste de declividade do art. 9º, V reproduzido exatamente (259,15 m² ≤15% contra 555,29 m² exigidos). Trechos de cabeceira sem nome na base hidrográfica são atribuídos ao curso pela ottocodificação (prefixo do código), com a herança declarada no diagnóstico.

## Licença

GPL-2.0-or-later. Ver [LICENSE](LICENSE).

## Autor

Max Lino Machado — consultoria ambiental, Santo Antônio do Amparo/MG.
