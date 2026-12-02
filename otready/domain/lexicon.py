"""Domain pack loader and deterministic phrase matching."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Optional

PACK_DIR = Path(__file__).parent / "packs"


def norm(text: str) -> str:
    """Lower-case, unify dashes/subscripts/whitespace for phrase matching."""
    t = text.lower()
    t = t.replace("₂", "2").replace("–", "-").replace("—", "-").replace("‑", "-")
    t = t.replace("anesthe", "anaesthe").replace("vaporizer", "vaporiser")
    t = re.sub(r"\s+", " ", t)
    return t.strip()


@dataclass
class Parameter:
    key: str
    category: str
    kind: str
    label: str
    synonyms: list[str]
    dimension: Optional[str] = None

    @property
    def norm_synonyms(self) -> list[str]:
        return sorted({norm(s) for s in self.synonyms}, key=len, reverse=True)


@dataclass
class DomainPack:
    name: str
    title: str
    categories: dict[str, dict]
    parameters: dict[str, Parameter]
    exclusion_phrases: list[str]
    default_room_config: dict[str, int] = field(default_factory=dict)
    qualifiers: dict[str, list[str]] = field(default_factory=dict)
    partial_qualifier_policy: str = "insufficient"
    interface_statement_required: dict[str, list[str]] = field(default_factory=dict)

    def qualifiers_in(self, text: str) -> list[str]:
        """Canonical scope qualifiers mentioned in text (word-boundary match), in vocabulary order."""
        t = norm(text)
        found = []
        for canon, syns in self.qualifiers.items():
            if any(re.search(r"(?<![a-z0-9])" + re.escape(norm(s)) + r"(?![a-z0-9])", t) for s in syns):
                found.append(canon)
        return found

    # ---------------------------------------------------------------- categories
    def category_for_id(self, requirement_id: str) -> Optional[str]:
        prefix = re.split(r"[-_]", requirement_id)[0].upper()
        return prefix if prefix in self.categories else None

    def category_from_text(self, text: str) -> Optional[str]:
        """Category whose heading keyword appears earliest in the text."""
        t = norm(text)
        best: tuple[int, int, str] | None = None
        for cat, meta in self.categories.items():
            for kw in meta.get("heading_keywords", []):
                pos = t.find(norm(kw))
                if pos >= 0:
                    cand = (pos, -len(kw), cat)
                    if best is None or cand < best:
                        best = cand
        return best[2] if best else None

    def equipment_categories(self) -> list[str]:
        return [c for c, m in self.categories.items() if m.get("equipment")]

    def domain_of(self, category: Optional[str]) -> Optional[str]:
        return self.categories.get(category or "", {}).get("domain")

    # ---------------------------------------------------------------- matching
    def params_in(self, category: Optional[str], kinds: Optional[set[str]] = None) -> list[Parameter]:
        out = [p for p in self.parameters.values() if category is None or p.category == category]
        if kinds:
            out = [p for p in out if p.kind in kinds]
        return out

    def match(self, text: str, category: Optional[str], kinds: Optional[set[str]] = None,
              whole_label: bool = False) -> Optional[tuple[Parameter, str]]:
        """Longest synonym match. Returns (parameter, matched_synonym) or None.

        Ambiguity (two different parameters matched with equally long synonyms) returns None.
        If ``whole_label`` the text must start with the synonym (used for 'Label: value' lines).
        """
        t = norm(text)
        hits: list[tuple[int, Parameter, str]] = []
        for p in self.params_in(category, kinds):
            for syn in p.norm_synonyms:
                ok = t.startswith(syn) if whole_label else bool(
                    re.search(r"(?<![a-z0-9])" + re.escape(syn) + r"(?:s|es)?(?![a-z0-9])", t))
                if ok:
                    hits.append((len(syn), p, syn))
                    break
        if not hits:
            return None
        hits.sort(key=lambda h: h[0], reverse=True)
        if len(hits) > 1 and hits[0][0] == hits[1][0] and hits[0][1].key != hits[1][1].key:
            return None
        return hits[0][1], hits[0][2]

    def find_all(self, text: str, category: Optional[str], kinds: Optional[set[str]] = None) -> list[Parameter]:
        """All parameters mentioned anywhere in the text (used for exclusion sentences)."""
        t = norm(text)
        found = []
        for p in self.params_in(category, kinds):
            if any(re.search(r"(?<![a-z0-9])" + re.escape(s) + r"(?:s|es)?(?![a-z0-9])", t) for s in p.norm_synonyms):
                found.append(p)
        # drop parameters whose matched synonym is contained in a longer matched one of another param
        return found


@lru_cache(maxsize=8)
def load_pack(name: str = "ot_healthcare") -> DomainPack:
    path = PACK_DIR / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"Unknown domain pack '{name}'. Available: {available_packs()}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    params: dict[str, Parameter] = {}
    for p in raw["parameters"]:
        params[p["key"]] = Parameter(key=p["key"], category=p["category"], kind=p["kind"], label=p["label"],
                                     synonyms=p["synonyms"], dimension=p.get("dimension"))
    ip = raw.get("interface_parameters", {})
    for cat in ip.get("applies_to", []):
        for item in ip.get("items", []):
            key = f"{cat}.{item['suffix']}"
            params[key] = Parameter(key=key, category=cat, kind=item["kind"], label=item["label"],
                                    synonyms=item["synonyms"], dimension=item.get("dimension"))
    return DomainPack(name=raw["name"], title=raw.get("title", raw["name"]), categories=raw["categories"],
                      parameters=params, exclusion_phrases=[norm(x) for x in raw.get("exclusion_phrases", [])],
                      default_room_config=raw.get("default_room_config", {}),
                      qualifiers=raw.get("qualifiers", {}),
                      partial_qualifier_policy=raw.get("partial_qualifier_policy", "insufficient"),
                      interface_statement_required=raw.get("interface_statement_required", {}))


def available_packs() -> list[str]:
    return sorted(p.stem for p in PACK_DIR.glob("*.json"))
