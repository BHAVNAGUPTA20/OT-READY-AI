"""Gemini adapter. Gemini is used ONLY for language understanding/extraction of text the
deterministic parser could not read. Every output is verified against the source document
(hallucination guard) and compliance is still decided by deterministic rules.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional, Protocol

from ..config import get_settings
from ..domain.lexicon import DomainPack
from ..models import Evidence, ParsedDocument, Requirement
from ..validation.guard import verify_llm_requirement
from ..validation.units import parse_value

log = logging.getLogger(__name__)

OPERATORS = ["min", "max", "covers", "within", "present", "included", "submitted"]


class LLMClient(Protocol):
    def generate_json(self, prompt: str) -> Any: ...


class GeminiClient:
    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        s = get_settings()
        self.api_key = api_key or s.gemini_api_key
        self.model = model or s.gemini_model
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        from google import genai

        self._client = genai.Client(api_key=self.api_key)

    def generate_json(self, prompt: str) -> Any:
        from google.genai import types

        resp = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0),
        )
        return json.loads(resp.text)


def get_client() -> Optional[LLMClient]:
    s = get_settings()
    if not s.llm_available:
        return None
    try:
        return GeminiClient()
    except Exception as exc:  # pragma: no cover - depends on environment
        log.warning("Gemini unavailable: %s", exc)
        return None


# --------------------------------------------------------------------------- requirements
def _param_catalogue(pack: DomainPack) -> str:
    lines = []
    for p in pack.parameters.values():
        if p.kind in {"numeric", "range", "feature", "accessory", "document", "scope"}:
            lines.append(f"- {p.key}: {p.label} ({p.kind})")
    return "\n".join(lines)


REQ_PROMPT = """You extract procurement requirements from a technical specification.
Return a JSON list. Each item: {{"requirement_id": str, "parameter_key": str (one of the catalogue keys, or null),
"operator": one of {ops}, "value": number|null, "value_max": number|null, "unit": str|null,
"excerpt": exact verbatim text copied from the input, "page": int|null}}.
Rules: copy the excerpt VERBATIM. Do not invent requirements, values, units or IDs. If unsure, set parameter_key null.
Do not judge compliance.

Parameter catalogue:
{catalogue}

Text segments (page, text):
{segments}
"""


def llm_extract_requirements(unparsed: list[Requirement], doc: ParsedDocument, pack: DomainPack,
                             client: LLMClient) -> tuple[list[Requirement], list[str]]:
    if not unparsed:
        return [], []
    segs = "\n".join(f"[p.{r.source.page}] {r.text}" for r in unparsed)
    prompt = REQ_PROMPT.format(ops=OPERATORS, catalogue=_param_catalogue(pack), segments=segs)
    try:
        raw = client.generate_json(prompt)
    except Exception as exc:
        return [], [f"LLM call failed: {exc}"]
    accepted, rejected = [], []
    for cand in raw if isinstance(raw, list) else []:
        if not isinstance(cand, dict):
            rejected.append("Malformed LLM item")
            continue
        key = cand.get("parameter_key")
        if key not in pack.parameters:
            rejected.append(f"Unknown parameter_key '{key}'")
            continue
        if cand.get("operator") not in OPERATORS:
            rejected.append(f"Invalid operator '{cand.get('operator')}'")
            continue
        ok, why, seg_idx = verify_llm_requirement(cand, doc)
        if not ok:
            rejected.append(f"{cand.get('requirement_id')}: {why}")
            continue
        seg = next(s for s in doc.segments if s.index == seg_idx)
        rid = cand.get("requirement_id") or f"LLM-{doc.doc_id}-{seg_idx}"
        p = pack.parameters[key]
        accepted.append(Requirement(
            requirement_id=rid, category=p.category, parameter_key=key, kind=p.kind,
            operator=cand["operator"], value=cand.get("value"), value_max=cand.get("value_max"),
            unit=cand.get("unit") or ("count" if cand.get("value") is not None else None), text=seg.text,
            source=Evidence(doc_id=doc.doc_id, filename=doc.filename, page=seg.page, section=seg.section,
                            segment_index=seg.index, excerpt=seg.text, verified=True),
            extraction_method="llm", parse_status="parsed",
            parse_note="Extracted by Gemini; verified verbatim against source; requires human confirmation"))
    return accepted, rejected


# --------------------------------------------------------------------------- label mapping
LABEL_PROMPT = """Map each vendor datasheet label to ONE parameter key from the catalogue, or null if none fits.
Return JSON: {{"mappings": [{{"index": int, "parameter_key": str|null}}]}}. Do not guess; prefer null.

Catalogue:
{catalogue}

Labels:
{labels}
"""


def llm_map_labels(unmatched: list, pack: DomainPack, client: LLMClient,
                   vendor_id: Optional[str] = None) -> tuple[list, list[str]]:
    """Map unrecognised 'label: value' lines to catalogue parameters. Returns (claims, warnings)."""
    from ..ingestion.extract import Claim

    if not unmatched:
        return [], []
    labels = "\n".join(f"{i}. [{u.category}] {u.label}: {u.value}" for i, u in enumerate(unmatched))
    try:
        raw = client.generate_json(LABEL_PROMPT.format(catalogue=_param_catalogue(pack), labels=labels))
    except Exception as exc:
        return [], [f"LLM call failed: {exc}"]
    claims, warnings = [], []
    for m in (raw or {}).get("mappings", []):
        try:
            u = unmatched[int(m["index"])]
        except (KeyError, ValueError, IndexError, TypeError):
            warnings.append("Malformed LLM mapping")
            continue
        key = m.get("parameter_key")
        if not key:
            continue
        if key not in pack.parameters:
            warnings.append(f"LLM proposed unknown key '{key}' — rejected")
            continue
        p = pack.parameters[key]
        if u.category and p.category != u.category:
            warnings.append(f"LLM mapped '{u.label}' to another equipment category — rejected")
            continue
        claims.append(Claim(key=key, category=p.category, label=u.label, value=parse_value(u.value),
                            evidence=u.evidence, method="llm", vendor_id=vendor_id, synonym_rank=9))
    return claims, warnings
