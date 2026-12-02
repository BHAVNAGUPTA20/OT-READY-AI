"""Document ingestion: PDF (PyMuPDF), DOCX (python-docx) and plain text -> addressable segments."""
from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path
from typing import Optional

from ..models import DocRole, DocumentInput, ParsedDocument, Segment


class IngestionError(Exception):
    pass


_NUMBERED_HEADING = re.compile(r"^(\d+(\.\d+)*\.?|[A-Z]\.)\s+[A-Z][^:]{2,80}$")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_heading_text(text: str) -> bool:
    if len(text) > 90 or text.endswith((".", ";", ",")) or ":" in text:
        return False
    return bool(_NUMBERED_HEADING.match(text))


# ------------------------------------------------------------------------------- PDF
def parse_pdf(data: bytes) -> tuple[list[Segment], int]:
    import pymupdf

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # pragma: no cover - corrupt input
        raise IngestionError(f"Cannot open PDF: {exc}") from exc
    segments: list[Segment] = []
    section: Optional[str] = None
    idx = 0
    for pno, page in enumerate(doc, start=1):
        d = page.get_text("dict", sort=True)
        for block in d.get("blocks", []):
            if block.get("type", 0) != 0:
                continue
            lines_text = []
            all_bold = True
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                lt = "".join(s.get("text", "") for s in spans).strip()
                if lt:
                    lines_text.append(lt)
                    for s in spans:
                        if s.get("text", "").strip():
                            bold = bool(s.get("flags", 0) & 16) or "bold" in s.get("font", "").lower() \
                                or s.get("font", "").lower().endswith(("bo", "-b"))
                            all_bold = all_bold and bold
            if not lines_text:
                continue
            text = _join_lines(lines_text)
            heading = (all_bold and len(text) <= 120 and ":" not in text) or _is_heading_text(text)
            if heading:
                section = text
            segments.append(Segment(index=idx, page=pno, section=section, text=text))
            idx += 1
    count = doc.page_count
    doc.close()
    return segments, count


def _join_lines(lines: list[str]) -> str:
    out = ""
    for ln in lines:
        if out.endswith("-") and not out.endswith(" -"):
            out = out + ln  # hyphenated wrap
        else:
            out = (out + " " + ln).strip()
    return re.sub(r"\s+", " ", out)


# ------------------------------------------------------------------------------ DOCX
def parse_docx(data: bytes) -> list[Segment]:
    import io

    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # pragma: no cover
        raise IngestionError(f"Cannot open DOCX: {exc}") from exc
    segments: list[Segment] = []
    section: Optional[str] = None
    idx = 0
    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, document)
            text = re.sub(r"\s+", " ", p.text).strip()
            if not text:
                continue
            style = (p.style.name if p.style is not None else "") or ""
            if style.lower().startswith(("heading", "title")) or _is_heading_text(text):
                section = text
            segments.append(Segment(index=idx, section=section, text=text))
            idx += 1
        elif tag == "tbl":
            table = Table(child, document)
            for row in table.rows:
                cells, seen_tc = [], set()
                for c in row.cells:
                    if id(c._tc) in seen_tc:  # merged cells are returned repeatedly
                        continue
                    seen_tc.add(id(c._tc))
                    cells.append(re.sub(r"\s+", " ", c.text).strip())
                text = " | ".join(cells).strip(" |")
                if text:
                    segments.append(Segment(index=idx, section=section, text=text))
                    idx += 1
    return segments


# ------------------------------------------------------------------------------ text
def parse_text(data: bytes) -> list[Segment]:
    segments: list[Segment] = []
    section = None
    for i, raw in enumerate(data.decode("utf-8", errors="replace").splitlines()):
        text = raw.strip()
        if not text:
            continue
        if text.startswith("#"):
            text = text.lstrip("#").strip()
            section = text
        elif _is_heading_text(text):
            section = text
        segments.append(Segment(index=len(segments), section=section, text=text))
    return segments


# ------------------------------------------------------------------------------ entry
def load_bytes(doc: DocumentInput) -> tuple[bytes, str]:
    if doc.content_b64:
        return base64.b64decode(doc.content_b64), doc.filename or f"{doc.doc_id}.bin"
    if doc.path:
        p = Path(doc.path)
        if not p.exists():
            raise IngestionError(f"File not found: {doc.path}")
        return p.read_bytes(), doc.filename or p.name
    raise IngestionError(f"Document {doc.doc_id} has neither path nor content")


def parse_document(doc: DocumentInput) -> ParsedDocument:
    data, filename = load_bytes(doc)
    ext = Path(filename).suffix.lower()
    page_count = None
    if ext == ".pdf" or data[:5] == b"%PDF-":
        segments, page_count = parse_pdf(data)
    elif ext == ".docx":
        segments = parse_docx(data)
    elif ext in {".txt", ".md"}:
        segments = parse_text(data)
    else:
        raise IngestionError(f"Unsupported file type '{ext}' for {filename} (PDF, DOCX, TXT, MD supported)")
    if not segments:
        raise IngestionError(f"No extractable text in {filename} (scanned PDFs need OCR, not yet supported)")
    return ParsedDocument(doc_id=doc.doc_id, filename=filename, role=doc.role, vendor_id=doc.vendor_id,
                          sha256=_sha(data), page_count=page_count, segments=segments)


def parse_many(docs: list[DocumentInput]) -> tuple[list[ParsedDocument], list[str]]:
    parsed, errors = [], []
    for d in docs:
        try:
            parsed.append(parse_document(d))
        except IngestionError as exc:
            errors.append(str(exc))
    return parsed, errors


def role_docs(parsed: list[ParsedDocument], *roles: DocRole) -> list[ParsedDocument]:
    return [p for p in parsed if p.role in roles]
