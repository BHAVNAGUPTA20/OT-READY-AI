"""Deterministic extraction of requirements (from specifications) and claims (from submissions)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from ..domain.lexicon import DomainPack, norm
from ..models import DocRole, Evidence, ParsedDocument, Requirement, Segment
from ..validation.units import NUM, UNIT_RE, ParsedValue, clean_text, parse_number, parse_value

REQ_ID = re.compile(r"^\s*\[?([A-Z]{2,4}-[A-Z]{0,2}\d{1,3})\]?\s*[:.\-–|)]?\s+(.{8,})$")

_MIN = (rf"(?:not be less than|not be lower than|not less than|no less than|no lower than|at least|a minimum of|"
        rf"minimum of|>=)\s*({NUM})\s*({UNIT_RE})?")
_MAX = (rf"(?:not be more than|not be greater than|not more than|no more than|not exceed(?:ing)?|a maximum of|<=|"
        rf"not greater than)\s*({NUM})\s*({UNIT_RE})?")
_WORDNUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
            "eight": 8, "nine": 9, "ten": 10, "twelve": 12}
_COVERS = rf"(?:include|cover|span)s?\s+(?:at least\s+)?(?:the range\s+)?(?:from\s+)?({NUM})\s*({UNIT_RE})?\s*(?:to|-)\s*({NUM})\s*({UNIT_RE})"
_WITHIN = rf"(?:between\s+({NUM})\s*({UNIT_RE})?\s*and\s*({NUM})\s*({UNIT_RE})|within\s+(?:the range\s+(?:of\s+)?)?({NUM})\s*({UNIT_RE})?\s*(?:to|-)\s*({NUM})\s*({UNIT_RE}))"
_FEATURE = r"shall\s+(?:include|be equipped with|provide|support|offer|have|incorporate)"


def evidence_from(doc: ParsedDocument, seg: Segment, excerpt: Optional[str] = None) -> Evidence:
    return Evidence(doc_id=doc.doc_id, filename=doc.filename, page=seg.page, section=seg.section,
                    segment_index=seg.index, excerpt=excerpt or seg.text, verified=False)


# =========================================================================== requirements
def extract_requirements(doc: ParsedDocument, pack: DomainPack) -> list[Requirement]:
    out: list[Requirement] = []
    seen: set[str] = set()
    for seg in doc.segments:
        text = clean_text(seg.text)
        m = REQ_ID.match(text)
        if not m:
            if re.search(r"\bshall\b", text, re.I) and seg.section != seg.text:
                rid = f"UNID-{doc.doc_id}-{seg.index}"
                out.append(Requirement(requirement_id=rid, text=text, source=evidence_from(doc, seg),
                                       parse_status="unparsed",
                                       parse_note="Requirement-like sentence without a requirement ID"))
            continue
        rid, body = m.group(1), m.group(2)
        if rid in seen:
            rid = f"{rid}#dup{seg.index}"
        seen.add(rid)
        out.append(parse_requirement_text(rid, body, pack, evidence_from(doc, seg)))
    return out


def parse_requirement_text(rid: str, body: str, pack: DomainPack, source: Evidence) -> Requirement:
    category = pack.category_for_id(rid) or pack.category_from_text(body)
    t = norm(clean_text(body))
    base = dict(requirement_id=rid, category=category, text=body, source=source)

    def unparsed(note: str) -> Requirement:
        return Requirement(**base, parse_status="unparsed", parse_note=note)

    if category is None:
        return unparsed("Requirement category could not be determined from its ID or text")

    # --- documents
    if pack.categories[category].get("domain") == "documentation":
        hit = pack.match(t, category, {"document"})
        if not hit:
            return unparsed("Document type not recognised in domain vocabulary")
        return Requirement(**base, parameter_key=hit[0].key, kind="document", operator="submitted")

    # --- accessories
    if re.search(r"supplied with|accessor", t):
        hit = pack.match(t, None, {"accessory"})
        if not hit:
            return unparsed("Accessory not recognised in domain vocabulary")
        scope_text = t.split("supplied with", 1)[-1]
        qm = re.match(r"\s*(\d+|" + "|".join(_WORDNUM) + r")\b", scope_text)
        qty = None
        if qm:
            qty = float(qm.group(1)) if qm.group(1).isdigit() else float(_WORDNUM[qm.group(1)])
        return Requirement(**{**base, "category": hit[0].category}, parameter_key=hit[0].key, kind="accessory",
                           operator="present", qualifiers=pack.qualifiers_in(scope_text.replace(hit[1], " ")),
                           quantity=qty)

    numeric_kinds = {"numeric", "range", "infra_numeric", "infra_range"}
    mins, maxs = re.findall(_MIN, t), re.findall(_MAX, t)
    cov = re.search(_COVERS, t)
    win = re.search(_WITHIN, t)
    patterns = sum(bool(x) for x in (mins, maxs, cov, win))
    if patterns > 1 or len(mins) > 1 or len(maxs) > 1:
        return unparsed("Multiple or ambiguous numeric conditions in one requirement")

    if patterns == 1:
        hit = pack.match(t, category, numeric_kinds)
        if not hit:
            return unparsed("Parameter not recognised in domain vocabulary")
        p = hit[0]
        if cov:
            lo, u1, hi, u2 = cov.groups()
            return Requirement(**base, parameter_key=p.key, kind=p.kind, operator="covers",
                               value=parse_number(lo), value_max=parse_number(hi), unit=u2)
        if win:
            g = win.groups()
            lo, u1, hi, u2 = g[0:4] if g[0] else g[4:8]
            return Requirement(**base, parameter_key=p.key, kind=p.kind, operator="within",
                               value=parse_number(lo), value_max=parse_number(hi), unit=u2)
        num, unit = (mins or maxs)[0]
        if not unit:
            # bare number followed by a noun, e.g. "not less than 2 vaporiser positions"
            unit = "count"
        return Requirement(**base, parameter_key=p.key, kind=p.kind, operator="min" if mins else "max",
                           value=parse_number(num), unit=unit)

    # --- scope (included in price)
    if pack.categories[category].get("domain") == "commercial":
        hit = pack.match(t, category, {"scope"})
        if hit and re.search(r"includ", t):
            return Requirement(**base, parameter_key=hit[0].key, kind="scope", operator="included")
        return unparsed("Commercial scope item not recognised")

    # --- features
    if re.search(_FEATURE, t):
        hit = pack.match(t, category, {"feature"})
        if not hit:
            return unparsed("Feature not recognised in domain vocabulary")
        return Requirement(**base, parameter_key=hit[0].key, kind="feature", operator="present")
    return unparsed("No recognised requirement pattern (numeric limit, range, feature, accessory or document)")


# =========================================================================== claims
@dataclass
class Claim:
    key: str
    category: str
    label: str
    value: ParsedValue
    evidence: Evidence
    method: str = "deterministic"
    vendor_id: Optional[str] = None
    synonym_rank: int = 0  # 0 = primary synonym
    qualifiers: list[str] = field(default_factory=list)
    quantity: Optional[float] = None


@dataclass
class Exclusion:
    sentence: str
    keys: list[str]
    evidence: Evidence
    vendor_id: Optional[str] = None


@dataclass
class UnmatchedLine:
    category: Optional[str]
    label: str
    value: str
    evidence: Evidence


@dataclass
class ClaimSet:
    claims: list[Claim] = field(default_factory=list)
    exclusions: list[Exclusion] = field(default_factory=list)
    unmatched: list[UnmatchedLine] = field(default_factory=list)

    def for_key(self, key: str, vendor_id: Optional[str] = None) -> list[Claim]:
        return [c for c in self.claims if c.key == key and (vendor_id is None or c.vendor_id == vendor_id)]


_HEADER_LABELS = {"parameter", "item", "description", "specification", "requirement", "feature", "no.", "ref"}
_TOP_HEADING = re.compile(r"^\d+\.?\s+\D")
_SUB_HEADING = re.compile(r"^\d+\.\d+")


def _split_label_value(text: str) -> Optional[tuple[str, str]]:
    if " | " in text:
        cells = [c.strip() for c in re.split(r"\s*\|\s*", text)]
        if len(cells) >= 2 and cells[0] and cells[1]:
            return cells[0], cells[1]
    if ":" in text:
        label, value = text.split(":", 1)
        if label.strip() and value.strip() and len(label) <= 110:
            return label.strip(), value.strip()
    return None


_QTY = [r"\b(?:qty|quantity)\s*[:=]?\s*(\d+)", r"\b(\d+)\s*(?:x|pcs|pc|pieces|sets|units|nos?)\b",
        r"\bx\s*(\d+)\b", r"^\W*(\d+)\s+(?=[a-z])"]


def quantity_in(text: str) -> Optional[float]:
    """Explicit quantity stated for an item (e.g. '2 x', '(2 pcs)', 'qty 2', 'x2'). None if not stated."""
    t = norm(text)
    for pat in _QTY:
        m = re.search(pat, t)
        if m:
            return float(m.group(1))
    m = re.match(r"^\W*(" + "|".join(k for k in _WORDNUM if k not in ("a", "an")) + r")\s", t)
    return float(_WORDNUM[m.group(1)]) if m else None


def _rank(param, synonym: str) -> int:
    syns = [norm(s) for s in param.synonyms]
    return syns.index(synonym) if synonym in syns else 0


def extract_claims(doc: ParsedDocument, pack: DomainPack) -> ClaimSet:
    """Extract 'parameter: value' claims, accessory listings and exclusion sentences."""
    cs = ClaimSet()
    fixed_cat = {DocRole.INFRA_GAS: "MG", DocRole.INFRA_ELECTRICAL: "EL"}.get(doc.role)
    if fixed_cat and fixed_cat not in pack.categories:
        fixed_cat = None
    current_cat: Optional[str] = fixed_cat
    last_section: Optional[str] = None
    for seg in doc.segments:
        text = clean_text(seg.text)
        # ---- category tracking from headings
        if seg.section != last_section:
            last_section = seg.section
            if seg.section and not fixed_cat:
                cat = pack.category_from_text(seg.section)
                if doc.role == DocRole.VENDOR_QUOTATION and cat is None and re.search(r"scope", norm(seg.section)):
                    cat = "SC" if "SC" in pack.categories else None
                if cat:
                    current_cat = cat
                elif _TOP_HEADING.match(seg.section) and not _SUB_HEADING.match(seg.section):
                    current_cat = None
        if seg.section == seg.text:
            continue  # heading itself
        section_n = norm(seg.section or "")
        ev = evidence_from(doc, seg)
        lv = _split_label_value(text)
        claimed = False
        if lv:
            label, value = lv
            cat = current_cat
            # inline category prefix e.g. "Anaesthesia workstation - battery backup duration"
            pref = pack.category_from_text(label) if not fixed_cat else None
            if pref and pack.categories[pref].get("equipment"):
                cat = pref
                label = re.sub(r"^.*?(?:-|—|–)\s*", "", label) if re.search(r"\s[-—–]\s", label) else label
            hit = pack.match(label, cat) if cat else None
            if hit is None:
                hit = pack.match(label, None, {"accessory"})
            if hit is None and doc.role == DocRole.VENDOR_QUOTATION:
                hit = pack.match(label, "SC") if "SC" in pack.categories else None
            if hit:
                p, syn = hit
                pv = parse_value(value)
                if "optional" in section_n and pv.flag is None:
                    pv.flag = "optional"
                scope_txt = norm(f"{label} {value}").replace(syn, " ")
                cs.claims.append(Claim(key=p.key, category=p.category, label=label, value=pv, evidence=ev,
                                       vendor_id=doc.vendor_id, synonym_rank=_rank(p, syn),
                                       qualifiers=pack.qualifiers_in(scope_txt), quantity=quantity_in(value)))
                claimed = True
            elif re.search(r"[a-z]", label.lower()) and not re.search(r"\bshall\b", text.lower()) \
                    and norm(label) not in _HEADER_LABELS:
                cs.unmatched.append(UnmatchedLine(category=cat, label=label, value=value, evidence=ev))
        elif re.search(r"accessor|documents? enclosed|enclosures", section_n):
            kinds = {"accessory"} if "accessor" in section_n else {"document"}
            hit = pack.match(text, None, kinds)
            if hit:
                p, syn = hit
                flag = "optional" if "optional" in section_n else "yes"
                if "pending" in section_n or "to follow" in section_n:
                    flag = "pending"
                rest = norm(text).split(syn, 1)[-1]
                rv = parse_value(rest.strip(" ()-,:")) if rest.strip(" ()-,:") else None
                pv = ParsedValue("bool", text, flag=rv.flag if rv and rv.flag else flag)
                cs.claims.append(Claim(key=p.key, category=p.category, label=text, value=pv, evidence=ev,
                                       vendor_id=doc.vendor_id, synonym_rank=_rank(p, syn),
                                       qualifiers=pack.qualifiers_in(norm(text).replace(syn, " ")),
                                       quantity=quantity_in(text)))
                claimed = True
        # ---- exclusion sentences in free text
        if not claimed:
            for sentence in re.split(r"(?<=[.;])\s+", text):
                s_n = norm(sentence)
                if any(re.search(r"(?<![a-z])" + re.escape(ph) + r"(?![a-z])", s_n) for ph in pack.exclusion_phrases):
                    keys = [p.key for p in pack.find_all(sentence, None, {"accessory", "scope", "feature", "document"})]
                    cs.exclusions.append(Exclusion(sentence=sentence.strip(), keys=sorted(set(keys)),
                                                   evidence=evidence_from(doc, seg, sentence.strip()),
                                                   vendor_id=doc.vendor_id))
    return cs


# =========================================================================== quotations
def extract_line_items(doc: ParsedDocument) -> tuple[list[dict], Optional[float], Optional[str], Optional[Evidence]]:
    """Parse a priced bill of quantities table: header row with Qty and Total columns."""
    items: list[dict] = []
    total: Optional[float] = None
    total_ev: Optional[Evidence] = None
    currency: Optional[str] = None
    header: Optional[list[str]] = None
    for seg in doc.segments:
        t = clean_text(seg.text)
        cm = re.search(r"\b(USD|EUR|GBP|INR|AED|SGD|AUD)\b", t)
        if cm and currency is None:
            currency = cm.group(1)
        if " | " not in t:
            continue
        cells = [c.strip() for c in re.split(r"\s*\|\s*", t)]
        low = [c.lower() for c in cells]
        if any("qty" in c or "quantity" in c for c in low) and any("total" in c or "amount" in c for c in low):
            header = low
            continue
        if header is None:
            continue
        if re.match(r"^(grand )?total", low[0]) or (len(low) > 1 and re.match(r"^(grand )?total", low[1] or "")):
            nums = [c for c in cells if re.fullmatch(rf"(?:[A-Z]{{3}}\s*)?{NUM}", c.replace(" ", ""))]
            if nums:
                total = parse_number(re.sub(r"[A-Z]", "", nums[-1]).strip())
                total_ev = evidence_from(doc, seg)
            continue
        row = dict(zip(header, cells))
        try:
            amount_col = next(h for h in header if "total" in h or "amount" in h)
            qty_col = next(h for h in header if "qty" in h or "quantity" in h)
            amount = parse_number(re.sub(r"[^\d.,]", "", row.get(amount_col, "")))
            qty = parse_number(re.sub(r"[^\d.,]", "", row.get(qty_col, "")) or "0")
        except (StopIteration, ValueError):
            continue
        desc_col = next((h for h in header if "desc" in h or "item" in h), header[0])
        items.append({"description": row.get(desc_col, ""), "qty": qty, "amount": amount,
                      "locator": seg.locator})
    if total is None and items:
        total = None  # never invent a total: only report what the document states
    return items, total, currency, total_ev
