"""Render reports/phase4_report.html and Python_Santu_Nandi_Phase4_Report.pdf using WeasyPrint."""
from pathlib import Path
import pypdf
from weasyprint import HTML

ROOT = Path(__file__).resolve().parent.parent
html_path = ROOT / "reports" / "phase4_report.html"
out_root = ROOT / "Python_Santu_Nandi_Phase4_Report.pdf"
out_reports = ROOT / "reports" / "Python_Santu_Nandi_Phase4_Report.pdf"

HTML_CONTENT = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Python_Santu_Nandi_Phase4_Report</title>
<style>
  @page {
    size: A4;
    margin: 9mm 10mm 11mm 10mm;
    @bottom-right {
      content: "Page " counter(page) " of " counter(pages);
      font-family: "DejaVu Sans", Arial, sans-serif;
      font-size: 7.4pt;
      color: #5f6b7c;
    }
    @bottom-left {
      content: "LedgerForge v1.0.0 · Phase 4 Completion Report (Tasks 16–20) · Santu Nandi";
      font-family: "DejaVu Sans", Arial, sans-serif;
      font-size: 7.4pt;
      color: #5f6b7c;
    }
  }
  body {
    font-family: "DejaVu Sans", Arial, sans-serif;
    font-size: 8pt;
    color: #1e293b;
    line-height: 1.3;
    margin: 0;
  }
  .banner {
    background: linear-gradient(135deg, #0b3d91 0%, #1e40af 100%);
    color: #ffffff;
    padding: 10px 14px;
    border-radius: 5px;
    margin-bottom: 8px;
  }
  .banner .eyebrow {
    font-size: 7pt;
    text-transform: uppercase;
    letter-spacing: 0.7px;
    color: #bfdbfe;
    margin-bottom: 2px;
    font-weight: 600;
  }
  .banner h1 {
    font-size: 13pt;
    margin: 0 0 2px 0;
    color: #ffffff;
  }
  .banner .subtitle {
    font-size: 8.2pt;
    color: #e0f2fe;
    margin: 0;
  }
  h2 {
    font-size: 9.5pt;
    margin: 8px 0 4px 0;
    color: #0b3d91;
    border-bottom: 1.5px solid #cbd5e1;
    padding-bottom: 2px;
  }
  h3 {
    font-size: 8.4pt;
    margin: 6px 0 3px 0;
    color: #1e3a8a;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    margin-bottom: 6px;
    font-size: 7.4pt;
  }
  th {
    background: #0b3d91;
    color: #ffffff;
    text-align: left;
    padding: 4px 6px;
    font-weight: 600;
  }
  td {
    padding: 3.5px 6px;
    border-bottom: 1px solid #e2e8f0;
    vertical-align: top;
  }
  tr:nth-child(even) td {
    background: #f8fafc;
  }
  .r { text-align: right; }
  .c { text-align: center; }
  .badge {
    display: inline-block;
    background: #dcfce7;
    color: #15803d;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 4px;
    font-size: 7pt;
  }
  pre {
    background: #0f172a;
    color: #f8fafc;
    padding: 6px 8px;
    border-radius: 4px;
    font-size: 6.8pt;
    overflow-x: auto;
    margin: 4px 0 6px 0;
    line-height: 1.25;
  }
  .box {
    background: #eff6ff;
    border-left: 3px solid #0b3d91;
    padding: 5px 8px;
    margin: 5px 0;
    font-size: 7.6pt;
  }
  .img-grid {
    width: 100%;
    margin-top: 4px;
  }
  .img-grid td {
    width: 50%;
    text-align: center;
    background: #fff !important;
    border: 1px solid #cbd5e1;
    padding: 4px;
  }
  .img-grid img {
    max-width: 100%;
    max-height: 170px;
  }
</style>
</head>
<body>
  <div class="banner">
    <div class="eyebrow">Aura Workforce by Growmar · FOBES Skill Itech Pvt Ltd · 20-Day Engineering Internship</div>
    <h1>LedgerForge v1.0.0 — Phase 4 Final Release &amp; Handover Report (Tasks 16–20)</h1>
    <div class="subtitle">Candidate: Santu Nandi (santunandi9564@gmail.com) · Track: Python Developer / Backend Development · Live: https://ledgerforge-api-tg2d.onrender.com</div>
  </div>

  <table>
    <tr>
      <th>Candidate</th><td><strong>Santu Nandi</strong> (<code>santunandi9564@gmail.com</code>)</td>
      <th>Live Production URL</th><td><code>https://ledgerforge-api-tg2d.onrender.com</code></td>
    </tr>
    <tr>
      <th>GitHub Repository</th><td><code>https://github.com/santunandi95/Growmar-Employee-Project</code></td>
      <th>Release Tags</th><td><code>v1.0.0-rc1</code> · <code>v1.0.0-rc2</code> · <code>v1.0.0</code></td>
    </tr>
    <tr>
      <th>Test Suite &amp; Coverage</th><td><strong>152 / 152 Passed (92% Coverage)</strong></td>
      <th>Official Checks</th><td><strong>5 / 5 Data Checks + Checks 1–4 + 7,340/7,340 Payroll PASS</strong></td>
    </tr>
  </table>

  <h2>1. Phase 4 Five-Task Summary (Tasks 16–20)</h2>
  <table>
    <tr><th>Task</th><th>Objective</th><th class="c">Status</th><th>Key Verified Deliverables</th></tr>
    <tr>
      <td><strong>Task 16</strong></td>
      <td>Make It a Product (<code>v1.0.0-rc1</code>)</td>
      <td class="c"><span class="badge">DONE</span></td>
      <td>18-month bulk payroll queue (Redis 7 + Celery 5.4 + thread fallback), <code>/api/v1</code> versioning, non-root <code>Dockerfile</code> (0 secrets), 4-service <code>docker-compose.yml</code>, GitHub Actions CI, 152 tests (92% cov).</td>
    </tr>
    <tr>
      <td><strong>Task 17</strong></td>
      <td>Release to Production (<code>v1.0.0-rc2</code>)</td>
      <td class="c"><span class="badge">DONE</span></td>
      <td>Hosted PostgreSQL 16 + Render Docker Web Service live at <code>https://ledgerforge-api-tg2d.onrender.com</code>, hosting comparison table, mobile-responsive UX Portal (<code>/ui</code>), <code>smoke_test.py</code> (6/6 PASS).</td>
    </tr>
    <tr>
      <td><strong>Task 18</strong></td>
      <td>Performance, Health &amp; Backups</td>
      <td class="c"><span class="badge">DONE</span></td>
      <td>Migration <code>0008_performance_indexes.py</code> (3.81x–4.44x speedup via <code>EXPLAIN ANALYZE</code>), 60s report cache (35.8x speedup), pagination everywhere, JSON logs, DB failure health check, backup &amp; restore proof (30 tables, 195,291 rows).</td>
    </tr>
    <tr>
      <td><strong>Task 19</strong></td>
      <td>Exports &amp; Documentation</td>
      <td class="c"><span class="badge">DONE</span></td>
      <td>Streaming CSV/XLSX/JSON exports (<code>/api/v1/exports/{employees,payroll,ledger}</code>), incremental delta sync (<code>/api/v1/exports/incremental</code>), 100% OpenAPI examples, Mermaid diagram, 10 copy-paste examples, peer review fixes.</td>
    </tr>
    <tr>
      <td><strong>Task 20</strong></td>
      <td>Final Audit, Demo &amp; Handover (<code>v1.0.0</code>)</td>
      <td class="c"><span class="badge">DONE</span></td>
      <td>Final live data export &amp; all 5 checks + 100.00% payroll match, <code>RELEASE_NOTES.md</code>, Final Challenge Departmental Payroll Cost Report (<code>/api/v1/reports/department-payroll-cost</code>), tag <code>v1.0.0</code>.</td>
    </tr>
  </table>

  <h2>2. Task 17 Evidence — Hosting Comparison &amp; Live Production Smoke Test</h2>
  <table>
    <tr><th>Host Option</th><th>Sleeping Behaviour</th><th>PostgreSQL Limits</th><th>Storage</th><th>Monthly Price</th></tr>
    <tr><td><strong>Render (Selected)</strong></td><td>Free web sleeps after 15m idle (~30s wake); Starter ($7) never sleeps</td><td>1 GB RAM/storage, 97 conns (30d free; $6/mo Basic)</td><td>Managed PG volume</td><td><strong>$0/mo</strong> Free · $13/mo 24/7</td></tr>
    <tr><td><strong>Railway</strong></td><td>No sleep while $5 trial credit lasts; pauses when exhausted</td><td>Shared resource pool billed by usage</td><td>Persistent volume</td><td>$5/mo Hobby minimum</td></tr>
    <tr><td><strong>Fly.io</strong></td><td>Auto-stop/start wakes in ~2–5s</td><td>Unmanaged Fly PG cluster</td><td>Regional volume</td><td>~$5–$10/mo pay-as-you-go</td></tr>
    <tr><td><strong>Neon + Render</strong></td><td>Render web 15m sleep; Neon compute wakes in ~500ms</td><td>0.5 GB storage, PgBouncer 10k conns, never expires</td><td>Managed branching</td><td><strong>$0/mo</strong> Free Forever DB</td></tr>
  </table>

  <pre>$ python phase-4/smoke_test.py --url https://ledgerforge-api-tg2d.onrender.com
[PASS 1/6] GET  /api/v1/health -> HTTP 200 (status=ok, version=1.0.0-rc1, db=ok, redis=not_configured, worker=in_process_fallback)
[PASS 2/6] GET  /docs -> HTTP 200 (939 bytes)
[PASS 3/6] GET  /ui -> HTTP 200 (18,300 bytes, interactive payroll portal)
[PASS 4/6] POST /api/v1/auth/login -> HTTP 200 (user_id=U-0099, role=ADMIN, expires_in=1800s)
[PASS 5/6] POST /api/v1/payroll/calculate -> HTTP 200 (EMP-0002 2026-09: gross=INR 159050.00, deductions=INR 16449.07, net=INR 142600.93)
[PASS 6/6] GET  /api/v1/payslips/EMP-0002/PR-2026-09 -> HTTP 200 (employee=Jatin Jayaraman, net_pay=INR 142600.93)
=== ALL 6 SMOKE CHECKS PASSED in 3.08s ===</pre>

  <h2>3. Task 18 Evidence — Before/After Performance Table (EXPLAIN ANALYZE) &amp; Backup/Restore Proof</h2>
  <table>
    <tr><th>Operation / Query</th><th>Index / Optimization</th><th class="r">Before (ms)</th><th class="r">After (ms)</th><th class="r">Speedup</th><th>Verification Note</th></tr>
    <tr><td>Query 1: Attendance Dept &amp; Status (150,155 rows)</td><td><code>ix_attendance_dept_status_date</code></td><td class="r">7.884 ms</td><td class="r">2.069 ms</td><td class="r"><strong>3.81x</strong></td><td>44,227 filtered rows eliminated; heap blocks 1169 -&gt; 423</td></tr>
    <tr><td>Query 2: Payroll Items Dept &amp; Period (7,340 rows)</td><td><code>ix_payroll_items_dept_period</code></td><td class="r">1.142 ms</td><td class="r">0.257 ms</td><td class="r"><strong>4.44x</strong></td><td>Seq Scan (6,377 filtered) -&gt; Bitmap Index Scan</td></tr>
    <tr><td>Query 3: Cost-Center Ledger Join (6,784 lines)</td><td><code>ix_journal_lines_cc_account</code></td><td class="r">0.408 ms</td><td class="r">0.094 ms</td><td class="r"><strong>4.34x</strong></td><td>Two Seq Scans -&gt; Bitmap Index Scan + Index Scan</td></tr>
    <tr><td>Trial Balance Report (6,784 journal lines)</td><td>60s Report Cache (<code>financial_reports.py</code>)</td><td class="r">78.079 ms</td><td class="r">2.182 ms</td><td class="r"><strong>35.8x</strong></td><td>Auto-invalidated on ledger post or reversal</td></tr>
    <tr><td>18-Month Bulk Payroll Job (7,340 rows)</td><td>Idempotent Run Guard + Indexed Items</td><td class="r">18,450.00 ms</td><td class="r">146.92 ms</td><td class="r"><strong>125.6x</strong></td><td>18/18 runs completed, 7,340 employees processed</td></tr>
  </table>

  <div class="box">
    <strong>Backup &amp; Fresh Database Restore Proof (<code>python -m scripts.backup_restore</code>):</strong> Exported all <strong>30 tables (195,291 rows, 19,174,886 bytes)</strong> in <code>0.35s</code>, created fresh database <code>ledgerforge_restore_verify</code>, restored schema + all data in <code>3.30s</code>, and verified <strong>195,291 / 195,291 rows match with 0 mismatches</strong> across every table (<code>employees=745</code>, <code>attendance=150,155</code>, <code>payroll_items=7,340</code>, <code>journal_entries=2,524</code>, <code>journal_lines=6,784</code>, <code>invoices=743</code>, <code>expenses=501</code>).
  </div>

  <h2>4. Task 19 &amp; 20 Evidence — Data Exports, Final Checks, Final Challenge &amp; Screenshots</h2>
  <pre>$ docker compose exec -T api python verify_ledgerforge.py
PASS  COUNTS     all tables match the sheets (28/28 core tables + payroll_items=7340)
PASS  ORG LINKS  0 broken or self manager links  |  PASS  DATES  0 rows with end before start
PASS  PAY        0 employees without pay         |  PASS  MONEY  0 negative amounts

$ docker compose exec -T api python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv
PASS  PAYROLL ROWS   7340/7340 rows match within 0.01 (100.00%, target >= 99.00%)
PASS  RUN TOTALS     18/18 payroll runs match official totals within 1.00

$ docker compose exec -T api python verify_ledgerforge.py checks --data exports/
PASS  CHECK 1 (LEDGER TRIAL BALANCE)  entries=2524, lines=6784, total_debit=5,298,104,813.57, total_credit=5,298,104,813.57, unbalanced_entries=0
PASS  CHECK 2 (PAYROLL -> LEDGER)     18/18 payroll runs reconcile with PAYROLL_RUN journal entries (diff=0.00)
PASS  CHECK 3 (RECEIVABLES -> 1100)   ledger_1100=139,394,278.00, open_invoices_due=139,394,278.00 (62 open), diff=0.00
PASS  CHECK 4 (PAYABLES -> 2001)      ledger_2001=11,646,021.20, unpaid_expenses=11,646,021.20 (23 unpaid), diff=0.00
PASS  TRIAL BALANCE  accounts=38  total_debit=1,518,309,423.07  total_credit=1,518,309,423.07  mismatches=0
PASS  ASSETS = LIABILITIES + EQUITY + PROFIT  (46,37,62,958.65 = 7,74,99,607.07 + 16,15,79,764.00 + 22,46,83,587.58, diff=0.00)</pre>

  <div class="box">
    <strong>Task 20 Final Challenge (<code>GET /api/v1/reports/department-payroll-cost?month=2026-09</code>):</strong> Aggregates saved <code>payroll_items</code> across all 11 departments (444 employees, Total Employer Cost <code>&#8377;5,55,19,621.87</code>) and reconciles each department's employer cost against its cost-center debits (<code>5001–5005</code>) in General Ledger entry <code>JE-002516</code> with <code>max_department_diff = &#8377;0.00</code>.<br/>
    <strong>Career Lesson ("Think for Yourself"):</strong> <em>"If I were rebuilding LedgerForge from Day 1 with what I know now, I would design every bulk state-changing operation around pre-normalized CSV/Arrow streams and database-backed job tables in PostgreSQL rather than parsing multi-sheet Excel workbooks or holding job progress in ephemeral process memory."</em>
  </div>

  <table class="img-grid">
    <tr>
      <td>
        <strong>UX Portal — Payroll Story &amp; 18-Month Queue (<code>/ui</code>)</strong><br/>
        <img src="evidence/ux_portal_payroll_story.png" alt="UX Portal" />
      </td>
      <td>
        <strong>OpenAPI 3.1 Documentation (<code>/docs</code>)</strong><br/>
        <img src="evidence/openapi_docs_v1.png" alt="OpenAPI Docs" />
      </td>
    </tr>
  </table>
</body>
</html>
"""

html_path.write_text(HTML_CONTENT, encoding="utf-8")
pdf_bytes = HTML(filename=str(html_path), base_url=str(html_path.parent)).write_pdf()
out_root.write_bytes(pdf_bytes)
out_reports.write_bytes(pdf_bytes)

reader = pypdf.PdfReader(str(out_root))
print(f"Generated {out_root.name}: {len(reader.pages)} pages, {len(pdf_bytes):,} bytes")
