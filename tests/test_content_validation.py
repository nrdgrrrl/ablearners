from pathlib import Path

from scripts.validate_content import ROOT, validate


def test_live_content_audit_passes():
    report = validate(write_reports=False)
    assert report["passed"], report["errors"]
    assert report["counts"]["concepts"] >= 90
    assert report["counts"]["visual_concepts"] >= 30
    assert report["counts"]["rule_scenario_concepts"] >= 50


def test_source_manifest_and_extracted_pages_exist():
    assert (ROOT / "sources" / "source_manifest.json").exists()
    assert (ROOT / "sources" / "extracted-pages.jsonl").exists()
    assert (ROOT / "sources" / "alberta-drivers-guide-2026.pdf").read_bytes().startswith(b"%PDF")
