#!/usr/bin/env python3
"""Search a WikiAtlas corpus index built by import_dump.py (stdlib only).

Examples:
  python3 scripts/search.py --db data/fawiki/index.sqlite تهران
  python3 scripts/search.py --db data/fawiki/index.sqlite --limit 5 "هوش مصنوعی"
  python3 scripts/search.py --db data/fawiki/index.sqlite --title ایران
"""
import argparse, json, sqlite3, sys

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("query", nargs="+")
    p.add_argument("--db", default="data/fawiki/index.sqlite")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--title", action="store_true", help="exact/prefix title lookup instead of FTS")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    q = " ".join(a.query)
    db = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    if a.title:
        rows = db.execute(
            "SELECT title, slug, url, substr(body,1,240) FROM articles "
            "WHERE title = ? OR title LIKE ? ORDER BY length(title) LIMIT ?",
            (q, q + "%", a.limit)).fetchall()
    else:
        # Quote each term so Persian text / punctuation can't break FTS syntax.
        fts_q = " ".join('"' + t.replace('"', "") + '"' for t in q.split())
        rows = db.execute(
            "SELECT a.title, a.slug, a.url, snippet(articles_fts, 1, '[', ']', '…', 24) "
            "FROM articles_fts JOIN articles a ON a.rowid = articles_fts.rowid "
            "WHERE articles_fts MATCH ? ORDER BY rank LIMIT ?",
            (fts_q, a.limit)).fetchall()
    if a.json:
        print(json.dumps([{"title": r[0], "slug": r[1], "url": r[2], "snippet": r[3]}
                          for r in rows], ensure_ascii=False, indent=2))
    else:
        for title, slug, url, snip in rows:
            print(f"{title}\n  {url}\n  {snip}\n")
        print(f"{len(rows)} result(s)", file=sys.stderr)

if __name__ == "__main__":
    main()
