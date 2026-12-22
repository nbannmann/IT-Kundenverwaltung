from pathlib import Path

from docx import Document

p = Path(__file__).resolve().parents[1] / "data" / "templates" / "vorlage_referenz.docx"
d = Document(str(p))
print("=== PARAS ===")
for i, para in enumerate(d.paragraphs):
    t = para.text.strip()
    if t:
        style = para.style.name if para.style else ""
        print(f"{i}|{style}|{t[:240]}")
print("=== TABLES", len(d.tables), "===")
for ti, table in enumerate(d.tables):
    print(f"--- table {ti} {len(table.rows)}x{len(table.columns)} ---")
    for ri, row in enumerate(table.rows):
        cells = [c.text.strip().replace("\n", " / ")[:100] for c in row.cells]
        print(f"  R{ri}: {cells}")
# sections / headers
for si, section in enumerate(d.sections):
    print(
        f"SECTION {si}: page={section.page_width.mm:.0f}x{section.page_height.mm:.0f}mm "
        f"margins L{section.left_margin.mm:.0f} R{section.right_margin.mm:.0f} "
        f"T{section.top_margin.mm:.0f} B{section.bottom_margin.mm:.0f}"
    )
