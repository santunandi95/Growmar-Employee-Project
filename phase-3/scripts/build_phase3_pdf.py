"""Render reports/phase3_report.html into Python_Santu_Nandi_Phase3_Report.pdf using WeasyPrint."""
from pathlib import Path
import pypdf
from weasyprint import HTML

ROOT = Path(__file__).resolve().parent.parent
html_path = ROOT / "reports" / "phase3_report.html"
out_root = ROOT / "Python_Santu_Nandi_Phase3_Report.pdf"
out_reports = ROOT / "reports" / "Python_Santu_Nandi_Phase3_Report.pdf"

pdf_bytes = HTML(filename=str(html_path), base_url=str(html_path.parent)).write_pdf()
out_root.write_bytes(pdf_bytes)
out_reports.write_bytes(pdf_bytes)

reader = pypdf.PdfReader(str(out_root))
print(f"Generated {out_root.name}: {len(reader.pages)} pages, {len(pdf_bytes):,} bytes")
