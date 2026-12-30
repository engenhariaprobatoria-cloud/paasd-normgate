# Delegação técnica — fechar o pacote PAASD NormGate

**Repo:** `github.com/engenhariaprobatoria-cloud/paasd-normgate` · branch `main`
**Último commit de referência:** `3f19b1e`
**Prazo:** antes de 22/01/2027 (fim das inscrições InovaCAR)
**Tempo estimado:** 5–10 minutos

---

## Tarefa 1 — Gerar e commitar o `SHA256SUMS` (2 min)

**Por quê:** o `README` cita o arquivo de somas e ele ainda não existe no repositório. Sem ele, a conferência do pacote é manual.

```bash
git clone https://github.com/engenhariaprobatoria-cloud/paasd-normgate.git
cd paasd-normgate
bash scripts/gerar_sha256sums.sh
sha256sum -c SHA256SUMS
git add SHA256SUMS
git commit -m "chore: SHA256SUMS do pacote"
git push origin main
```

**Critério de aceite:** `sha256sum -c SHA256SUMS` termina com `OK` em todas as linhas e o arquivo aparece no GitHub.
**Se aparecer `AUSENTE`:** aquele módulo não está no clone — registre qual, não invente hash.

---

## Tarefa 2 — Subir o `foto2geo.py` (3 min)

**Por quê:** é o único motor da arquitetura fora do repositório. A pasta `foto2geo/` já existe com README e LICENSE; falta só o arquivo.

```bash
cp <caminho-local>/foto2geo.py foto2geo/foto2geo.py
python3 foto2geo/foto2geo.py --autoteste
git add foto2geo/foto2geo.py
git commit -m "feat(foto2geo): M1 da perícia fotográfica — fotos de campo para CSV, GeoJSON e manifesto"
git push origin main
bash scripts/gerar_sha256sums.sh
git add SHA256SUMS
git commit -m "chore: SHA256SUMS com foto2geo"
git push origin main
```

**Critério de aceite:** o autoteste passa (`AUTOTESTE FOTO2GEO: … 0 falhas`), o arquivo tem `VERSAO = "0.1.1"` e o `SHA256SUMS` é regerado depois.

---

## Tarefa 3 — Consolidar as duas cópias do `geozonal` (5 min, recomendado)

**O problema:** existem duas versões diferentes do mesmo módulo:

- `raiox-panel/geozonal_v1.2.4.py` — 118.127 bytes — **canônica** (CHANGELOG até v1.2.4)
- `paasd-mcp/paasd_mcp/geozonal.py` — 115.975 bytes — divergente

**Ação:** substituir a cópia do MCP por uma importação do arquivo canônico, ou sincronizar o conteúdo e registrar a versão. Se não der tempo, **declare no `MODULOS.md`** — já está declarado.

**Critério de aceite:** as duas cópias têm o mesmo SHA-256, ou a do MCP importa da canônica.

---

## O que NÃO fazer

- **Não commitar a planilha de ligação** (TSV com `nome`, `codigo_car`, `centroide`). Ela desfaz a anonimização dos 79 casos. Só o resumo agregado vai para o repo — já está em `auditoria/resumo_auditoria_normgate.md`.
- **Não inventar hash** — se um arquivo não existe, o script avisa `AUSENTE`; registre, não preencha.
- **Não commitar** `resumo_car.json` nem `caso_real_terra.json` — derivam de imóvel real da carteira.
- **Não alterar** `VERSAO` de nenhum módulo sem mudar o código correspondente.

---

## Checklist de verificação final

- [ ] `sha256sum -c SHA256SUMS` → todas as linhas `OK`
- [ ] `python3 foto2geo/foto2geo.py --autoteste` → 0 falhas
- [ ] `python3 falta-isso/tradutor_para_terra.py --autoteste` → 9/9
- [ ] `MODULOS.md` reflete o estado real (sem `foto2geo` em LACUNA)
- [ ] Nenhum arquivo com dado de cliente no `git status`

---

**Por que isso importa:** o critério "capacidade para o desenvolvimento" (peso 2) valoriza *maturidade dos componentes já desenvolvidos*. Um repositório onde se clona e se roda tudo — com hash conferível — é a prova mais barata e mais forte dessa maturidade. Hoje faltam dois arquivos; depois das três tarefas, o pacote está fechado.
