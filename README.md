# MUBI (limpo) — catálogo Stremio

Addon de catálogo para Stremio com **New on MUBI** e **Mubi - Archive**. As sinopses vêm em texto simples, sem o HTML que o catálogo de origem ([mubi2stremio](https://mubi2stremio.adiba.ro)) envia.

- `build.py` busca os catálogos de origem, limpa as sinopses e gera arquivos JSON estáticos em `site/`.
- O GitHub Actions roda o gerador todo dia e publica o resultado no GitHub Pages.
- Se a origem falhar, a publicação daquele dia é cancelada e a versão anterior continua no ar.

Para instalar no Stremio, use o endereço `https://<usuário>.github.io/mubi-stremio-catalog/manifest.json`.

Para gerar localmente:

```bash
python3 build.py
```
