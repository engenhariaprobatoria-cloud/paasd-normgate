#!/usr/bin/env bash
# Gera SHA256SUMS do pacote. Roda na raiz do repositorio.
# O arquivo gerado depende dos modulos locais (inclusive os ainda nao
# versionados, como o foto2geo) — por isso ele e gerado, nao inventado.
set -euo pipefail

cd "$(dirname "$0")/.."

alvos=(
  car2geom/car2geom.py
  car2geom/fila_pendencias.py
  car2geom/TESTES.md
  paasd_normgate/normgate_core.py
  paasd_normgate/normpack_saa.json
  paasd_normgate/normpack_perdoes.json
  falta-isso/falta-isso.html
  falta-isso/tradutor_para_terra.py
  falta-isso/caso-sintetico.json
  falta-isso/autoteste-tradutor-v0.2.2-2026-12-30.txt
  raiox-panel/geozonal_v1.2.4.py
  auditoria/auditar_casos.py
)

existentes=()
for f in "${alvos[@]}"; do
  if [ -f "$f" ]; then
    existentes+=("$f")
  else
    echo "AUSENTE (nao entra na soma): $f" >&2
  fi
done

sha256sum "${existentes[@]}" > SHA256SUMS
echo "SHA256SUMS gerado com ${#existentes[@]} arquivo(s)."
echo "Confira com: sha256sum -c SHA256SUMS"
