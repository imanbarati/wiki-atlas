#!/usr/bin/env python3
"""Search a WikiAtlas corpus index built by import_dump.py (stdlib only).

Ranking (title-boosted; mirrored by worker/src/index.js):
  0. exact title/slug match          (idx_articles_title / idx_articles_slug)
  1. title prefix                    (range seek on idx_articles_title,
                                      shortest title first)
  2. title contains all query terms  (FTS5 title-column MATCH, shortest
                                      title first; candidate scan capped)
  3. full-text FTS5 rank             (title+body MATCH, snippet)
Later tiers only run while earlier ones have not filled --limit, so common
queries (تهران، ایران) never pay for a full FTS rank over every body match.

Examples:
  python3 scripts/search.py --db data/fawiki/index.sqlite تهران
  python3 scripts/search.py --db data/fawiki/index.sqlite --limit 5 "هوش مصنوعی"
  python3 scripts/search.py --db data/fawiki/index.sqlite --title ایران
"""
import argparse, json, sqlite3, sys

# Tier-2 candidate cap: titles containing a very common term number in the
# thousands and fetching each row is random I/O into a multi-GB index.
# 2000 candidates is far more than any --limit we serve; the shortest-title
# ordering is then exact unless >2000 titles contain all terms.
TITLE_CANDIDATE_CAP = 2000

COLS = "rowid, title, slug, url, substr(body,1,240)"


def prefix_upper(q):
    """Exclusive upper bound for titles starting with q (binary collation).

    Incrementing the last codepoint gives an exact prefix range that SQLite
    serves as an index seek; LIKE 'q%' instead scans the whole title index
    for non-ASCII text. Returns None if q ends at the max codepoint.
    """
    if not q or ord(q[-1]) >= 0x10FFFF:
        return None
    return q[:-1] + chr(ord(q[-1]) + 1)


def fts_terms(q):
    # Quote each term so Persian text / punctuation can't break FTS syntax.
    return [t.replace('"', "") for t in q.split() if t.replace('"', "")]


def search(db, q, limit):
    title_q = " ".join(q.replace("_", " ").split())
    slug_q = title_q.replace(" ", "_")
    rows, seen = [], set()

    def add(candidates):
        for r in candidates:
            if r[0] not in seen and len(rows) < limit:
                seen.add(r[0])
                rows.append(r[1:])  # drop rowid

    # Tier 0: exact title or slug.
    add(db.execute(
        f"SELECT {COLS} FROM articles WHERE title = ? OR slug = ?",
        (title_q, slug_q)).fetchall())

    # Tier 1: title prefix; word-boundary continuations (تهران ۴۳) before
    # glued suffixes (تهرانی), then shortest first.
    upper = prefix_upper(title_q)
    if len(rows) < limit and upper:
        add(db.execute(
            f"SELECT {COLS} FROM articles WHERE title >= ? AND title < ? "
            "ORDER BY substr(title, length(?) + 1, 1) NOT IN (' ', char(8204), '('), "
            "length(title), title LIMIT ?",
            (title_q, upper, title_q, limit + len(seen))).fetchall())

    terms = fts_terms(title_q)

    # Tier 2: title contains all terms (FTS title column only).
    if len(rows) < limit and terms:
        match = "title : (" + " ".join(f'"{t}"' for t in terms) + ")"
        ids = [r[0] for r in db.execute(
            "SELECT rowid FROM articles_fts WHERE articles_fts MATCH ? LIMIT ?",
            (match, TITLE_CANDIDATE_CAP)).fetchall()]
        ids = [i for i in ids if i not in seen]
        if ids:
            marks = ",".join("?" * len(ids))
            cands = db.execute(
                f"SELECT {COLS} FROM articles WHERE rowid IN ({marks})",
                ids).fetchall()
            cands.sort(key=lambda r: (len(r[1]), r[1]))
            add(cands)

    # Tier 3: full-text rank with highlighted snippet.
    if len(rows) < limit and terms:
        match = " ".join(f'"{t}"' for t in terms)
        add(db.execute(
            "SELECT a.rowid, a.title, a.slug, a.url, "
            "snippet(articles_fts, 1, '[', ']', '…', 24) "
            "FROM articles_fts JOIN articles a ON a.rowid = articles_fts.rowid "
            "WHERE articles_fts MATCH ? ORDER BY rank LIMIT ?",
            (match, limit + len(seen))).fetchall())

    return rows


def title_lookup(db, q, limit):
    title_q = " ".join(q.replace("_", " ").split())
    slug_q = title_q.replace(" ", "_")
    upper = prefix_upper(title_q)
    if upper:
        return db.execute(
            "SELECT title, slug, url, substr(body,1,240) FROM articles "
            "WHERE (title >= ? AND title < ?) OR slug = ? "
            "ORDER BY (title = ?) DESC, length(title), title LIMIT ?",
            (title_q, upper, slug_q, title_q, limit)).fetchall()
    return db.execute(
        "SELECT title, slug, url, substr(body,1,240) FROM articles "
        "WHERE title = ? OR slug = ? LIMIT ?",
        (title_q, slug_q, limit)).fetchall()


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
    rows = title_lookup(db, q, a.limit) if a.title else search(db, q, a.limit)
    if a.json:
        print(json.dumps([{"title": r[0], "slug": r[1], "url": r[2], "snippet": r[3]}
                          for r in rows], ensure_ascii=False, indent=2))
    else:
        for title, slug, url, snip in rows:
            print(f"{title}\n  {url}\n  {snip}\n")
        print(f"{len(rows)} result(s)", file=sys.stderr)

if __name__ == "__main__":
    main()
