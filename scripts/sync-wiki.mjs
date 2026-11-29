import { writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';

const root = new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1');
const site = (process.env.SITE_ORIGIN || 'https://wiki-atlas.pages.dev').replace(/\/$/, '');
const ua = { 'User-Agent': 'WikiAtlasBot/0.1 (educational static mirror)' };

const lists = {
  en: ['Internet', 'Artificial intelligence', 'Wikipedia', 'Solar System', 'Human rights', 'Climate change'],
  fa: ['اینترنت', 'هوش مصنوعی', 'ویکیپدیا', 'منظومه شمسی', 'حقوق بشر', 'تغییر اقلیم'],
};

const faSlugs = { 'اینترنت': 'internet', 'هوش مصنوعی': 'artificial-intelligence', 'ویکیپدیا': 'wikipedia', 'منظومه شمسی': 'solar-system', 'حقوق بشر': 'human-rights', 'تغییر اقلیم': 'climate-change' };
const slug = (value) => String(value).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '').slice(0, 60) || 'article';
const entries = [];

for (const [lang, titles] of Object.entries(lists)) {
  const dir = join(root, 'src', 'content', 'wiki', lang);
  mkdirSync(dir, { recursive: true });
  for (const title of titles) {
    const host = lang === 'fa' ? 'fa.wikipedia.org' : 'en.wikipedia.org';
    const url = `https://${host}/api/rest_v1/page/summary/${encodeURIComponent(title)}`;
    try {
      const response = await fetch(url, { headers: ua, signal: AbortSignal.timeout(20000) });
      if (!response.ok) { console.error(`SKIP ${lang}/${title}: HTTP ${response.status}`); continue; }
      const data = await response.json();
      const id = lang === 'fa' ? (faSlugs[title] || slug(title)) : slug(title);
      const description = (data.description || data.extract || '').slice(0, 200).replace(/[\[\]]/g, '');
      const frontmatter = [
        '---',
        `title: "${String(data.title || title).replace(/"/g, '\\"')}"`,
        `description: "${description.replace(/"/g, '\\"')}"`,
        `slug: ${id}`,
        `lang: ${lang}`,
        `wikibase: ${data.wikibase_item || ''}`,
        `source: "${data.content_urls?.desktop?.page || `https://${host}/wiki/${encodeURIComponent(title)}`}"`,
        '---',
        '',
      ].join('\n');
      const body = `# ${data.title || title}\n\n${data.extract || 'No summary available.'}\n\n_Source: Wikipedia, via public REST API._\n`;
      writeFileSync(join(dir, `${id}.md`), frontmatter + body);
      entries.push({ lang, id });
      console.log(`OK ${lang}/${id}`);
    } catch (error) {
      console.error(`SKIP ${lang}/${title}: ${error.message}`);
    }
  }
}

const paths = ['', '/fa/', ...entries.map((e) => (e.lang === 'fa' ? `/fa/wiki/${e.id}/` : `/wiki/${e.id}/`))];
const sitemap = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${paths.map((p) => `  <url><loc>${site}${p}</loc></url>`).join('\n')}\n</urlset>\n`;
writeFileSync(join(root, 'public', 'sitemap.xml'), sitemap);
writeFileSync(join(root, 'public', 'robots.txt'), `User-agent: *\nAllow: /\nSitemap: ${site}/sitemap.xml\n`);
console.log(`Wrote ${entries.length} articles and sitemap for ${site}`);
