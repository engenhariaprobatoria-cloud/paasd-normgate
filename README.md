# PAASD NormGate

Sistema de decisão normativa para o QGIS: normas municipais estruturadas como dado, medição determinística e status com lastro.

O NormGate carrega um **pacote normativo** (normpack) — a legislação local estruturada por artigo, com regras executáveis e a evidência legal colada em cada regra — e executa as verificações sobre as camadas do projeto, devolvendo um relatório em que cada resultado cita o artigo que o fundamenta.

## Princípios

- **Norma como dado**: atender um município novo é estruturar a lei dele uma vez; o motor não muda.
- **Medição como manifesto**: o kernel mede com ferramentas determinísticas e devolve diagnóstico reproduzível (feições, buffers, distâncias). Zero declara se é zero verdadeiro ou falha.
- **Status com lastro**: cada verificação retorna **VERIFICADO** (com citação), **PARCIAL** (faixa normativa pendente de decisão competente — mede-se nos dois extremos) ou **LACUNA** (não vira opinião; vira documento a apresentar). Nunca um padrão silencioso.

## Pacotes normativos incluídos (v0.2.6)

**Santo Antônio do Amparo/MG v1.0.0** — Lei Complementar nº 2.007/2021 e Decretos nº 2.134/2025 e 2.135/2025 (6 regras: APP por curso d'água, áreas públicas 35%, equipamentos 15%, praça 5%, declividade de equipamentos e da gleba).

**Perdões/MG v0.2.0** — Leis nº 2.295/2003 e 2.296/2003, faixa de expansão urbana do lago da UHE Funil (32 regras estruturadas com evidência por artigo). Limites declarados no próprio pacote: o texto integral da Lei 2.295/2003 não foi obtido; a Lei 2.296/2003 não fixa largura municipal de APP e remete às legislações federal, estadual e municipal — aplica-se o Código Florestal como regra vigente declarada; regras do perímetro urbano comum permanecem LACUNA/PARCIAL até o texto oficial do Plano Diretor e do COEP. Gabarito de Perdões: pendente (nenhum caso medido). Na tela, Perdões carrega o pacote e declara as lacunas: sem largura municipal própria de APP e sem a largura de cada curso na camada, nenhum buffer federal é inventado; as demais regras ainda não têm mapeamento de camadas na interface — lacuna declarada no relatório.

## Como usar

1. Instale o plugin no QGIS (Complementos → Gerenciar e Instalar Complementos → Instalar a partir de ZIP, ou pelo repositório oficial quando aprovado).
2. Carregue no projeto: a gleba (camada com "gleba" no nome), a hidrografia (com "hidro" no nome, campos de nome do curso e código de ottobacia) e, para as demais regras de Santo Antônio do Amparo, as camadas de áreas públicas, equipamentos, praça e declividades classificadas — em EPSG:31983.
3. Clique no botão **PAASD NormGate** e escolha o município. O relatório abre com artigo citado, medição, diagnóstico e status por regra; as camadas de APP resultantes entram no projeto.

## Validação

Validado contra caso real de loteamento em Santo Antônio do Amparo (6,46 ha, EPSG:31983, hidrografia BHO/ANA): APP do curso principal medida com Δ de 0,03% contra o gabarito independente; teste de declividade do art. 9º, V reproduzido exatamente (259,15 m² ≤15% contra 555,29 m² exigidos). Trechos de cabeceira sem nome na base hidrográfica são atribuídos ao curso pela ottocodificação (prefixo do código), com a herança declarada no diagnóstico.

## Licença

GPL-2.0-or-later. Ver [LICENSE](LICENSE).

## Autor

Max Lino Machado — biólogo, consultoria ambiental, Minas Gerais.
