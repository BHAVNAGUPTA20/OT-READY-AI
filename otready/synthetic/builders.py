"""Small PDF/DOCX writers that record where each annotated fact was written (for ground truth)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

WATERMARK = "SYNTHETIC DATA - PROJECT ORION - FOR DEMONSTRATION ONLY - NOT REAL VENDORS OR SPECIFICATIONS"


class Builder:
    def __init__(self, path: Path, title: str):
        self.path = Path(path)
        self.locations: dict[str, list[dict]] = {}
        self.section: Optional[str] = None
        self.title = title

    def _record(self, key: Optional[str], page: Optional[int]):
        if key:
            self.locations.setdefault(key, []).append(
                {"file": self.path.name, "page": page, "section": self.section})


class PdfBuilder(Builder):
    W, H, M = 595, 842, 56

    def __init__(self, path: Path, title: str):
        import pymupdf

        super().__init__(path, title)
        self.pymupdf = pymupdf
        self.doc = pymupdf.open()
        self.page = None
        self.y = 0.0
        self._new_page()
        self.heading(title, size=14)

    def _new_page(self):
        self.page = self.doc.new_page(width=self.W, height=self.H)
        self.page.insert_text((self.M, 30), WATERMARK, fontsize=7, fontname="helv", color=(0.6, 0, 0))
        self.page.insert_text((self.M, self.H - 24), f"{self.path.name} - page {self.doc.page_count}",
                              fontsize=7, fontname="helv", color=(0.4, 0.4, 0.4))
        self.y = 60

    def _wrap(self, text: str, font: str, size: float) -> list[str]:
        words, lines, cur = text.split(), [], ""
        maxw = self.W - 2 * self.M
        for w in words:
            cand = (cur + " " + w).strip()
            if self.pymupdf.get_text_length(cand, fontname=font, fontsize=size) <= maxw:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines

    def _write(self, text: str, font="helv", size=10.0, gap=9.0, key=None):
        lines = self._wrap(text, font, size)
        need = len(lines) * size * 1.3 + gap
        if self.y + need > self.H - 50:
            self._new_page()
        self._record(key, self.doc.page_count)
        for ln in lines:
            self.y += size * 1.3
            self.page.insert_text((self.M, self.y), ln, fontsize=size, fontname=font)
        self.y += gap

    def heading(self, text: str, size: float = 11.5, key=None):
        self.section = text
        self.y += 4
        self._write(text, font="hebo", size=size, gap=8, key=key)

    def para(self, text: str, key=None):
        self._write(text, key=key)

    def kv(self, label: str, value: str, key=None):
        self._write(f"{label}: {value}", key=key, gap=7)

    def bullet(self, text: str, key=None):
        self._write(f"- {text}", key=key, gap=7)

    def table(self, rows: list[list[str]]):
        # PDF tables are written as plain lines (as many real PDFs are): no machine-readable grid
        for r in rows:
            self._write("    ".join(r), gap=5)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(self.path)
        self.doc.close()


class DocxBuilder(Builder):
    def __init__(self, path: Path, title: str):
        import docx

        super().__init__(path, title)
        self.doc = docx.Document()
        self.doc.sections[0].header.paragraphs[0].text = WATERMARK
        self.doc.add_heading(title, level=0)
        self.section = title

    def heading(self, text: str, level: int = 1, key=None):
        self.section = text
        self.doc.add_heading(text, level=level)
        self._record(key, None)

    def para(self, text: str, key=None):
        self.doc.add_paragraph(text)
        self._record(key, None)

    def kv(self, label: str, value: str, key=None):
        self.doc.add_paragraph(f"{label}: {value}")
        self._record(key, None)

    def bullet(self, text: str, key=None):
        self.doc.add_paragraph(text, style="List Bullet")
        self._record(key, None)

    def kv_table(self, rows: list[tuple[str, str, Optional[str]]], header=("Parameter", "Offered value")):
        t = self.doc.add_table(rows=1, cols=2)
        t.style = "Table Grid"
        t.rows[0].cells[0].text, t.rows[0].cells[1].text = header
        for label, value, key in rows:
            cells = t.add_row().cells
            cells[0].text, cells[1].text = label, value
            self._record(key, None)

    def table(self, rows: list[list[str]]):
        t = self.doc.add_table(rows=0, cols=len(rows[0]))
        t.style = "Table Grid"
        for r in rows:
            cells = t.add_row().cells
            for c, v in zip(cells, r):
                c.text = v

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(self.path)


def builder(path: Path, title: str) -> Builder:
    return PdfBuilder(path, title) if Path(path).suffix == ".pdf" else DocxBuilder(path, title)
