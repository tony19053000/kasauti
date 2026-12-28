#!/usr/bin/env bash
# Turns docs/WRITEUP.md into docs/WRITEUP.pdf and checks that it has at most 2 pages. The words come only from the Markdown file.
# Needs pandoc, the internet for the typefaces, and Chromium through Playwright; only for whoever edits the write-up.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
{ echo '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Kasauti: write-up</title><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Eczar:wght@500;600&family=IBM+Plex+Mono:wght@500&family=Mukta:wght@400;500;600;700&display=block"><style>'
  cat tools/writeup.css; echo '</style></head><body>'; pandoc docs/WRITEUP.md -f gfm -t html5; echo '</body></html>'; } > "$work/w.html"
cat > "$work/pdf.cjs" <<'J'
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto('file://' + process.argv[2], { waitUntil: 'networkidle' });
  await page.evaluate(() => {
    const all = (s) => [...document.querySelectorAll(s)], el = (tag, name, html) => Object.assign(document.createElement(tag), { className: name, innerHTML: html });
    const h1 = document.querySelector('h1'), first = h1.nextElementSibling, line = first.nextElementSibling;
    const head = el('div', 'masthead', '');
    h1.before(head); head.append(h1, el('p', 'meta', 'TEAM STARK &ensp;·&ensp; Track 3: Zero silent errors &ensp;·&ensp; Patram Innovision Hackathon by BharatGen &ensp;·&ensp; December 2026'));
    first.remove(); line.remove();
    // A paragraph that starts with a bold name and a colon or full stop gets this name as its subheading.
    for (const p of all('body > p')) {
      const b = p.firstChild;
      if (p.childNodes.length === 1 && b.nodeName === 'STRONG' && /accepted only when/.test(p.textContent)) p.className = 'rule';
      else if (b.nodeName === 'STRONG' && /[:]$/.test(b.textContent.trim()) && p.childNodes.length > 1) {
        p.before(el('h3', '', b.textContent.trim().replace(/:$/, ''))); b.remove(); p.firstChild.textContent = p.firstChild.textContent.replace(/^\s+/, '').replace(/^./, (c) => c.toUpperCase());
      }
    }
    for (const t of all('table')) if (/Patram alone/.test(t.textContent)) t.className = 'num';
    for (const h of all('h2')) if (h.textContent === 'Sources') { h.nextElementSibling.className = 'sources'; h.nextElementSibling.innerHTML = h.nextElementSibling.innerHTML.replace(/\s*\[2\]/, '<br>[2]'); }
    for (const a of all('.sources a')) a.textContent = new URL(a.href).hostname.replace(/^www\./, '');
  });
  await page.evaluate(() => document.fonts.ready);
  const foot = '<div style="font:7.5pt sans-serif;color:#5a564f;width:100%;padding:0 19mm;display:flex;justify-content:space-between"><span>Kasauti</span><span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>';
  await page.pdf({ path: 'docs/WRITEUP.pdf', format: 'A4', margin: { top: '15mm', bottom: '15mm', left: '19mm', right: '19mm' }, printBackground: true, displayHeaderFooter: true, headerTemplate: '<span></span>', footerTemplate: foot, tagged: true });
  await browser.close();
})();
J
node "$work/pdf.cjs" "$work/w.html"
pages=$(pdfinfo docs/WRITEUP.pdf | awk '/^Pages/{print $2}')
echo "docs/WRITEUP.pdf: $pages pages"; [ "$pages" -le 2 ]
