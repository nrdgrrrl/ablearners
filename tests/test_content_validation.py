import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import download_sources, extract_guide, import_progress, independent_review
from scripts.validate_content import ROOT, validate


def test_live_content_audit_passes():
    report = validate(write_reports=False)
    assert report["passed"], report["errors"]
    assert report["counts"]["concepts"] >= 90
    assert report["counts"]["visual_concepts"] >= 30
    assert report["counts"]["rule_scenario_concepts"] >= 50


def test_visual_questions_require_existing_image_assets(tmp_path):
    bank = json.loads((ROOT / "data/questions.json").read_text(encoding="utf-8"))
    visual_item = next(item for item in bank if item["question_type"] == "sign-signal-road-marking")
    visual_item["variants"][0]["image"] = "visuals/missing-image.png"
    bank_path = tmp_path / "questions.json"
    bank_path.write_text(json.dumps(bank), encoding="utf-8")

    report = validate(bank_path=bank_path, minimum_concepts=0, minimum_variants=0, write_reports=False)

    assert not report["passed"]
    rejected = {reason for item in report["rejected_items"] for reason in item["reasons"]}
    assert "traffic.signals.solid-red.v1: missing image asset: visuals/missing-image.png" in rejected


def test_visual_questions_require_provenance_and_alt_text(tmp_path):
    bank = json.loads((ROOT / "data/questions.json").read_text(encoding="utf-8"))
    variant = next(variant for item in bank for variant in item["variants"] if variant.get("image"))
    variant["image_alt"] = ""
    bank_path = tmp_path / "questions.json"
    bank_path.write_text(json.dumps(bank), encoding="utf-8")

    report = validate(bank_path=bank_path, minimum_concepts=0, minimum_variants=0, write_reports=False)

    rejected = {reason for item in report["rejected_items"] for reason in item["reasons"]}
    assert f"{variant['variant_id']}: missing image alt text" in rejected

    variant["image_alt"] = "Traffic signal showing a solid red light."
    variant["image_provenance"]["sha256"] = "bogus"
    bank_path.write_text(json.dumps(bank), encoding="utf-8")
    report = validate(bank_path=bank_path, minimum_concepts=0, minimum_variants=0, write_reports=False)
    rejected = {reason for item in report["rejected_items"] for reason in item["reasons"]}
    assert f"{variant['variant_id']}: embedded visual provenance is stale" in rejected

    variant["image_provenance"]["sha256"] = "cc32e132fd724daf5799a962060e6f9cdca74fd240a83fa13a6b3570b58a0d31"
    variant["image_alt"] = "A traffic light."
    bank_path.write_text(json.dumps(bank), encoding="utf-8")
    report = validate(bank_path=bank_path, minimum_concepts=0, minimum_variants=0, write_reports=False)
    rejected = {reason for item in report["rejected_items"] for reason in item["reasons"]}
    assert f"{variant['variant_id']}: image alt text does not match provenance: {variant['image']}" in rejected


def test_visual_concepts_require_an_image_on_every_variant(tmp_path):
    bank = json.loads((ROOT / "data/questions.json").read_text(encoding="utf-8"))
    item = next(item for item in bank if item["question_type"] == "sign-signal-road-marking" and len(item["variants"]) > 1)
    item["variants"][1]["image"] = None
    item["variants"][1]["image_alt"] = None
    item["variants"][1]["image_provenance"] = None
    bank_path = tmp_path / "questions.json"
    bank_path.write_text(json.dumps(bank), encoding="utf-8")

    report = validate(bank_path=bank_path, minimum_concepts=0, minimum_variants=0, write_reports=False)

    rejected = {reason for item in report["rejected_items"] for reason in item["reasons"]}
    assert f"{item['variants'][1]['variant_id']}: visual concept variant is missing an image asset" in rejected


def test_source_manifest_and_extracted_pages_exist():
    assert (ROOT / "sources" / "source_manifest.json").exists()
    assert (ROOT / "sources" / "extracted-pages.jsonl").exists()
    assert (ROOT / "sources" / "alberta-drivers-guide-2026.pdf").read_bytes().startswith(b"%PDF")


def test_extracted_render_paths_exist_and_image_pages_are_recorded():
    records = [
        json.loads(line)
        for line in (ROOT / "sources" / "extracted-pages.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert records
    assert all(
        not record["rendered_image"] or (ROOT / record["rendered_image"]).is_file()
        for record in records
    )
    by_page = {record["pdf_page"]: record for record in records}
    for page in (54, 56, 99):
        assert by_page[page]["visual_content"] is True
        assert by_page[page]["visual_detection"] in {"pdf_image_metadata", "keyword+pdf_image_metadata"}


def test_image_metadata_parser_ignores_soft_masks():
    metadata = extract_guide.parse_image_metadata(
        """page num type width height color comp bpc enc interp object ID x-ppi y-ppi size ratio
           54 10 image 13 6 cmyk 4 8 image no 349 0 151 144 758B 243%
           54 11 smask 13 6 gray 1 8 image no 350 0 151 144 27B 35%
           56 12 stencil 100 200 - 1 1 image no 351 0 72 72 3K 10%
        """
    )
    assert metadata == {54: {"image_count": 1, "image_area": 78}, 56: {"image_count": 1, "image_area": 20000}}


def test_printed_page_parses_normal_driver_guide_footer():
    assert extract_guide.printed_page("2 Driver’s Guide\nIntroduction\n") == "2"
    assert extract_guide.printed_page("Page 17 Driver's Guide\nText\n") == "17"


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("sha256", "bogus", "SHA-256"),
        ("file_size_bytes", 1, "file size"),
        ("pdf_page_count", 999, "page count"),
        ("extraction", {"page_count": 999, "output": "sources/extracted-pages.jsonl"}, "JSONL count"),
    ],
)
def test_source_integrity_rejects_stale_manifest(tmp_path, field, value, message):
    manifest = json.loads((ROOT / "sources" / "source_manifest.json").read_text(encoding="utf-8"))
    if field == "extraction":
        manifest[field] = {**manifest[field], **value}
    else:
        manifest[field] = value
    manifest_path = tmp_path / "source_manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    report = validate(
        manifest_path=manifest_path,
        minimum_concepts=0,
        minimum_variants=0,
        write_reports=False,
    )
    assert not report["passed"]
    assert any(message in error for error in report["errors"])


def test_source_integrity_rejects_missing_rendered_file(tmp_path):
    manifest = json.loads((ROOT / "sources/source_manifest.json").read_text(encoding="utf-8"))
    pages = [
        json.loads(line)
        for line in (ROOT / "sources/extracted-pages.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    pages[0]["rendered_image"] = "sources/rendered-pages/missing.png"
    pages_path = tmp_path / "extracted-pages.jsonl"
    pages_path.write_text("\n".join(json.dumps(page) for page in pages) + "\n", encoding="utf-8")
    manifest_path = tmp_path / "source_manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    report = validate(
        pages_path=pages_path,
        manifest_path=manifest_path,
        minimum_concepts=0,
        minimum_variants=0,
        write_reports=False,
    )
    assert any("rendered image for page 1 is missing" in error for error in report["errors"])


def test_independent_review_preserves_live_bank_on_partial_failure(tmp_path, monkeypatch):
    draft = json.loads((ROOT / "data/questions-draft.json").read_text(encoding="utf-8"))
    draft[0]["status"] = "invalid-candidate"
    draft_path = tmp_path / "questions-draft.json"
    draft_path.write_text(json.dumps(draft), encoding="utf-8")
    live_path = tmp_path / "questions.json"
    live_path.write_text("existing live bank\n", encoding="utf-8")
    report_path = tmp_path / "semantic-review.json"
    quarantine_path = tmp_path / "semantic-review-quarantine.json"
    monkeypatch.setattr(independent_review, "DRAFT_PATH", draft_path)
    monkeypatch.setattr(independent_review, "LIVE_PATH", live_path)
    monkeypatch.setattr(independent_review, "REPORT_PATH", report_path)
    monkeypatch.setattr(independent_review, "QUARANTINE_PATH", quarantine_path)
    monkeypatch.setattr(sys, "argv", ["independent_review.py"])

    assert independent_review.main() == 1
    assert live_path.read_text(encoding="utf-8") == "existing live bank\n"
    assert report_path.exists()
    assert quarantine_path.exists()


def test_import_cli_reports_expected_user_errors(tmp_path, monkeypatch, capsys):
    missing = tmp_path / "missing.json"
    monkeypatch.setattr(sys, "argv", ["import_progress.py", str(missing), "--database", str(tmp_path / "db.sqlite3")])
    assert import_progress.main() == 1
    assert "error: input file not found" in capsys.readouterr().err

    invalid = tmp_path / "invalid.json"
    invalid.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["import_progress.py", str(invalid), "--database", str(tmp_path / "db.sqlite3")])
    assert import_progress.main() == 1
    assert "error: invalid JSON" in capsys.readouterr().err


def test_custom_pdf_override_requires_explicit_manifest(tmp_path, monkeypatch):
    custom_pdf = tmp_path / "other.pdf"
    custom_pdf.write_bytes(b"%PDF-1.7\n")
    monkeypatch.setattr(sys, "argv", ["extract_guide.py", "--pdf", str(custom_pdf)])
    with pytest.raises(SystemExit, match="explicit source metadata"):
        extract_guide.main()


def test_custom_url_requires_explicit_source_metadata():
    args = SimpleNamespace(
        url="https://example.test/other-guide.pdf",
        resource_url=None,
        title=None,
        edition=None,
        publication_date=None,
        update_date=None,
    )
    with pytest.raises(RuntimeError, match="explicit source metadata"):
        download_sources.source_metadata(args)


def test_source_promotion_rolls_back_both_artifacts_on_failure(tmp_path, monkeypatch):
    pdf = tmp_path / "guide.pdf"
    manifest = tmp_path / "manifest.json"
    staged_pdf = tmp_path / "staged-guide.pdf"
    staged_manifest = tmp_path / "staged-manifest.json"
    pdf.write_bytes(b"old pdf")
    manifest.write_text("old manifest", encoding="utf-8")
    staged_pdf.write_bytes(b"new pdf")
    staged_manifest.write_text("new manifest", encoding="utf-8")

    original_replace = download_sources.os.replace
    calls = 0

    def fail_on_manifest_promotion(source, destination):
        nonlocal calls
        calls += 1
        if calls == 4:
            raise OSError("simulated promotion failure")
        return original_replace(source, destination)

    monkeypatch.setattr(download_sources.os, "replace", fail_on_manifest_promotion)
    with pytest.raises(OSError, match="simulated promotion failure"):
        download_sources.replace_source_artifacts(staged_pdf, staged_manifest, pdf, manifest)
    assert pdf.read_bytes() == b"old pdf"
    assert manifest.read_text(encoding="utf-8") == "old manifest"
