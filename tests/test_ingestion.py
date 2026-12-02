"""PDF/DOCX ingestion and requirement extraction against annotated ground truth."""
from otready.domain.lexicon import load_pack
from otready.ingestion.extract import extract_claims, extract_requirements
from otready.ingestion.parsers import IngestionError, parse_document
from otready.models import DocRole, DocumentInput

import pytest


def _doc(folder, name, role, vendor=None):
    return parse_document(DocumentInput(doc_id=name, role=role, vendor_id=vendor, path=str(folder / name)))


def test_pdf_segments_have_pages_and_sections(dev_folder):
    d = _doc(dev_folder, "orion_technical_specification.pdf", DocRole.SPECIFICATION)
    assert d.page_count >= 2
    assert all(s.page for s in d.segments)
    seg = next(s for s in d.segments if s.text.startswith("AW-001"))
    assert seg.section == "1. Anaesthesia workstations"


def test_docx_tables_and_headings(dev_folder):
    d = _doc(dev_folder, "bravo_technical_submission.docx", DocRole.VENDOR_TECHNICAL, "VENDOR-BRAVO")
    rows = [s for s in d.segments if " | " in s.text]
    assert any(r.text == "Maximum fresh gas flow | 12 L/min" for r in rows)
    assert all(s.page is None for s in d.segments)


def test_requirement_extraction_matches_ground_truth(dev_folder, dev_manifest):
    pack = load_pack("ot_healthcare")
    d = _doc(dev_folder, "orion_technical_specification.pdf", DocRole.SPECIFICATION)
    got = {r.requirement_id: r for r in extract_requirements(d, pack)}
    for t in dev_manifest["ground_truth"]["requirements"]:
        g = got[t["requirement_id"]]
        assert g.parse_status == t["parse_status"], t["requirement_id"]
        assert g.source.page == t["page"]
        if t["parse_status"] == "parsed":
            assert (g.parameter_key, g.operator, g.value) == (t["parameter_key"], t["operator"], t.get("value"))


def test_claims_extraction_with_category_prefix_and_conflict_sources(dev_folder):
    pack = load_pack("ot_healthcare")
    d = _doc(dev_folder, "charlie_technical_submission.pdf", DocRole.VENDOR_TECHNICAL, "VENDOR-CHARLIE")
    cs = extract_claims(d, pack)
    peep = cs.for_key("AW.peep_max")
    assert sorted(c.value.raw for c in peep) == ["15 cmH2O", "20 cmH2O"]
    assert len({c.evidence.section for c in peep}) == 2


def test_quotation_exclusions_extracted(dev_folder):
    pack = load_pack("ot_healthcare")
    d = _doc(dev_folder, "alpha_quotation.docx", DocRole.VENDOR_QUOTATION, "VENDOR-ALPHA")
    cs = extract_claims(d, pack)
    assert any("AW.acc.gas_hoses" in e.keys for e in cs.exclusions)
    assert not any("Delivery period" in e.sentence for e in cs.exclusions)


def test_unsupported_and_missing_files(tmp_path):
    (tmp_path / "x.xlsx").write_bytes(b"nope")
    with pytest.raises(IngestionError):
        parse_document(DocumentInput(doc_id="x", role="specification", path=str(tmp_path / "x.xlsx")))
    with pytest.raises(IngestionError):
        parse_document(DocumentInput(doc_id="y", role="specification", path=str(tmp_path / "missing.pdf")))


def test_domain_pack_is_swappable(tmp_path):
    """Architecture stays usable for general construction procurement."""
    pack = load_pack("general_construction")
    spec = tmp_path / "spec.txt"
    spec.write_text("# 1. Chillers\nCH-001 The nominal cooling capacity shall be not less than 500 kW.\n"
                    "CH-002 The chiller shall support BMS integration.\n")
    d = parse_document(DocumentInput(doc_id="s", role="specification", path=str(spec)))
    reqs = {r.requirement_id: r for r in extract_requirements(d, pack)}
    assert reqs["CH-001"].parameter_key == "CH.cooling_capacity" and reqs["CH-001"].value == 500
    assert reqs["CH-002"].operator == "present"
