#!/usr/bin/env node
// Turns docs/wiki into the flat set of pages the GitHub wiki serves.
//
//   node .github/scripts/wiki-publish.mjs docs/wiki /tmp/wiki
//
// The GitHub wiki finds a page by its file name, whatever folder it is in, so
// every page is written to the top of the output folder. Links between pages
// are written in docs/wiki as relative Markdown links to the .md file, which
// work when browsing the repository; here they become the wiki's own links:
//
//   [What Kyle Did](Storylines/What-Kyle-Did.md)  ->  [[What Kyle Did|What-Kyle-Did]]
//
// GitHub's wiki puts the text first and the page second, the other way round
// from MediaWiki. Left alone:
//   - links to anything that is not a page of the wiki (http, mailto, images,
//     files in the repository);
//   - links inside code, fenced or inline, which are examples, not links;
//   - links with a #section, written as [text](Page#section), which the wiki
//     resolves as a plain relative link;
//   - links in a table row, written as [text](Page) for the same reason: the |
//     in [[text|Page]] would split the table cell.
import { readdirSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join, basename } from 'node:path';

const [src, out] = process.argv.slice(2);
if (!src || !out) {
  console.error('usage: node .github/scripts/wiki-publish.mjs <docs/wiki> <output folder>');
  process.exit(2);
}

const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
  e.isDirectory() ? walk(join(dir, e.name)) : e.name.endsWith('.md') ? [join(dir, e.name)] : []);

const files = walk(src).sort();
const pages = new Map(); // lower-cased page name -> page name
for (const f of files) {
  const name = basename(f, '.md');
  if (pages.has(name.toLowerCase())) {
    console.error(`two pages are called ${name}; run npm run wiki:check`);
    process.exit(1);
  }
  pages.set(name.toLowerCase(), name);
}

const LINK = /(!?)\[([^\]\n]+)\]\(([^)\s]+)\)/g;

function convert(prose, inTable) {
  return prose.replace(LINK, (whole, bang, text, target) => {
    if (bang || /^[a-z][a-z0-9+.-]*:|^[#/]/i.test(target)) return whole;
    const [path, anchor] = target.split('#');
    const page = pages.get(basename(path, '.md').toLowerCase());
    if (!page || !(path.endsWith('.md') || !path.includes('.'))) return whole;
    if (anchor !== undefined) return `[${text}](${page}#${anchor})`;
    if (inTable) return `[${text}](${page})`;
    return text === page ? `[[${page}]]` : `[[${text}|${page}]]`;
  });
}

function publish(text) {
  let fence = null;
  return text.split('\n').map((line) => {
    const f = line.match(/^\s*(```|~~~)/);
    if (fence) { if (f && f[1] === fence) fence = null; return line; }
    if (f) { fence = f[1]; return line; }
    const inTable = /^\s*\|/.test(line);
    // odd pieces are inline code spans
    return line.split(/(`+[^`]*`+)/).map((piece, i) => (i % 2 ? piece : convert(piece, inTable))).join('');
  }).join('\n');
}

mkdirSync(out, { recursive: true });
for (const f of files) {
  writeFileSync(join(out, basename(f)), publish(readFileSync(f, 'utf8')));
}
console.log(`published ${files.length} pages to ${out}`);
