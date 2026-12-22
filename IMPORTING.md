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

## Site integration (next step, not yet deployed)

The Astro site currently serves 12 curated summaries. To serve the full
fa corpus (~1.12M articles) without committing data to git:

1. Upload `data/fawiki/articles-*.ndjson` shards + `manifest.json` to R2
   (`corpus/fawiki/20261201/`); keep the raw dump in R2 `raw/fawiki/` too.
2. Load `index.sqlite` into D1 (FTS5 supported; fa index must stay under
   the 10 GB/db cap — check size after import; shard by slug hash if over).
3. Add Worker routes (Astro SSR adapter or a companion Worker):
   - `GET /fa/search?q=` → D1 FTS5 `MATCH`, rank, snippet (same SQL as
     `scripts/search.py`)
   - `GET /fa/wiki/<slug>` → D1 lookup by slug (indexed), render body
     paragraphs, attribution footer: source URL + CC BY-SA 4.0 (required)
   - Cache article HTML at the edge; bodies are plain text, render on fly.
4. Monthly refresh: re-download dump, re-run importer, diff by
   `rev_id`/content, re-upload changed shards, rebuild D1 index.
5. Grokipedia stays a separate labeled corpus (see above); cross-link
   fa/en via Wikidata sitelinks, never blend texts (license separation).
