import { defineConfig } from 'astro/config';

const site = (process.env.SITE_ORIGIN || 'https://wiki-atlas.pages.dev').replace(/\/$/, '');

export default defineConfig({
  site,
  markdown: { shikiConfig: { theme: 'github-dark' } },
});
