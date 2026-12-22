// WikiAtlas companion Worker: serves the imported fa corpus from D1.
// Dependency-free plain JS. NOT deployed — see ../IMPORTING.md for the
// deploy steps and the cost decision that gates them.
//
// Routes:
//   GET /fa/search?q=<query>[&limit=1..50][&format=json]
//   GET /fa/wiki/<slug>
//
// Search ranking mirrors scripts/search.py exactly:
//   0 exact title/slug, 1 title prefix (index range seek, word-boundary
//   continuations first), 2 title contains all terms (FTS5 title column,
//   candidate scan capped), 3 full-text FTS5 rank. Later tiers run only
//   while earlier ones have not filled the limit.

const TITLE_CANDIDATE_CAP = 2000; // see scripts/search.py
const COLS = "rowid, title, slug, url, substr(body,1,240) AS snippet";
const ARTICLE_CACHE = "public, max-age=86400, s-maxage=604800, stale-while-revalidate=86400";
const SEARCH_CACHE = "public, max-age=300, s-maxage=3600, stale-while-revalidate=3600";

function esc(s) {
  return String(s ?? "")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

// Exclusive upper bound for titles starting with q (binary collation):
// increment the last codepoint so SQLite/D1 serves an index seek instead
// of scanning the title index the way LIKE 'q%' does for non-ASCII text.
function prefixUpper(q) {
  const chars = [...q];
  if (!chars.length) return null;
  const last = chars[chars.length - 1].codePointAt(0);
  if (last >= 0x10ffff) return null;
  chars[chars.length - 1] = String.fromCodePoint(last + 1);
  return chars.join("");
}

function ftsTerms(q) {
  return q.split(/\s+/).map((t) => t.replaceAll('"', "")).filter(Boolean);
}

async function all(db, sql, ...binds) {
  const { results } = await db.prepare(sql).bind(...binds).all();
  return results ?? [];
}

async function search(db, rawQuery, limit) {
  const titleQ = rawQuery.replaceAll("_", " ").split(/\s+/).filter(Boolean).join(" ");
  const slugQ = titleQ.replaceAll(" ", "_");
  const rows = [];
  const seen = new Set();
  const add = (candidates) => {
    for (const r of candidates) {
      if (!seen.has(r.rowid) && rows.length < limit) {
        seen.add(r.rowid);
        rows.push(r);
      }
    }
  };

  // Tier 0: exact title or slug.
  add(await all(db,
    `SELECT ${COLS} FROM articles WHERE title = ? OR slug = ?`,
    titleQ, slugQ));

  // Tier 1: title prefix; word-boundary continuations (space, ZWNJ, paren)
  // before glued suffixes, then shortest title first.
  const upper = prefixUpper(titleQ);
  if (rows.length < limit && upper) {
    add(await all(db,
      `SELECT ${COLS} FROM articles WHERE title >= ? AND title < ? ` +
      "ORDER BY substr(title, length(?) + 1, 1) NOT IN (' ', char(8204), '('), " +
      "length(title), title LIMIT ?",
      titleQ, upper, titleQ, limit + seen.size));
  }

  const terms = ftsTerms(titleQ);

  // Tier 2: title contains all terms (FTS5 title column only).
  if (rows.length < limit && terms.length) {
    const match = "title : (" + terms.map((t) => `"${t}"`).join(" ") + ")";
    const ids = (await all(db,
      "SELECT rowid FROM articles_fts WHERE articles_fts MATCH ? LIMIT ?",
      match, TITLE_CANDIDATE_CAP))
      .map((r) => r.rowid).filter((id) => !seen.has(id));
    // D1 caps bound parameters per statement; fetch candidates in chunks.
    const candidates = [];
    for (let i = 0; i < ids.length; i += 90) {
      const chunk = ids.slice(i, i + 90);
      candidates.push(...await all(db,
        `SELECT ${COLS} FROM articles WHERE rowid IN (${chunk.map(() => "?").join(",")})`,
        ...chunk));
    }
    candidates.sort((a, b) =>
      ([...a.title].length - [...b.title].length) || a.title.localeCompare(b.title));
    add(candidates);
  }

  // Tier 3: full-text rank with highlighted snippet.
  if (rows.length < limit && terms.length) {
    const match = terms.map((t) => `"${t}"`).join(" ");
    add(await all(db,
      "SELECT a.rowid, a.title, a.slug, a.url, " +
      "snippet(articles_fts, 1, '[', ']', '…', 24) AS snippet " +
      "FROM articles_fts JOIN articles a ON a.rowid = articles_fts.rowid " +
      "WHERE articles_fts MATCH ? ORDER BY rank LIMIT ?",
      match, limit + seen.size));
  }

  return rows;
}

function page(title, bodyHtml) {
  return `<!doctype html>
<html lang="fa" dir="rtl">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)} — WikiAtlas</title></head>
<body>
${bodyHtml}
</body>
</html>`;
}

function html(body, status, cacheControl) {
  return new Response(body, {
    status,
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": cacheControl },
  });
}

async function handleSearch(env, url) {
  const q = url.searchParams.get("q")?.trim();
  if (!q) return html(page("جستجو", "<p>پارامتر q لازم است.</p>"), 400, "no-store");
  const limit = Math.min(50, Math.max(1, Number(url.searchParams.get("limit")) || 10));
  const rows = await search(env.DB, q, limit);

  if (url.searchParams.get("format") === "json") {
    return new Response(JSON.stringify({
      query: q,
      results: rows.map((r) => ({ title: r.title, slug: r.slug, url: r.url, snippet: r.snippet })),
    }), {
      headers: { "content-type": "application/json; charset=utf-8", "cache-control": SEARCH_CACHE },
    });
  }

  const items = rows.map((r) =>
    `<li><a href="/fa/wiki/${encodeURIComponent(r.slug)}">${esc(r.title)}</a>` +
    `<p>${esc(r.snippet)}…</p></li>`).join("\n");
  return html(page(`نتایج جستجو: ${q}`,
    `<h1>نتایج جستجو: ${esc(q)}</h1>\n<ul>\n${items}\n</ul>`), 200, SEARCH_CACHE);
}

async function handleArticle(env, slug) {
  const title = slug.replaceAll("_", " ");
  const row = await env.DB.prepare(
    "SELECT title, slug, url, license, body FROM articles WHERE slug = ? OR title = ? LIMIT 1")
    .bind(slug, title).first();
  if (!row) return html(page("یافت نشد", "<h1>مقاله یافت نشد.</h1>"), 404, "public, max-age=300, s-maxage=3600");

  const paragraphs = String(row.body ?? "").split(/\n{2,}|\n/)
    .map((p) => p.trim()).filter(Boolean)
    .map((p) => `<p>${esc(p)}</p>`).join("\n");
  const license = row.license || "CC BY-SA 4.0";
  // Attribution is a license requirement: source URL + license on every page.
  const footer = `<footer><hr><p>منبع: <a href="${esc(row.url)}" rel="noopener">${esc(row.url)}</a>` +
    ` — مجوز: ${esc(license)}. این متن از ویکی‌پدیای فارسی برگرفته شده و تحت همان مجوز بازنشر می‌شود.</p></footer>`;
  return html(page(row.title, `<h1>${esc(row.title)}</h1>\n${paragraphs}\n${footer}`),
    200, ARTICLE_CACHE);
}

export default {
  async fetch(request, env) {
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Method Not Allowed", { status: 405, headers: { allow: "GET, HEAD" } });
    }
    const url = new URL(request.url);
    try {
      if (url.pathname === "/fa/search") return await handleSearch(env, url);
      if (url.pathname.startsWith("/fa/wiki/")) {
        const slug = decodeURIComponent(url.pathname.slice("/fa/wiki/".length));
        if (slug && !slug.includes("/")) return await handleArticle(env, slug);
      }
      if (url.pathname === "/") {
        return html(page("WikiAtlas",
          '<h1>WikiAtlas</h1><form action="/fa/search" method="get">' +
          '<input name="q" type="search" placeholder="جستجو…"><button>جستجو</button></form>'),
          200, SEARCH_CACHE);
      }
      return html(page("یافت نشد", "<h1>یافت نشد.</h1>"), 404, "public, max-age=300, s-maxage=3600");
    } catch (err) {
      console.error(err);
      return html(page("خطا", "<h1>خطای داخلی.</h1>"), 500, "no-store");
    }
  },
};
