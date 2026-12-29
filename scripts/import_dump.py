#!/usr/bin/env python3
"""WikiAtlas dump importer (stdlib only).

Wikimedia Wikipedia (fawiki/zhwiki/simplewiki/enwiki/...): stream a
pages-articles XML dump (.xml, .xml.bz2, .xml.gz) into NDJSON shards + a
SQLite FTS5 index. Memory stays flat regardless of dump size.
Titles dumps (enwiki-titles): all-titles-in-ns0.gz -> title-only index.

Grokipedia: stream an NDJSON dump (.ndjson, .ndjson.gz) the same way.
Field names are probed flexibly (title/name, content/text/body/markdown).

Examples:
  python3 scripts/import_dump.py fawiki \
    --input fawiki-20261201-pages-articles-multistream.xml.bz2 \
    --out data/fawiki
  python3 scripts/import_dump.py zhwiki \
    --input zhwiki-20261201-pages-articles.xml.bz2 --out data/zhwiki
  python3 scripts/import_dump.py simplewiki \
    --input simplewiki-20261201-pages-articles.xml.bz2 --out data/simplewiki
  python3 scripts/import_dump.py enwiki-titles \
    --input enwiki-20261201-all-titles-in-ns0.gz --out data/enwiki-titles
  python3 scripts/import_dump.py grokipedia \
    --input grokipedia_scrape.ndjson --out data/grokipedia --limit 1000

Output (in --out):
  articles-00000.ndjson ...   one JSON article per line
  index.sqlite                articles table + FTS5 (title, body)
  manifest.json               counts, source, timestamps
Data files are build artifacts: keep them in R2/object storage, not git.
"""
import argparse, bz2, gzip, json, re, sqlite3, sys, time
import xml.etree.ElementTree as ET
from pathlib import Path

SHARD = 50_000

def open_maybe(path):
    if path.endswith(".bz2"): return bz2.open(path, "rb")
    if path.endswith(".gz"): return gzip.open(path, "rb")
    return open(path, "rb")

# --- minimal wikitext -> plain text (search/snippets, not rendering) ---
_T = [
    (re.compile(r"\{\{[^{}]*\}\}"), " "),                 # templates (one level, repeated below)
    (re.compile(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]"), r"\1"),  # [[a|b]] -> b
    (re.compile(r"\[https?://\S+\s+([^\]]+)\]"), r"\1"),  # [url label] -> label
    (re.compile(r"\[https?://\S+\]"), " "),
    (re.compile(r"<ref[^>]*/>"), " "),
    (re.compile(r"<ref[^>]*>.*?</ref>", re.S), " "),
    (re.compile(r"<!--.*?-->", re.S), " "),
    (re.compile(r"<[^>]+>"), " "),
    (re.compile(r"'{2,5}"), ""),
    (re.compile(r"^={1,6}\s*(.*?)\s*={1,6}$", re.M), r"\1"),
    (re.compile(r"^\s*[*#:;]+\s*", re.M), ""),
]
def wikitext_to_text(s):
    if not s: return ""
    for _ in range(3):  # nested templates
        new = _T[0][0].sub(" ", s)
        if new == s: break
        s = new
    for rx, rep in _T[1:]:
        s = rx.sub(rep, s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()

def local(tag): return tag.rsplit("}", 1)[-1]

WIKIS = {  # kind -> (lang, host)
    "fawiki": ("fa", "fa.wikipedia.org"),
    "zhwiki": ("zh", "zh.wikipedia.org"),
    "simplewiki": ("en-simple", "simple.wikipedia.org"),
    "enwiki": ("en", "en.wikipedia.org"),
}

def iter_wiki(path, kind):
    """Yield article dicts from a MediaWiki XML dump, ns=0, no redirects."""
    lang, host = WIKIS[kind]
    with open_maybe(path) as fh:
        page = {}
        for event, el in ET.iterparse(fh, events=("end",)):
            name = local(el.tag)
            if name == "page":
                if page.get("ns") == "0" and page.get("title") and not page.get("redirect"):
                    body = wikitext_to_text(page.get("text", ""))
                    if body:
                        yield {
                            "source": kind, "lang": lang,
                            "id": page.get("id"), "title": page["title"],
                            "slug": page["title"].replace(" ", "_"),
                            "url": f"https://{host}/wiki/" + page["title"].replace(" ", "_"),
                            "license": "CC BY-SA 4.0",
                            "rev_id": page.get("rev_id"), "timestamp": page.get("timestamp"),
                            "body": body,
                        }
                page = {}
                el.clear()
            elif name in ("title", "ns", "id", "timestamp"):
                # first <id> is page id, later one is revision id
                if name == "id" and "id" in page:
                    page.setdefault("rev_id", el.text)
                else:
                    page.setdefault(name, el.text)
            elif name == "redirect":
                page["redirect"] = el.get("title")
            elif name == "text":
                page["text"] = el.text or ""

def iter_titles(path, kind="enwiki-titles"):
    """Yield title-only records from an all-titles-in-ns0 dump (.gz)."""
    lang, host = ("en", "en.wikipedia.org")
    with open_maybe(path) as fh:
        for raw in fh:
            title = raw.decode("utf-8", "replace").strip().replace("_", " ")
            if not title or title == "page_title":
                continue
            yield {
                "source": kind, "lang": lang, "id": "", "title": title,
                "slug": title.replace(" ", "_"),
                "url": f"https://{host}/wiki/" + title.replace(" ", "_"),
                "license": "CC BY-SA 4.0", "body": title,
            }

def pick(d, *keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip(): return v
    return ""

def iter_grokipedia(path):
    with open_maybe(path) as fh:
        for line in fh:
            line = line.strip()
            if not line: continue
            try: d = json.loads(line)
            except json.JSONDecodeError: continue
            if not isinstance(d, dict): continue
            inner = d.get("article") or d.get("data") or d
            if not isinstance(inner, dict): inner = d
            title = pick(inner, "title", "name", "heading") or pick(d, "title", "name")
            body = pick(inner, "content", "text", "body", "markdown", "plain_text")
            if not title or not body: continue
            yield {
                "source": "grokipedia", "lang": "en",
                "id": str(inner.get("id") or d.get("id") or ""),
                "title": title, "slug": title.replace(" ", "_"),
                "url": pick(d, "url") or pick(inner, "url"),
                "license": pick(inner, "license") or "see source article",
                "body": body.strip(),
            }

def run(kind, inp, out, limit):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(out / "index.sqlite")
    # Bulk-load tuning: index is rebuilt from scratch, crash safety not needed.
    db.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=OFF; PRAGMA wal_autocheckpoint=0;"
                     "PRAGMA cache_size=-262144; PRAGMA temp_store=MEMORY;")
    # NOTE: FTS5 trigram for zh was measured ~130 articles/s (3h+ import,
    # huge WAL) on 2026-12-29, so zh uses default unicode61 like fa.
    # Exact/prefix title tiers work for Chinese; body FTS matches whole
    # CJK runs. Revisit with a segmented index if substring search is needed.
    tokenizer = ""
    db.executescript(f"""
      DROP TABLE IF EXISTS articles; DROP TABLE IF EXISTS articles_fts;
      CREATE TABLE articles(id TEXT, source TEXT, lang TEXT, title TEXT,
                            slug TEXT, url TEXT, license TEXT, body TEXT);
      CREATE VIRTUAL TABLE articles_fts USING fts5(title, body{tokenizer});
    """)
    if kind in WIKIS:
        it = iter_wiki(inp, kind)
    elif kind == "enwiki-titles":
        it = iter_titles(inp, kind)
    else:
        it = iter_grokipedia(inp)
    n = shard_no = in_shard = 0
    fh = open(out / f"articles-{shard_no:05d}.ndjson", "w", encoding="utf-8")
    t0 = time.time()
    batch = []
    def flush():
        if not batch: return
        db.executemany("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?)",
                       [(a["id"], a["source"], a["lang"], a["title"], a["slug"],
                         a["url"], a["license"], a["body"]) for a in batch])
        db.executemany("INSERT INTO articles_fts(title, body) VALUES (?,?)",
                       [(a["title"], a["body"]) for a in batch])
        batch.clear()
    for art in it:
        fh.write(json.dumps(art, ensure_ascii=False) + "\n")
        batch.append(art)
        if len(batch) >= 2000: flush()
        n += 1; in_shard += 1
        if in_shard >= SHARD:
            fh.close(); shard_no += 1; in_shard = 0
            fh = open(out / f"articles-{shard_no:05d}.ndjson", "w", encoding="utf-8")
            db.commit()
        if n % 10000 == 0:
            flush(); db.commit(); fh.flush()
            print(f"{n} articles, {time.time()-t0:.0f}s", file=sys.stderr, flush=True)
        if limit and n >= limit: break
    flush()
    fh.close()
    db.execute("CREATE INDEX IF NOT EXISTS idx_articles_slug ON articles(slug)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_articles_title ON articles(title)")
    db.execute("INSERT INTO articles_fts(articles_fts) VALUES('optimize')")
    db.commit(); db.close()
    manifest = {"kind": kind, "input": inp, "articles": n,
                "shards": shard_no + 1, "seconds": round(time.time() - t0, 1),
                "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest))
    return manifest

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=[*WIKIS, "enwiki-titles", "grokipedia"])
    p.add_argument("--input", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--limit", type=int, default=0, help="0 = all")
    a = p.parse_args()
    run(a.kind, a.input, a.out, a.limit)
