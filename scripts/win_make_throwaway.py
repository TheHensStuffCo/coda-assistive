"""Create throwaway test files for the Windows live checks (never touches user documents).

Run with a Python that has python-docx available (dev-only helper, not a runtime dependency).
"""
import base64
import os
from pathlib import Path

OUT = Path(os.environ.get("TEMP", "/tmp")) / "coda-win-check"
OUT.mkdir(parents=True, exist_ok=True)

(OUT / "throwaway.txt").write_bytes(b"Coda throwaway test line 12345.\r\n")
(OUT / "throwaway-lines.txt").write_bytes(
    b"Coda throwaway line one.\r\nCoda throwaway line two.\r\n")
(OUT / "throwaway-textbox.html").write_text(
    "<!doctype html><html><head><meta charset='utf-8'><title>Coda web text box</title></head><body>\n"
    "<h1>Coda throwaway text box</h1>\n"
    "<textarea id='t' rows='6' cols='50' aria-label='Throwaway text box' autofocus>"
    "Coda throwaway line one.\nCoda throwaway line two.\n</textarea>\n"
    "<script>\n"
    "function rep(){var t=document.getElementById('t');"
    "document.title='Coda web text box | lines='+t.value.split('\\n').length"
    "+' | text='+JSON.stringify(t.value);}\n"
    "document.getElementById('t').addEventListener('input',rep);"
    "document.getElementById('t').addEventListener('keyup',rep);rep();\n"
    "</script>\n</body></html>\n", encoding="utf-8")
(OUT / "throwaway.rtf").write_text(
    r"{\rtf1\ansi Coda throwaway test line 12345.\par}", encoding="ascii")

(OUT / "throwaway.html").write_text(
    "<!doctype html><html><head><meta charset='utf-8'><title>Coda throwaway page</title></head><body>\n"
    "<h1>Coda throwaway page</h1>\n"
    "<p>Throwaway text for the Windows adapter check.</p>\n"
    "<textarea id='t' rows='6' cols='50' aria-label='Throwaway field' autofocus>"
    "Coda throwaway test line 12345.</textarea>\n"
    "<button type='button' onclick='return false;'>Save</button>"
    "<button type='button' onclick='return false;'>Cancel</button>\n"
    "</body></html>\n", encoding="utf-8")

# A web editor page: a contenteditable area with a bold word and two lines. A small script
# mirrors the live DOM into document.title so a check can read back the formatting state
# without any network or debugging port.
(OUT / "throwaway-web.html").write_text(
    "<!doctype html><html><head><meta charset='utf-8'><title>Coda web editor</title>"
    "<style>#ed{width:480px;min-height:120px;border:1px solid #888;padding:8px;font:16px sans-serif}</style>"
    "</head><body>\n"
    "<h1>Coda throwaway web editor</h1>\n"
    "<div id='ed' contenteditable='true' role='textbox' aria-label='Throwaway web editor'>"
    "<div>Line one</div><div><b>Bold word</b> plain tail</div></div>\n"
    "<script>\n"
    "function report(){var e=document.getElementById('ed');"
    "document.title='Coda web editor | bold='+e.querySelectorAll('b').length"
    "+' | divs='+e.querySelectorAll('div').length+' | text='+JSON.stringify(e.innerText);}\n"
    "document.getElementById('ed').addEventListener('input',report);"
    "document.getElementById('ed').addEventListener('keyup',report);report();\n"
    "</script>\n"
    "</body></html>\n", encoding="utf-8")

# A small valid PNG (1x1 light-blue dot), enough for a real inline picture in Word.
PNG_1x1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkqPz/HwAFswKTh1lXgAAAAABJRU5ErkJggg==")
png = OUT / "dot.png"
png.write_bytes(PNG_1x1)

from docx import Document          # noqa: E402
from docx.shared import Inches      # noqa: E402

doc = Document()
p = doc.add_paragraph()
run = p.add_run("Coda throwaway rich memo.")
run.bold = True
doc.add_paragraph("")
table = doc.add_table(rows=3, cols=2)
for r, (a, b) in enumerate([("Item", "Qty"), ("Widgets", "4"), ("Gadgets", "7")]):
    table.cell(r, 0).text = a
    table.cell(r, 1).text = b
doc.add_paragraph("")
doc.add_picture(str(png), width=Inches(0.5))
doc.add_paragraph("End of throwaway memo.")
docx = OUT / "throwaway-rich.docx"
doc.save(docx)

# A second throwaway Word document with no table and no picture.
plain = Document()
p1 = plain.add_paragraph()
r1 = p1.add_run("Coda throwaway plain memo.")
r1.bold = True
plain.add_paragraph("")
plain.add_paragraph("First paragraph of the throwaway memo.")
plain.add_paragraph("End of throwaway memo.")
plain.save(OUT / "throwaway-plain.docx")

for f in sorted(OUT.iterdir()):
    print(f.name, f.stat().st_size)
