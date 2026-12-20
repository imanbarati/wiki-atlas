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
