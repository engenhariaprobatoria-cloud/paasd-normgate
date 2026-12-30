# foto2geo — LACUNA declarada (arquivo pendente)

Esta pasta existe para receber o módulo `foto2geo.py` (M1 da perícia fotográfica PAASD 4.0): fotos de campo (JPEG/PNG) → registros georreferenciados em CSV + GeoJSON (EPSG:31983) + manifesto JSON, em Python puro, sem rede.

## Estado

**O arquivo `.py` ainda não está versionado neste repositório.** A versão em uso local é a 0.1.1. Enquanto ele não entrar, o pacote público não reproduz a camada 1 da arquitetura — a porta da porteira.

Subir, de dentro do clone:

```bash
cp <caminho-local>/foto2geo.py foto2geo/foto2geo.py
git add foto2geo/foto2geo.py
git commit -m "feat(foto2geo): M1 da perícia fotográfica — fotos de campo para CSV, GeoJSON e manifesto"
bash scripts/gerar_sha256sums.sh
git add SHA256SUMS && git commit -m "chore: SHA256SUMS do pacote"
```

## Regras duras do módulo (v0.1.1)

* **Nunca inventar coordenada.** Foto sem GPS recebe o marcador `[EXIF AUSENTE]`, entra no CSV e no manifesto como sem localização, e **não** entra no GeoJSON.
* EXIF corrompido ou sem APP1 registra o motivo e segue; nunca derruba a execução.
* OPSEC: tudo local, o módulo não faz rede.
* Converte GPS WGS84 (EPSG:4326) para EPSG:31983 (SIRGAS 2000 / UTM 23S) com a mesma matemática do car2geom v0.1.4, e confere contra o pyproj quando disponível.
* Autoteste offline: fixtures JPEG e PNG montadas em bytes pelo próprio módulo.

## Licença

MIT — ver [`LICENSE`](LICENSE).
