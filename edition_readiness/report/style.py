"""Inline stylesheet. Self-contained on purpose: no web fonts, images or imports."""

CSS = """
:root {
  --ink: #1c2430; --muted: #5b6675; --line: #d8dde5; --soft: #f4f6f9;
  --accent: #1f5f8b; --good: #1e6b45; --warn: #8a5a00; --bad: #9b2c2c;
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0; padding: 24px; color: var(--ink); background: #fff;
  font: 14px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif;
}
main { max-width: 1080px; margin: 0 auto; }
h1 { font-size: 26px; margin: 0 0 4px; }
h2 {
  font-size: 19px; margin: 36px 0 10px; padding-bottom: 6px;
  border-bottom: 2px solid var(--accent);
}
h3 { font-size: 15px; margin: 22px 0 8px; }
p { margin: 8px 0; }
a { color: var(--accent); }
.meta, .muted { color: var(--muted); }
.small { font-size: 12px; }
nav.toc { background: var(--soft); border: 1px solid var(--line); padding: 10px 18px; margin: 18px 0; }
nav.toc ol { margin: 4px 0; columns: 2; column-gap: 32px; }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 10px; }
.card { border: 1px solid var(--line); border-radius: 6px; padding: 10px 12px; }
.card .value { font-size: 22px; font-weight: 600; }
.card .label { color: var(--muted); font-size: 12px; }
.notice { border-left: 4px solid var(--warn); background: #fff8e6; padding: 8px 14px; margin: 14px 0; }
.notice ul { margin: 4px 0; padding-left: 18px; }
.disclaimer { font-weight: 600; }
.scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 13px; }
th, td {
  border: 1px solid var(--line); padding: 5px 8px; text-align: left; vertical-align: top;
  overflow-wrap: break-word;
}
th { background: var(--soft); font-weight: 600; }
td.num, th.num { text-align: right; white-space: nowrap; }
tr.total td { font-weight: 600; background: var(--soft); }
code { font-family: ui-monospace, Consolas, "Courier New", monospace; font-size: 12px; overflow-wrap: break-word; }
ul.plain { margin: 0; padding-left: 16px; }
.badge {
  display: inline-block; border: 1px solid currentColor; border-radius: 10px;
  padding: 0 7px; font-size: 11px; white-space: nowrap;
}
.good { color: var(--good); } .warn { color: var(--warn); } .bad { color: var(--bad); }
.neutral { color: var(--muted); }
footer { margin-top: 40px; padding-top: 10px; border-top: 1px solid var(--line); color: var(--muted); font-size: 12px; }

/* Landscape: most of the report is wide tables. */
@page { size: A4 landscape; margin: 12mm; }
@media print {
  body { padding: 0; font-size: 10pt; }
  main { max-width: none; }
  nav.toc { break-inside: avoid; }
  nav.toc a { color: inherit; text-decoration: none; }
  h2, h3 { break-after: avoid; }
  .scroll { overflow: visible; }
  table { font-size: 8.5pt; }
  th, td { padding: 3px 5px; }
  code { font-size: 8pt; }
  .cards { grid-template-columns: repeat(5, 1fr); }
  #next-steps { break-inside: avoid; }
  footer { break-before: avoid; margin-top: 16px; }
  thead { display: table-header-group; }
  tr, .card, .notice { break-inside: avoid; }
  th, tr.total td, .notice, nav.toc { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
"""
