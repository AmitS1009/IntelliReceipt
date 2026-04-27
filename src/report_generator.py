"""
report_generator.py
===================
HTML report generator for the Receipt OCR Pipeline.

Produces a beautiful dark-mode dashboard at outputs/report.html showing:
  - Summary statistics cards
  - Per-store spend chart (pure CSS bar chart)
  - Searchable / filterable receipt table
  - Confidence score badges
  - Flagged receipts highlight
"""

import json
from pathlib import Path
from typing import Optional
import html as html_lib


def _conf_badge(conf: float) -> str:
    """Return HTML badge for a confidence score."""
    if conf is None:
        conf = 0.0
    pct = int(conf * 100)
    if pct >= 80:
        cls = "badge-high"
    elif pct >= 60:
        cls = "badge-mid"
    else:
        cls = "badge-low"
    return f'<span class="badge {cls}">{pct}%</span>'


def _escape(value) -> str:
    if value is None:
        return '<span class="null">—</span>'
    return html_lib.escape(str(value))


def _field_cell(field: dict) -> str:
    """Render a field dict as table cell with value + badge."""
    if not isinstance(field, dict):
        return _escape(field)
    value = field.get("value")
    conf  = field.get("confidence", 0.0)
    flagged = field.get("flagged", False)
    flag_cls = " flagged" if flagged else ""
    return f'<span class="field-val{flag_cls}">{_escape(value)}</span> {_conf_badge(conf)}'


def generate_html_report(json_dir: str, summary: dict, output_path: str) -> None:
    """
    Generate an HTML dashboard report.

    Args:
        json_dir:     Directory containing per-receipt JSON files.
        summary:      Summary dict from summarizer.generate_summary()
        output_path:  Output path for the HTML file.
    """
    json_path = Path(json_dir)
    json_files = sorted(json_path.glob("*.json"))

    # Load receipt data
    receipts = []
    for jf in json_files:
        try:
            with open(jf, "r", encoding="utf-8") as f:
                receipts.append(json.load(f))
        except Exception:
            pass

    # ── Summary stats ─────────────────────────────────────────────────────────
    s = summary.get("summary", {})
    avg_conf = summary.get("average_confidence_scores", {})
    spend_stores = summary.get("spend_per_store", [])[:15]
    quality = summary.get("quality_report", {})

    total_spend = s.get("total_spend", 0)
    num_processed = s.get("num_receipts_processed", 0)
    num_txn = s.get("num_transactions_with_total", 0)
    num_failed = s.get("num_receipts_failed", 0)
    avg_txn = s.get("average_transaction_value", 0)
    overall_avg_conf = avg_conf.get("overall", 0)

    # ── Store chart ────────────────────────────────────────────────────────────
    max_store_spend = max((x["total_spend"] for x in spend_stores), default=1)

    store_bars_html = ""
    for sp in spend_stores:
        pct = (sp["total_spend"] / max_store_spend) * 100 if max_store_spend > 0 else 0
        store_bars_html += f"""
        <div class="bar-row">
          <div class="bar-label" title="{_escape(sp['store'])}">{_escape(sp['store'][:22])}</div>
          <div class="bar-track"><div class="bar-fill" style="width:{pct:.1f}%"></div></div>
          <div class="bar-value">${sp['total_spend']:,.2f} ({sp['transaction_count']})</div>
        </div>"""

    # ── Receipt rows ───────────────────────────────────────────────────────────
    rows_html = ""
    for r in receipts:
        image = r.get("image", "")
        store = r.get("store_name", {})
        date  = r.get("date", {})
        total = r.get("total_amount", {})
        items = r.get("items", [])
        conf  = r.get("overall_confidence", 0.0)
        flags = r.get("low_confidence_flags", [])
        error = r.get("error", "")
        engine = r.get("ocr_engine", "—")

        row_cls = "row-error" if error else ("row-flagged" if flags else "")
        items_count = len(items)

        # Items tooltip
        items_tip = ""
        if items:
            items_tip = "; ".join(f"{i.get('name','?')} ${i.get('price','?')}" for i in items[:5])
            if len(items) > 5:
                items_tip += f" (+{len(items)-5} more)"

        error_cell = f'<span class="error-msg">{_escape(error)}</span>' if error else ""
        flags_cell = ' '.join(f'<span class="flag-tag">{f}</span>' for f in flags) if flags else ""

        rows_html += f"""
        <tr class="{row_cls}" data-store="{_escape(store.get('value','') if isinstance(store,dict) else '')}">
          <td class="col-img">{_escape(image)}</td>
          <td>{_field_cell(store)}</td>
          <td>{_field_cell(date)}</td>
          <td>{_field_cell(total)}</td>
          <td><span class="items-count" title="{html_lib.escape(items_tip)}">{items_count}</span></td>
          <td>{_conf_badge(conf)}</td>
          <td><span class="engine-tag">{_escape(engine)}</span></td>
          <td>{flags_cell}{error_cell}</td>
        </tr>"""

    # ── Build HTML ────────────────────────────────────────────────────────────
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Receipt OCR Pipeline — Report</title>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
  <style>
    /* ── Reset & Base ───────────────────────────────────────────────────── */
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    :root {{
      --bg:       #0d1117;
      --surface:  #161b22;
      --surface2: #21262d;
      --border:   #30363d;
      --text:     #e6edf3;
      --text2:    #8b949e;
      --accent:   #58a6ff;
      --green:    #3fb950;
      --yellow:   #d29922;
      --red:      #f85149;
      --purple:   #bc8cff;
      --radius:   12px;
    }}
    html {{ font-size: 14px; scroll-behavior: smooth; }}
    body {{
      background: var(--bg);
      color: var(--text);
      font-family: 'Inter', system-ui, sans-serif;
      line-height: 1.6;
      min-height: 100vh;
    }}

    /* ── Header ─────────────────────────────────────────────────────────── */
    .header {{
      background: linear-gradient(135deg, #161b22 0%, #0d1117 50%, #161b22 100%);
      border-bottom: 1px solid var(--border);
      padding: 2rem 2.5rem 1.5rem;
      position: sticky;
      top: 0;
      z-index: 100;
      backdrop-filter: blur(8px);
    }}
    .header h1 {{
      font-size: 1.5rem;
      font-weight: 700;
      background: linear-gradient(90deg, #58a6ff, #bc8cff);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      background-clip: text;
      display: flex;
      align-items: center;
      gap: 0.6rem;
    }}
    .header .subtitle {{
      color: var(--text2);
      font-size: 0.85rem;
      margin-top: 0.25rem;
    }}

    /* ── Layout ─────────────────────────────────────────────────────────── */
    .container {{ max-width: 1400px; margin: 0 auto; padding: 2rem 2.5rem; }}

    /* ── Stats Grid ─────────────────────────────────────────────────────── */
    .stats-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: 1rem;
      margin-bottom: 2rem;
    }}
    .stat-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 1.25rem 1.5rem;
      transition: transform 0.2s, border-color 0.2s;
    }}
    .stat-card:hover {{ transform: translateY(-2px); border-color: var(--accent); }}
    .stat-card .label {{
      color: var(--text2);
      font-size: 0.78rem;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      margin-bottom: 0.4rem;
    }}
    .stat-card .value {{
      font-size: 1.8rem;
      font-weight: 700;
      font-family: 'JetBrains Mono', monospace;
      line-height: 1;
    }}
    .stat-card .sub {{ font-size: 0.78rem; color: var(--text2); margin-top: 0.3rem; }}
    .accent-blue  {{ color: var(--accent); }}
    .accent-green {{ color: var(--green); }}
    .accent-yellow {{ color: var(--yellow); }}
    .accent-red   {{ color: var(--red); }}
    .accent-purple {{ color: var(--purple); }}

    /* ── Section Headers ─────────────────────────────────────────────────── */
    .section-header {{
      font-size: 1rem;
      font-weight: 600;
      color: var(--text);
      margin: 2rem 0 1rem;
      padding-bottom: 0.5rem;
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      gap: 0.5rem;
    }}

    /* ── Store Chart ─────────────────────────────────────────────────────── */
    .chart-container {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 1.5rem;
      margin-bottom: 2rem;
    }}
    .bar-row {{
      display: grid;
      grid-template-columns: 180px 1fr 140px;
      align-items: center;
      gap: 0.75rem;
      margin-bottom: 0.6rem;
    }}
    .bar-label {{
      font-size: 0.78rem;
      color: var(--text2);
      text-align: right;
      font-family: 'JetBrains Mono', monospace;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}
    .bar-track {{
      background: var(--surface2);
      border-radius: 4px;
      height: 20px;
      overflow: hidden;
    }}
    .bar-fill {{
      height: 100%;
      background: linear-gradient(90deg, #1d4ed8, #3b82f6, #58a6ff);
      border-radius: 4px;
      transition: width 0.8s ease;
    }}
    .bar-value {{
      font-size: 0.78rem;
      font-family: 'JetBrains Mono', monospace;
      color: var(--text2);
    }}

    /* ── Confidence Grid ─────────────────────────────────────────────────── */
    .conf-grid {{
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 1rem;
      margin-bottom: 2rem;
    }}
    .conf-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 1rem 1.25rem;
      text-align: center;
    }}
    .conf-card .c-label {{ font-size: 0.75rem; color: var(--text2); margin-bottom: 0.4rem; }}
    .conf-card .c-value {{ font-size: 1.4rem; font-weight: 700; }}
    .conf-card .c-bar {{
      background: var(--surface2);
      border-radius: 4px;
      height: 4px;
      margin-top: 0.5rem;
      overflow: hidden;
    }}
    .conf-card .c-bar-fill {{ height: 100%; border-radius: 4px; }}

    /* ── Search & Filter ─────────────────────────────────────────────────── */
    .controls {{
      display: flex;
      gap: 0.75rem;
      margin-bottom: 1rem;
      flex-wrap: wrap;
    }}
    .search-input {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      color: var(--text);
      font-size: 0.85rem;
      padding: 0.5rem 1rem;
      flex: 1;
      min-width: 200px;
      outline: none;
      transition: border-color 0.2s;
      font-family: inherit;
    }}
    .search-input:focus {{ border-color: var(--accent); }}
    .filter-btn {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      color: var(--text2);
      font-size: 0.8rem;
      padding: 0.5rem 1rem;
      cursor: pointer;
      transition: all 0.2s;
      font-family: inherit;
    }}
    .filter-btn:hover {{ border-color: var(--accent); color: var(--accent); }}
    .filter-btn.active {{ background: var(--accent); border-color: var(--accent); color: #000; }}

    /* ── Table ───────────────────────────────────────────────────────────── */
    .table-wrapper {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      overflow: hidden;
      overflow-x: auto;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.82rem; }}
    thead th {{
      background: var(--surface2);
      color: var(--text2);
      font-weight: 500;
      font-size: 0.75rem;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      padding: 0.75rem 1rem;
      text-align: left;
      border-bottom: 1px solid var(--border);
      white-space: nowrap;
    }}
    tbody tr {{
      border-bottom: 1px solid var(--border);
      transition: background 0.15s;
    }}
    tbody tr:last-child {{ border-bottom: none; }}
    tbody tr:hover {{ background: var(--surface2); }}
    tbody td {{
      padding: 0.65rem 1rem;
      vertical-align: middle;
    }}
    .col-img {{ font-family: 'JetBrains Mono', monospace; font-size: 0.72rem; color: var(--text2); max-width: 180px; word-break: break-all; }}
    .null {{ color: var(--text2); font-style: italic; }}
    .field-val.flagged {{ color: var(--yellow); }}

    /* ── Badges ──────────────────────────────────────────────────────────── */
    .badge {{
      display: inline-block;
      padding: 0.15rem 0.45rem;
      border-radius: 4px;
      font-size: 0.7rem;
      font-weight: 600;
      font-family: 'JetBrains Mono', monospace;
    }}
    .badge-high  {{ background: rgba(63,185,80,.15);  color: var(--green);  }}
    .badge-mid   {{ background: rgba(210,153,34,.15); color: var(--yellow); }}
    .badge-low   {{ background: rgba(248,81,73,.15);  color: var(--red);    }}
    .engine-tag  {{
      display: inline-block;
      padding: 0.1rem 0.4rem;
      background: rgba(88,166,255,.1);
      border: 1px solid rgba(88,166,255,.3);
      border-radius: 4px;
      font-size: 0.68rem;
      color: var(--accent);
      font-family: 'JetBrains Mono', monospace;
    }}
    .flag-tag {{
      display: inline-block;
      padding: 0.1rem 0.35rem;
      background: rgba(210,153,34,.12);
      border: 1px solid rgba(210,153,34,.3);
      border-radius: 4px;
      font-size: 0.66rem;
      color: var(--yellow);
      margin-right: 0.2rem;
    }}
    .error-msg {{ font-size: 0.72rem; color: var(--red); }}
    .items-count {{
      display: inline-block;
      background: var(--surface2);
      border-radius: 50%;
      width: 22px;
      height: 22px;
      text-align: center;
      line-height: 22px;
      font-size: 0.72rem;
      font-weight: 600;
      color: var(--text2);
    }}

    /* ── Row states ──────────────────────────────────────────────────────── */
    .row-error   {{ opacity: 0.65; }}
    .row-flagged {{ border-left: 2px solid var(--yellow); }}

    /* ── Footer ──────────────────────────────────────────────────────────── */
    .footer {{
      text-align: center;
      color: var(--text2);
      font-size: 0.75rem;
      padding: 2rem;
      border-top: 1px solid var(--border);
      margin-top: 3rem;
    }}
    .hidden {{ display: none !important; }}
  </style>
</head>
<body>

<header class="header">
  <h1>🧾 Receipt OCR Pipeline — Results Report</h1>
  <p class="subtitle">Confidence-aware structured extraction from {num_processed} receipt images</p>
</header>

<div class="container">

  <!-- ── Stats Cards ──────────────────────────────────────────────────── -->
  <div class="stats-grid">
    <div class="stat-card">
      <div class="label">Total Spend</div>
      <div class="value accent-green">${total_spend:,.2f}</div>
      <div class="sub">across {num_txn} transactions</div>
    </div>
    <div class="stat-card">
      <div class="label">Receipts Processed</div>
      <div class="value accent-blue">{num_processed}</div>
      <div class="sub">{num_failed} failed / error</div>
    </div>
    <div class="stat-card">
      <div class="label">Avg Transaction</div>
      <div class="value accent-purple">${avg_txn:,.2f}</div>
      <div class="sub">per receipt with total</div>
    </div>
    <div class="stat-card">
      <div class="label">Overall Confidence</div>
      <div class="value accent-yellow">{overall_avg_conf:.0%}</div>
      <div class="sub">mean across all fields</div>
    </div>
    <div class="stat-card">
      <div class="label">Flagged Receipts</div>
      <div class="value accent-red">{quality.get('total_flagged_receipts', 0)}</div>
      <div class="sub">low-confidence fields</div>
    </div>
    <div class="stat-card">
      <div class="label">Unique Stores</div>
      <div class="value accent-blue">{len(spend_stores)}</div>
      <div class="sub">identified vendors</div>
    </div>
  </div>

  <!-- ── Confidence Breakdown ─────────────────────────────────────────── -->
  <div class="section-header">📊 Average Field Confidence</div>
  <div class="conf-grid">
    {_conf_section("Store Name",    avg_conf.get('store_name', 0))}
    {_conf_section("Date",         avg_conf.get('date', 0))}
    {_conf_section("Total Amount", avg_conf.get('total_amount', 0))}
    {_conf_section("Overall",      avg_conf.get('overall', 0))}
  </div>

  <!-- ── Store Spend Chart ─────────────────────────────────────────────── -->
  <div class="section-header">🏪 Spend Per Store</div>
  <div class="chart-container">
    {store_bars_html if store_bars_html else '<p style="color:var(--text2);text-align:center;padding:1rem">No store data available</p>'}
  </div>

  <!-- ── Receipt Table ─────────────────────────────────────────────────── -->
  <div class="section-header">📋 Receipt Details</div>

  <div class="controls">
    <input class="search-input" id="searchInput" type="text" placeholder="🔍  Search by filename, store, date..." oninput="filterTable()">
    <button class="filter-btn" id="btnAll"     onclick="setFilter('all')"     >All ({len(receipts)})</button>
    <button class="filter-btn" id="btnFlagged" onclick="setFilter('flagged')" >⚑ Flagged</button>
    <button class="filter-btn" id="btnErrors"  onclick="setFilter('errors')"  >✗ Errors</button>
    <button class="filter-btn" id="btnGood"    onclick="setFilter('good')"    >✓ High Confidence</button>
  </div>

  <div class="table-wrapper">
    <table id="receiptTable">
      <thead>
        <tr>
          <th>Image</th>
          <th>Store / Vendor</th>
          <th>Date</th>
          <th>Total Amount</th>
          <th>Items</th>
          <th>Confidence</th>
          <th>Engine</th>
          <th>Flags / Notes</th>
        </tr>
      </thead>
      <tbody id="tableBody">
        {rows_html}
      </tbody>
    </table>
  </div>

</div>

<footer class="footer">
  Receipt OCR Pipeline &nbsp;·&nbsp; Generated with Python + Tesseract OCR + EasyOCR
</footer>

<script>
  let currentFilter = 'all';

  function setFilter(f) {{
    currentFilter = f;
    document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
    document.getElementById('btn' + f.charAt(0).toUpperCase() + f.slice(1)).classList.add('active');
    filterTable();
  }}

  function filterTable() {{
    const q = document.getElementById('searchInput').value.toLowerCase();
    const rows = document.querySelectorAll('#tableBody tr');
    rows.forEach(row => {{
      const text = row.textContent.toLowerCase();
      const isFlagged = row.classList.contains('row-flagged');
      const isError   = row.classList.contains('row-error');

      let show = text.includes(q);
      if (show) {{
        if (currentFilter === 'flagged') show = isFlagged;
        if (currentFilter === 'errors')  show = isError;
        if (currentFilter === 'good')    show = !isFlagged && !isError;
      }}
      row.classList.toggle('hidden', !show);
    }});
  }}

  // Initialise
  document.getElementById('btnAll').classList.add('active');

  // Animate bars on load
  document.querySelectorAll('.bar-fill').forEach(b => {{
    const w = b.style.width;
    b.style.width = '0%';
    setTimeout(() => {{ b.style.width = w; }}, 100);
  }});
</script>
</body>
</html>"""

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)


def _conf_section(label: str, conf: float) -> str:
    """Generate an individual confidence card."""
    pct = int(conf * 100)
    if pct >= 80:
        color = "#3fb950"
    elif pct >= 60:
        color = "#d29922"
    else:
        color = "#f85149"
    return f"""
    <div class="conf-card">
      <div class="c-label">{html_lib.escape(label)}</div>
      <div class="c-value" style="color:{color}">{pct}%</div>
      <div class="c-bar"><div class="c-bar-fill" style="width:{pct}%;background:{color}"></div></div>
    </div>"""
