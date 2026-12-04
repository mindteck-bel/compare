#!/usr/bin/env python3
"""Generate small test fixtures (text PDF, image PDF, DOCX, EPUB, TXT)."""

from __future__ import annotations

import zipfile
from pathlib import Path

from docx import Document
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def write_txt():
    (ROOT / "left.txt").write_text(
        "Invoice total is 100 dollars.\nShip to Building O1 on Main Street!\n",
        encoding="utf-8",
    )
    (ROOT / "right.txt").write_text(
        "Invoice total is 150 dollars.\nShip to Building 01 on Main Street\n",
        encoding="utf-8",
    )


def write_docx():
    left = Document()
    left.add_heading("Service Agreement", level=1)
    left.add_paragraph("The client shall pay 100 dollars within 30 days.")
    left.add_paragraph("Notice may be sent to Building O1.")
    left.save(ROOT / "left.docx")

    right = Document()
    right.add_heading("Service Agreement", level=1)
    right.add_paragraph("The client shall pay 150 dollars within 30 days.")
    right.add_paragraph("Notice may be sent to Building 01.")
    right.save(ROOT / "right.docx")


def write_text_pdf():
    path = ROOT / "left_text.pdf"
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setFont("Helvetica", 14)
    c.drawString(72, 720, "Quarterly Report")
    c.setFont("Helvetica", 11)
    c.drawString(72, 690, "Revenue was 100 million in Q3.")
    c.drawString(72, 670, "Headcount remained at 42.")
    c.showPage()
    c.save()

    path = ROOT / "right_text.pdf"
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setFont("Helvetica", 14)
    c.drawString(72, 720, "Quarterly Report")
    c.setFont("Helvetica", 11)
    c.drawString(72, 690, "Revenue was 120 million in Q3.")
    c.drawString(72, 670, "Headcount remained at 42.")
    c.showPage()
    c.save()


def write_image_pdf():
    """Scanned-style PDF: page is a raster image with text drawn on it."""
    img = Image.new("RGB", (1200, 1600), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 40)
    except OSError:
        font = ImageFont.load_default()
    draw.text((80, 120), "Scanned Contract", fill="black", font=font)
    draw.text((80, 220), "Party A pays 100 dollars.", fill="black", font=font)
    draw.text((80, 300), "Office at Building O1.", fill="black", font=font)
    img_path = ROOT / "_scan_left.png"
    img.save(img_path)

    # Embed image into a single-page PDF without a text layer via reportlab
    path = ROOT / "left_scanned.pdf"
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.drawImage(str(img_path), 0, 0, width=612, height=792)
    c.showPage()
    c.save()

    img2 = Image.new("RGB", (1200, 1600), "white")
    draw = ImageDraw.Draw(img2)
    draw.text((80, 120), "Scanned Contract", fill="black", font=font)
    draw.text((80, 220), "Party A pays 150 dollars.", fill="black", font=font)
    draw.text((80, 300), "Office at Building 01.", fill="black", font=font)
    img_path2 = ROOT / "_scan_right.png"
    img2.save(img_path2)
    path = ROOT / "right_scanned.pdf"
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.drawImage(str(img_path2), 0, 0, width=612, height=792)
    c.showPage()
    c.save()


def write_epub():
    def build(path: Path, amount: str, building: str):
        # Minimal EPUB2
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
            z.writestr(
                "META-INF/container.xml",
                """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
""",
            )
            z.writestr(
                "OEBPS/content.opf",
                f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="BookId" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Sample Book</dc:title>
    <dc:identifier id="BookId">compare-fixture</dc:identifier>
    <dc:language>en</dc:language>
  </metadata>
  <manifest>
    <item id="ch1" href="chapter1.xhtml" media-type="application/xhtml+xml"/>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
  </manifest>
  <spine toc="ncx">
    <itemref idref="ch1"/>
  </spine>
</package>
""",
            )
            z.writestr(
                "OEBPS/toc.ncx",
                """<?xml version="1.0"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <navMap><navPoint id="n1"><navLabel><text>Chapter 1</text></navLabel><content src="chapter1.xhtml"/></navPoint></navMap>
</ncx>
""",
            )
            z.writestr(
                "OEBPS/chapter1.xhtml",
                f"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
<head><title>Chapter 1</title></head>
<body>
<h1>Chapter 1</h1>
<p>The fee is {amount} dollars.</p>
<p>Meet at Building {building}.</p>
</body>
</html>
""",
            )

    build(ROOT / "left.epub", "100", "O1")
    build(ROOT / "right.epub", "150", "01")


def write_ocr_image():
    img = Image.new("RGB", (800, 200), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 36)
    except OSError:
        font = ImageFont.load_default()
    draw.text((20, 70), "Building O1 receipt", fill="black", font=font)
    img.save(ROOT / "ocr_sample.png")


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    write_txt()
    write_docx()
    write_text_pdf()
    write_image_pdf()
    write_epub()
    write_ocr_image()
    print(f"Fixtures written to {ROOT}")


if __name__ == "__main__":
    main()
