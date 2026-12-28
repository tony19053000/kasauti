#!/usr/bin/env bash
# Turns docs/WRITEUP.md into docs/WRITEUP.pdf and checks that it has at most 2 pages.
# Needs pandoc and Chromium through Playwright; only for whoever edits the write-up.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
cat > "$work/style.html" <<'S'
<style>
@page{size:A4;margin:11mm 14mm}
body{font:9.6pt/1.32 "Liberation Sans",Arial,sans-serif;color:#1b1916;margin:0;max-width:none;padding:0}
h1{font-size:15.5pt;margin:0 0 3pt;text-align:left}h2{font-size:11.6pt;margin:7pt 0 2pt;color:#8a6414;border-bottom:.5pt solid #d9c79c}
p{margin:3pt 0}ul,ol{margin:2pt 0;padding-left:14pt}li{margin:1pt 0}li p{margin:0}
table{border-collapse:collapse;width:100%;margin:4pt 0;font-size:9.2pt;display:table}
th,td{border:.5pt solid #cbbf a5;border:.5pt solid #cbbfa5;padding:1.6pt 5pt;text-align:left}th{background:#f5efe0}
code{font-size:9pt}a{color:inherit;word-break:break-all}h2,tr{break-inside:avoid}h2{break-after:avoid}
</style>
S
sed -i 's/border:.5pt solid #cbbf a5;//' "$work/style.html"
pandoc docs/WRITEUP.md -f gfm -t html5 -s --metadata title="Kasauti write-up" -H "$work/style.html" -o "$work/w.html"
sed -i 's#<header id="title-block-header">#<header id="title-block-header" style="display:none">#' "$work/w.html"
node -e 'const{chromium}=require("playwright");(async()=>{const b=await chromium.launch();const p=await b.newPage();await p.goto("file://"+process.argv[1]);await p.pdf({path:"docs/WRITEUP.pdf",preferCSSPageSize:true});await b.close()})()' "$work/w.html"
pages=$(pdfinfo docs/WRITEUP.pdf | awk '/^Pages/{print $2}')
echo "docs/WRITEUP.pdf: $pages pages"; [ "$pages" -le 2 ]
