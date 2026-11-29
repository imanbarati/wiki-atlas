# Wiki Atlas

An Astro static encyclopedia interface with English and Persian articles, SEO baseline and
Cloudflare Pages free-tier CI. Alternative framing to Grokipedia, built from public Wikipedia
summaries with original layout and one named CSS effect (`paper-reveal`).

## Scope / assumption

Full Wikipedia dumps are multi-GB and are **not** included. `npm run sync:wiki` fetches a
curated set of six English and six Farsi article summaries through the public Wikipedia REST
API and writes them as `.md` files under `src/content/wiki/{en,fa}/`. Expand the `lists` object
in `scripts/sync-wiki.mjs` to add articles.

## Build and verify

```bash
npm install
npm run sync:wiki
SITE_ORIGIN=https://your-domain.pages.dev npm run build
```

Verified locally: 12 markdown articles, 14 built pages, canonical/OG/Twitter/JSON-LD head
tags in `dist/index.html`, RTL on Farsi pages, and generated `robots.txt` / `sitemap.xml`.

## Configuration

| Name | Kind | Purpose |
|---|---|---|
| `SITE_ORIGIN` | Actions variable / build env | canonical origin, sitemap and JSON-LD |
| `CLOUDFLARE_API_TOKEN` | secret | Pages:Edit token |
| `CLOUDFLARE_ACCOUNT_ID` | secret | Cloudflare account ID |

Deploy is gated to `main` and skips with a notice when credentials are absent. Nothing is
deployed by this repository until those secrets are set.
