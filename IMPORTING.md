# Importing the full corpora

Code lives in git; data does not. The importer streams a dump into NDJSON
shards + a SQLite FTS5 index under `data/` (gitignored), ready to upload to
R2 and serve from Workers/D1.

## Farsi Wikipedia (ready now)

Official monthly dump, ~1.5 GB compressed, ~1.12M articles, CC BY-SA 4.0:

```bash
curl -O https://dumps.wikimedia.org/fawiki/20261201/fawiki-20261201-pages-articles-multistream.xml.bz2
python3 scripts/import_dump.py fawiki \
  --input fawiki-20261201-pages-articles-multistream.xml.bz2 \
  --out data/fawiki
```

Namespace 0 only, redirects skipped, wikitext reduced to plain text for
search/snippets. Every record keeps its source URL + license for attribution.

## Grokipedia (route decision pending)

No official dump/API. The importer already accepts the Hugging Face v0.1
NDJSON snapshot (`htriedman/grokipedia-v0.1-dump`, 68.8 GB, 884k articles):

```bash
python3 scripts/import_dump.py grokipedia \
  --input grokipedia_scrape.ndjson --out data/grokipedia
```

A fresh crawl of the current 5.6M+ corpus is the alternative; ~44% of
articles are under the X Community License (non-commercial), so commercial
use needs the CC BY-SA subset or a license decision first. Keep Grokipedia
and fa.wikipedia as separate, labeled corpora — do not blend texts.

## Search / browse the imported corpus (local)

```bash
python3 scripts/search.py --db data/fawiki/index.sqlite تهران
python3 scripts/search.py --db data/fawiki/index.sqlite --title ایران
python3 scripts/search.py --db data/fawiki/index.sqlite --json "هوش مصنوعی"
```

Ranking is title-boosted: exact title/slug → title prefix (index range
seek; word-boundary continuations first) → title contains all terms
(FTS5 title column) → full-text FTS5 rank. Later tiers run only while
earlier ones have not filled `--limit`, so تهران/ایران answer in
~0.1 s instead of paying a full FTS rank over every body match, and the
exact article is always first.

## Serving layer (prepared, NOT deployed — owner's cost decision)

The Astro site currently serves 12 curated summaries. A companion Worker
is ready in `worker/` (dependency-free plain JS, no account IDs/secrets):

- `worker/src/index.js` — `GET /fa/search?q=[&limit=][&format=json]`
  (same title-boosted ranking/SQL as `scripts/search.py`) and
  `GET /fa/wiki/<slug>` (indexed slug lookup, plain-text paragraphs,
  HTML-escaped, CC BY-SA attribution footer with source URL). Edge-cache
  headers: articles `s-maxage=604800`, search `s-maxage=3600`.
- `worker/wrangler.toml.example` — copy to `worker/wrangler.toml`, fill
  in the D1 database ID (and optionally an R2 binding / route).

Deploy steps, once approved (nothing here has been run):

1. Upload `data/fawiki/articles-*.ndjson` shards + `manifest.json` to R2
   (`corpus/fawiki/20261201/`); keep the raw dump in R2 `raw/fawiki/` too.
   (Archive/refresh source; the Worker itself reads only D1.)
2. Create D1 and load the corpus:
   `npx wrangler d1 create wikiatlas-fa`, then import `index.sqlite`
   (1,116,959 articles, ~7.3 GB — under D1's 10 GB/db cap). A database
   this size will not go in as one SQL file: dump in chunks
   (`sqlite3 .dump` split by table/row range, FTS shadow tables
   included) or use D1's import API, and verify current D1 import/size
   limits at deploy time. Keep `idx_articles_title`/`idx_articles_slug`.
3. `cp worker/wrangler.toml.example worker/wrangler.toml` (fill in the
   database ID), then `npx wrangler deploy -c worker/wrangler.toml`.
4. Smoke-test `/fa/search?q=تهران` (exact article first) and
   `/fa/wiki/تهران` (attribution footer present), then point the site's
   `/fa/*` route at the Worker if desired.
5. Monthly refresh: re-download dump, re-run importer, diff by
   `rev_id`/content, re-upload changed shards, rebuild D1 index.
6. Grokipedia stays a separate labeled corpus (see above); cross-link
   fa/en via Wikidata sitelinks, never blend texts (license separation).

Cost decision left for the owner: the ~7.3 GB index exceeds D1's free
storage allowance and the initial load writes far more rows than the
free daily cap, so expect to need Workers Paid (~$5/mo, verify current
pricing/limits before deploying); R2 shard storage (~3.7 GB) fits the
free tier at current sizes. No deploy, bucket, or database has been
created.
