"""Inline stylesheet. Self-contained on purpose: no web fonts, images or imports.

Palette shared with the ERPwright site: white page, ink #0f172a, teal #0f5e59 on
#e6f4f2 for emphasis, amber for warnings, red for risk. The same in every branding
mode.
"""

CSS = """
:root {
  --ink: #0f172a; --ink2: #334155; --muted: #475569;
  --line: #cbd5e1; --line-soft: #e2e8f0; --soft: #f1f5f9;
  --accent: #0f5e59; --accent-ink: #0a4743; --accent-soft: #e6f4f2; --accent-line: #99d5cf;
  --warn-bg: #fffbeb; --warn-line: #f59e0b; --warn-ink: #78350f;
  --bad-bg: #fef2f2; --bad-line: #dc2626; --bad-ink: #991b1b;
  --sans: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0; padding: 28px 20px 48px; color: var(--ink); background: #fff;
  font: 15px/1.55 var(--sans);
}
main { max-width: 1040px; margin: 0 auto; }
h1 { font-size: 30px; line-height: 1.2; margin: 4px 0 6px; letter-spacing: -0.01em; }
h2 { font-size: 21px; line-height: 1.3; margin: 44px 0 14px; padding-bottom: 8px; border-bottom: 2px solid var(--accent-line); }
h3 { font-size: 16px; margin: 26px 0 8px; }
h4 { font-size: 14px; margin: 20px 0 6px; color: var(--ink2); }
p { margin: 8px 0; }
a { color: var(--accent); }
a:hover { color: var(--accent-ink); }
.meta, .muted { color: var(--muted); }
.small { font-size: 13px; }
strong { font-weight: 650; }

/* Header */
.brand { margin: 0; font-size: 12px; font-weight: 700; letter-spacing: 0.12em; text-transform: uppercase; color: var(--accent); }
.chips { margin: 10px 0 0; display: flex; flex-wrap: wrap; gap: 8px; }
.chip { display: inline-block; padding: 2px 11px; border: 1px solid var(--line); border-radius: 999px; background: var(--soft); font-size: 13px; font-weight: 600; color: var(--ink2); }
.chip.edition-enterprise { background: var(--accent-soft); border-color: var(--accent-line); color: var(--accent-ink); }
.chip.edition-unclear { background: var(--warn-bg); border-color: var(--warn-line); color: var(--warn-ink); }
nav.toc { margin: 18px 0 0; }
nav.toc ul { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 14px; }
nav.toc a { text-decoration: none; }
nav.toc a:hover { text-decoration: underline; }

/* At a glance */
.verdict { margin: 14px 0 18px; padding: 14px 18px; background: var(--accent-soft); border-left: 4px solid var(--accent); border-radius: 0 8px 8px 0; font-size: 17px; line-height: 1.6; }
.cards { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 0 0 20px; }
.card { border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; }
.card .label { color: var(--muted); font-size: 12px; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; }
.card .value { font-size: 28px; line-height: 1.2; font-weight: 650; margin: 2px 0; }
.card .value .of { font-size: 16px; font-weight: 500; color: var(--muted); }
.card .sub { color: var(--muted); font-size: 12.5px; }
.notice { border: 1px solid var(--warn-line); border-left-width: 4px; background: var(--warn-bg); color: var(--warn-ink); padding: 10px 16px; margin: 14px 0; border-radius: 4px; }
.notice ul { margin: 4px 0; padding-left: 18px; }
.notice p { margin: 2px 0; }
.key { margin: 10px 0 0; font-size: 12.5px; color: var(--muted); }
.key p { margin: 3px 0; }
.upgrade-glance { margin: 0 0 18px; padding: 10px 14px; background: var(--soft); border: 1px solid var(--line-soft); border-radius: 8px; line-height: 1.55; }
.empty-note { margin: 14px 0; padding: 12px 16px; border: 1px dashed var(--line); border-radius: 8px; color: var(--ink2); }

/* Tables */
.scroll { overflow-x: auto; -webkit-overflow-scrolling: touch; }
table { width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 13.5px; }
th, td { padding: 8px 10px; text-align: left; vertical-align: top; overflow-wrap: break-word; }
th { background: var(--soft); color: var(--ink2); font-weight: 650; font-size: 12.5px; border-bottom: 1px solid var(--line); }
td { border-bottom: 1px solid var(--line-soft); }
td:first-child { min-width: 8em; }
td.num, th.num { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
tr.total td { font-weight: 650; background: var(--soft); border-bottom: 1px solid var(--line); }
table.compact { font-size: 12.5px; }
table.compact th, table.compact td { padding: 5px 8px; }
table.strip td { vertical-align: middle; }
table.strip th { background: none; text-transform: uppercase; letter-spacing: 0.04em; font-size: 11.5px; color: var(--muted); }
.name { font-weight: 650; }
.area { color: var(--muted); font-size: 12.5px; }
code { font-family: var(--mono); font-size: 12px; color: var(--ink2); overflow-wrap: anywhere; }
ul.plain { margin: 0; padding-left: 16px; }
ul.plain li { margin: 1px 0; }
.volume { min-width: 150px; }
.bar { height: 10px; border-radius: 5px; background: var(--accent-soft); margin-bottom: 3px; overflow: hidden; }
.bar > span { display: block; height: 100%; background: var(--accent); border-radius: 5px; }

/* Badges */
.badge { display: inline-block; padding: 1px 9px; border: 1px solid var(--line); border-radius: 999px; background: var(--soft); color: var(--ink2); font-size: 12px; font-weight: 650; white-space: nowrap; line-height: 1.5; }
.badge.good { background: var(--accent-soft); border-color: var(--accent-line); color: var(--accent-ink); }
.badge.warn { background: var(--warn-bg); border-color: var(--warn-line); color: var(--warn-ink); }
.badge.bad { background: var(--bad-bg); border-color: var(--bad-line); color: var(--bad-ink); }

/* Charts */
figure.chart { margin: 20px 0; padding: 14px 16px 10px; border: 1px solid var(--line-soft); border-radius: 10px; }
figure.chart figcaption { margin-bottom: 10px; }
.chart-grid { display: grid; grid-template-columns: minmax(0, 480px) minmax(0, 1fr); gap: 8px 28px; align-items: start; }
.chart-svg { display: block; width: 100%; height: auto; max-width: 480px; }
.chart-wide .chart-svg { max-width: 640px; }
.chart-svg text { font-family: var(--sans); }
.c-name { font-size: 12.5px; font-weight: 650; fill: var(--ink); }
.c-value { font-size: 12.5px; fill: var(--ink2); }
.c-axis { font-size: 11.5px; fill: var(--muted); }
.c-inside { font-size: 13px; font-weight: 700; }
.axis { stroke: var(--line); stroke-width: 1; }
.grid { stroke: var(--line-soft); stroke-width: 1; }
.legend { list-style: none; margin: 0 0 8px; padding: 0; display: flex; flex-wrap: wrap; gap: 2px 16px; font-size: 12.5px; color: var(--ink2); }
.legend-wide { margin-top: 12px; gap: 4px 20px; font-size: 13.5px; }
.swatch { display: inline-block; width: 12px; height: 12px; margin-right: 6px; border-radius: 3px; vertical-align: -1px; }
.swatch.hatched { background: repeating-linear-gradient(45deg, var(--accent) 0 2px, var(--accent-soft) 2px 5px); }
.figure-total { margin: 0 0 10px; }
.figure-total strong { font-size: 28px; line-height: 1.2; }

/* Appendix */
.appendix-index { margin: 4px 0 8px; padding-left: 20px; columns: 2; column-gap: 32px; font-size: 14px; }
section.sub { margin-top: 8px; }
dl.glossary { margin: 8px 0; }
dl.glossary dt { font-weight: 650; margin-top: 12px; }
dl.glossary dd { margin: 2px 0 0; color: var(--ink2); }
ul.steps { padding-left: 20px; }
ul.steps li { margin: 4px 0; }
.disclaimer { font-weight: 600; }
.contact { margin-top: 14px; font-weight: 600; }

footer { margin-top: 44px; padding-top: 12px; border-top: 1px solid var(--line); color: var(--muted); font-size: 12.5px; }

@media (max-width: 860px) {
  .chart-grid { grid-template-columns: minmax(0, 1fr); }
  .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .appendix-index { columns: 1; }
}
@media (max-width: 560px) {
  body { padding: 18px 16px 36px; font-size: 14.5px; }
  h1 { font-size: 24px; }
  h2 { font-size: 19px; margin-top: 34px; }
  .verdict { font-size: 16px; padding: 12px 14px; }
  .card .value { font-size: 24px; }
  figure.chart { padding: 12px 12px 8px; }
  th, td { padding: 6px 8px; }
}

/* A4 on paper. The "At a glance" page ends the first sheet. */
@page { size: A4; margin: 12mm 12mm 14mm; }
@media print {
  body { padding: 0; font-size: 9.5pt; line-height: 1.45; }
  main { max-width: none; }
  nav.toc { display: none; }
  a { color: inherit; text-decoration: none; }
  h1 { font-size: 20pt; }
  h2 { font-size: 14pt; margin: 18pt 0 8pt; break-after: avoid; }
  h3 { font-size: 11pt; margin: 14pt 0 5pt; break-after: avoid; }
  h4 { font-size: 9.5pt; margin: 10pt 0 4pt; break-after: avoid; }
  #summary { break-after: page; }
  #summary h2 { margin-top: 12pt; }
  #appendix { break-before: page; }
  p.disclaimer { break-after: avoid; }
  .verdict { font-size: 11pt; padding: 8pt 12pt; margin: 8pt 0 10pt; }
  .cards { gap: 8px; margin-bottom: 10pt; }
  .card { padding: 7pt 9pt; }
  .card .value { font-size: 18pt; }
  .scroll { overflow: visible; }
  table { font-size: 8pt; }
  th, td { padding: 3px 5px; }
  table.strip td { padding: 4px 5px; }
  thead { display: table-header-group; }
  tr, .card, .notice, .verdict, .upgrade-glance, figure.chart, dl.glossary dt { break-inside: avoid; }
  figure.chart { margin: 10pt 0; padding: 8pt 10pt 4pt; }
  .chart-grid { grid-template-columns: minmax(0, 1fr); gap: 4px; }
  .chart-wide .chart-svg { max-width: 100%; }
  .legend-wide { font-size: 9pt; }
  footer { margin-top: 16pt; break-before: avoid; }
  .verdict, .card, .notice, .upgrade-glance, th, tr.total td, .badge, .chip, .bar, .bar > span, .swatch, .empty-note,
  .chart-svg { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
"""
