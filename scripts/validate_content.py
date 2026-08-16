#!/usr/bin/env python3
"""Deterministic source, schema, duplication, and coverage validation."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VISUAL_PROVENANCE_PATH = ROOT / "data" / "visual-provenance.json"
TOPICS = {
    "licensing-information",
    "traffic-control",
    "basics-of-driving",
    "intersections-and-right-of-way",
    "highways-and-freeways",
    "emergency-and-challenging-conditions",
    "responsible-driving",
    "sharing-the-road",
    "driving-within-the-law",
    "towing-a-trailer",
}
QUESTION_TYPES = {"rule-scenario", "sign-signal-road-marking"}
BANNED = re.compile(r"\b(all of the above|none of the above|always|never)\b", re.I)


def normalized(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pdf_page_count(path: Path) -> int:
    result = subprocess.run(["pdfinfo", str(path)], check=True, capture_output=True, text=True)
    for line in result.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":", 1)[1].strip())
    raise ValueError("pdfinfo did not report a page count")


def source_path(manifest: dict) -> Path:
    declared = manifest.get("file")
    if not isinstance(declared, str) or not declared:
        raise ValueError("source manifest does not declare a PDF file")
    path = Path(declared)
    return (path if path.is_absolute() else ROOT / path).resolve()


def validate_source_integrity(manifest: dict, pages_path: Path) -> tuple[list[dict], dict, list[str]]:
    """Verify manifest identity and every extracted/rendered source artifact."""

    errors: list[str] = []
    integrity: dict[str, object] = {}
    try:
        pdf = source_path(manifest)
    except ValueError as exc:
        return [], integrity, [str(exc)]
    if not pdf.is_file():
        return [], integrity, [f"source PDF is missing: {pdf}"]

    actual_hash = sha256(pdf)
    actual_size = pdf.stat().st_size
    integrity.update(
        {
            "file": str(pdf),
            "manifest_sha256": manifest.get("sha256"),
            "actual_sha256": actual_hash,
            "sha256_match": manifest.get("sha256") == actual_hash,
            "manifest_file_size_bytes": manifest.get("file_size_bytes"),
            "actual_file_size_bytes": actual_size,
            "file_size_match": manifest.get("file_size_bytes") == actual_size,
        }
    )
    if manifest.get("sha256") != actual_hash:
        errors.append("source PDF SHA-256 does not match source_manifest.json")
    if manifest.get("file_size_bytes") != actual_size:
        errors.append("source PDF file size does not match source_manifest.json")
    try:
        actual_pages = pdf_page_count(pdf)
        integrity["actual_pdf_page_count"] = actual_pages
        integrity["manifest_pdf_page_count"] = manifest.get("pdf_page_count")
        integrity["pdf_page_count_match"] = manifest.get("pdf_page_count") == actual_pages
        if manifest.get("pdf_page_count") != actual_pages:
            errors.append("source PDF page count does not match source_manifest.json")
    except (FileNotFoundError, OSError, subprocess.CalledProcessError, ValueError) as exc:
        actual_pages = None
        integrity["pdf_page_count_error"] = str(exc)
        errors.append(f"could not verify source PDF page count: {exc}")

    try:
        page_records = load_jsonl(pages_path)
    except (OSError, json.JSONDecodeError) as exc:
        return [], integrity, errors + [f"could not load extracted pages: {exc}"]
    extraction = manifest.get("extraction") or {}
    declared_extracted_count = extraction.get("page_count")
    integrity["extracted_jsonl_count"] = len(page_records)
    integrity["manifest_extracted_page_count"] = declared_extracted_count
    if declared_extracted_count != len(page_records):
        errors.append("extracted JSONL count does not match source_manifest.json")
    if actual_pages is not None and len(page_records) != actual_pages:
        errors.append("extracted JSONL count does not match the source PDF page count")
    declared_output = extraction.get("output")
    if isinstance(declared_output, str):
        output_path = Path(declared_output)
        output_path = (output_path if output_path.is_absolute() else ROOT / output_path).resolve()
        if output_path != pages_path.resolve():
            errors.append("source manifest extraction output does not match the validated JSONL")

    seen_pages: set[int] = set()
    for record in page_records:
        page = record.get("pdf_page")
        if not isinstance(page, int) or page < 1:
            errors.append("extracted page record has an invalid pdf_page")
            continue
        if page in seen_pages:
            errors.append(f"extracted page {page} is duplicated")
        seen_pages.add(page)
        rendered = record.get("rendered_image")
        if rendered is None:
            if record.get("visual_content"):
                errors.append(f"visual page {page} has no rendered image path")
            continue
        if not isinstance(rendered, str) or not rendered:
            errors.append(f"page {page} has an invalid rendered image path")
            continue
        render_path = Path(rendered)
        render_path = (render_path if render_path.is_absolute() else ROOT / render_path).resolve()
        if not render_path.is_file():
            errors.append(f"rendered image for page {page} is missing: {rendered}")
    if actual_pages is not None and seen_pages != set(range(1, actual_pages + 1)):
        errors.append("extracted JSONL does not contain exactly one record for every PDF page")
    return page_records, integrity, errors


def validate(
    bank_path: Path = ROOT / "data" / "questions.json",
    facts_path: Path = ROOT / "data" / "facts.jsonl",
    pages_path: Path = ROOT / "sources" / "extracted-pages.jsonl",
    manifest_path: Path = ROOT / "sources" / "source_manifest.json",
    minimum_concepts: int = 90,
    minimum_variants: int = 120,
    write_reports: bool = True,
) -> dict:
    bank = json.loads(bank_path.read_text(encoding="utf-8"))
    facts_list = load_jsonl(facts_path)
    facts = {fact.get("fact_id"): fact for fact in facts_list}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    provenance_errors: list[str] = []
    try:
        visual_provenance = json.loads(VISUAL_PROVENANCE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        visual_provenance = {"source": {}, "assets": {}}
        provenance_errors.append(f"could not load visual provenance: {exc}")
    provenance_source = visual_provenance.get("source") or {}
    provenance_assets = visual_provenance.get("assets") or {}
    provenance_alt_texts = visual_provenance.get("alt_texts") or {}
    if provenance_source.get("source_url") != manifest.get("direct_pdf_url"):
        provenance_errors.append("visual provenance source URL does not match source_manifest.json")
    if provenance_source.get("sha256") != manifest.get("sha256"):
        provenance_errors.append("visual provenance source SHA-256 does not match source_manifest.json")
    if set(provenance_alt_texts) != set(provenance_assets):
        provenance_errors.append("visual provenance alt-text coverage does not match asset coverage")
    page_records, source_integrity, source_errors = validate_source_integrity(manifest, pages_path)
    pages = {item.get("pdf_page"): item.get("normalized_text", "") for item in page_records}
    static_root = (ROOT / "static").resolve()
    errors: list[str] = []
    errors.extend(source_errors)
    errors.extend(provenance_errors)
    rejected: list[dict] = []
    concept_ids: set[str] = set()
    variant_ids: set[str] = set()
    choice_ids: set[str] = set()
    prompts: list[tuple[str, str]] = []
    topic_counts: Counter[str] = Counter()
    type_counts: Counter[str] = Counter()
    visual_concepts: set[str] = set()
    rule_concepts: set[str] = set()
    verification_passes = 0
    asset_hashes: dict[str, str] = {}

    for item in bank:
        concept_id = item.get("concept_id")
        item_errors: list[str] = []
        if not concept_id or concept_id in concept_ids:
            item_errors.append("duplicate or missing concept_id")
        concept_ids.add(concept_id)
        topic = item.get("topic")
        qtype = item.get("question_type")
        topic_counts[topic] += 1
        type_counts[qtype] += 1
        if topic not in TOPICS:
            item_errors.append("unknown topic")
        if qtype not in QUESTION_TYPES:
            item_errors.append("unknown question type")
        if qtype == "rule-scenario":
            rule_concepts.add(concept_id)
        if item.get("status") != "verified":
            item_errors.append("active item is not verified")
        verification = item.get("verification") or {}
        required_checks = {
            "source_excerpt_match",
            "choice_set_integrity",
            "distractor_rationales_present",
            "fact_reference_resolves",
        }
        if verification.get("verdict") != "pass" or not required_checks.issubset(set(verification.get("checks", []))):
            item_errors.append("independent deterministic review did not pass")
        else:
            verification_passes += 1
        fact_ids = item.get("fact_ids") or []
        if not fact_ids:
            item_errors.append("missing fact_id")
        for fact_id in fact_ids:
            if fact_id not in facts:
                item_errors.append(f"missing fact record: {fact_id}")
        refs = item.get("source_refs") or []
        if not refs:
            item_errors.append("missing source reference")
        for ref in refs:
            page = ref.get("pdf_page")
            excerpt = ref.get("exact_excerpt", "")
            if not page or not ref.get("section") or not excerpt:
                item_errors.append("source reference missing page, section, or excerpt")
            if re.sub(r"\s+", " ", excerpt).strip().casefold() not in re.sub(r"\s+", " ", pages.get(page, "")).strip().casefold():
                item_errors.append(f"excerpt missing from extracted page {page}")
        has_valid_image = False
        for variant in item.get("variants") or []:
            variant_id = variant.get("variant_id")
            if not variant_id or variant_id in variant_ids:
                item_errors.append(f"duplicate or missing variant_id: {variant_id}")
            variant_ids.add(variant_id)
            prompt = variant.get("prompt", "")
            if not prompt:
                item_errors.append(f"{variant_id}: missing prompt")
            prompts.append((variant_id, normalized(prompt)))
            if BANNED.search(prompt):
                item_errors.append(f"{variant_id}: banned prompt wording")
            choices = variant.get("choices") or []
            if len(choices) != 4:
                item_errors.append(f"{variant_id}: expected exactly four choices")
            choice_texts: set[str] = set()
            for choice in choices:
                choice_id = choice.get("id")
                scoped_choice_id = f"{variant_id}:{choice_id}"
                if not choice_id or scoped_choice_id in choice_ids:
                    item_errors.append(f"duplicate or missing choice_id: {choice_id}")
                choice_ids.add(scoped_choice_id)
                text = choice.get("text", "")
                key = normalized(text)
                if not key or key in choice_texts:
                    item_errors.append(f"{variant_id}: duplicate or empty choice text")
                choice_texts.add(key)
                if BANNED.search(text):
                    item_errors.append(f"{variant_id}: banned answer wording")
                if choice_id != variant.get("correct_choice_id") and not choice.get("why_wrong"):
                    item_errors.append(f"{variant_id}: distractor missing rationale")
            if variant.get("correct_choice_id") not in {choice.get("id") for choice in choices}:
                item_errors.append(f"{variant_id}: invalid correct_choice_id")
            image = variant.get("image")
            if image is not None:
                if not isinstance(image, str) or not image.strip():
                    item_errors.append(f"{variant_id}: invalid image path")
                else:
                    image_path = (static_root / image).resolve()
                    if Path(image).is_absolute() or static_root not in image_path.parents:
                        item_errors.append(f"{variant_id}: invalid image path")
                    elif not image_path.is_file():
                        item_errors.append(f"{variant_id}: missing image asset: {image}")
                    elif not isinstance(variant.get("image_alt"), str) or not variant["image_alt"].strip():
                        item_errors.append(f"{variant_id}: missing image alt text")
                    else:
                        expected_alt = provenance_alt_texts.get(image)
                        if expected_alt is None:
                            item_errors.append(f"{variant_id}: missing provenance alt text: {image}")
                        elif variant["image_alt"] != expected_alt:
                            item_errors.append(f"{variant_id}: image alt text does not match provenance: {image}")
                        asset = provenance_assets.get(image)
                        if not isinstance(asset, dict):
                            item_errors.append(f"{variant_id}: missing visual provenance: {image}")
                        else:
                            required_provenance = {"source_page", "source_url", "crop_identity", "sha256"}
                            if not required_provenance.issubset(asset):
                                item_errors.append(f"{variant_id}: incomplete visual provenance: {image}")
                            if asset.get("source_url") != manifest.get("direct_pdf_url"):
                                item_errors.append(f"{variant_id}: visual provenance URL does not match source PDF")
                            if not isinstance(asset.get("source_page"), int) or asset["source_page"] < 1:
                                item_errors.append(f"{variant_id}: visual provenance has invalid source page")
                            crop_box = asset.get("crop_box")
                            if not isinstance(crop_box, list) or len(crop_box) != 4 or any(not isinstance(value, int) or value <= 0 for value in crop_box[2:]):
                                item_errors.append(f"{variant_id}: visual provenance has invalid crop box")
                            if not isinstance(asset.get("crop_identity"), str) or not asset["crop_identity"].strip():
                                item_errors.append(f"{variant_id}: visual provenance has no crop identity")
                            bank_provenance = variant.get("image_provenance")
                            if bank_provenance != asset:
                                item_errors.append(f"{variant_id}: embedded visual provenance is stale")
                            actual_hash = asset_hashes.setdefault(image, sha256(image_path))
                            if asset.get("sha256") != actual_hash:
                                item_errors.append(f"{variant_id}: visual provenance hash mismatch: {image}")
                            else:
                                has_valid_image = True
            elif qtype == "sign-signal-road-marking":
                item_errors.append(f"{variant_id}: visual concept variant is missing an image asset")
        if qtype == "sign-signal-road-marking":
            if not has_valid_image:
                item_errors.append("visual concept has no valid image asset")
            else:
                visual_concepts.add(concept_id)
        if item_errors:
            rejected.append({"concept_id": concept_id, "reasons": sorted(set(item_errors))})

    duplicate_prompts: list[dict] = []
    for index, (left_id, left) in enumerate(prompts):
        for right_id, right in prompts[index + 1 :]:
            if left and right and difflib.SequenceMatcher(None, left, right).ratio() >= 0.93:
                duplicate_prompts.append({"left": left_id, "right": right_id, "similarity": round(difflib.SequenceMatcher(None, left, right).ratio(), 3)})
    if duplicate_prompts:
        errors.append("duplicate or near-duplicate prompts detected")
    if len(concept_ids) < minimum_concepts:
        errors.append(f"fewer than {minimum_concepts} verified concepts")
    if len(variant_ids) < minimum_variants:
        errors.append(f"fewer than {minimum_variants} verified variants")
    if len(visual_concepts) < 30:
        errors.append("fewer than 30 sign, signal, or road-marking concepts")
    if len(rule_concepts) < 50:
        errors.append("fewer than 50 rule or scenario concepts")
    missing_topics = sorted(TOPICS - set(topic_counts))
    if missing_topics:
        errors.append("missing major topic coverage: " + ", ".join(missing_topics))
    if rejected:
        errors.append(f"{len(rejected)} active concepts failed deterministic checks")

    report = {
        "passed": not errors,
        "errors": errors,
        "source": {
            "resource_url": manifest.get("resource_url"),
            "direct_pdf_url": manifest.get("direct_pdf_url"),
            "edition": manifest.get("edition"),
            "downloaded_at": manifest.get("downloaded_at"),
            "sha256": manifest.get("sha256"),
            "pdf_page_count": manifest.get("pdf_page_count"),
            "extraction": manifest.get("extraction"),
            "integrity": source_integrity,
        },
        "visual_provenance": {
            "path": str(VISUAL_PROVENANCE_PATH),
            "asset_count": len(provenance_assets),
            "embedded_variant_count": sum(
                1
                for item in bank
                for variant in item.get("variants") or []
                if variant.get("image_provenance")
            ),
        },
        "counts": {
            "facts": len(facts_list),
            "concepts": len(concept_ids),
            "variants": len(variant_ids),
            "choices": len(choice_ids),
            "visual_concepts": len(visual_concepts),
            "rule_scenario_concepts": len(rule_concepts),
            "verification_passes": verification_passes,
            "rejected_items": len(rejected),
        },
        "by_topic": dict(sorted(topic_counts.items())),
        "by_question_type": dict(sorted(type_counts.items())),
        "duplicate_and_ambiguity_checks": {
            "near_duplicate_threshold": 0.93,
            "near_duplicate_prompts": duplicate_prompts,
            "duplicate_choice_text": not any("duplicate or empty choice text" in reason for item in rejected for reason in item["reasons"]),
        },
        "coverage_gaps": missing_topics,
        "rejected_items": rejected,
    }
    if write_reports:
        reports_dir = ROOT / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        (reports_dir / "content-audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        lines = [
            "# Content audit",
            "",
            f"**Result:** {'PASS' if report['passed'] else 'FAIL'}",
            f"**Guide SHA-256:** `{manifest.get('sha256')}`",
            f"**Guide pages:** {manifest.get('pdf_page_count')} (extracted {len(page_records)})",
            "",
            "## Bank counts",
            "",
            f"- Facts: {len(facts_list)}",
            f"- Verified concepts: {len(concept_ids)}",
            f"- Verified variants: {len(variant_ids)}",
            f"- Sign/signal/road-marking concepts: {len(visual_concepts)}",
            f"- Rule/scenario concepts: {len(rule_concepts)}",
            f"- Independent review passes: {verification_passes}",
            f"- Rejected active items: {len(rejected)}",
            "",
            "## Concepts by topic",
            "",
        ]
        lines.extend(f"- {topic}: {count}" for topic, count in sorted(topic_counts.items()))
        lines.extend(["", "## Checks", "", f"- Near-duplicate threshold: 0.93; matches: {len(duplicate_prompts)}", f"- Coverage gaps: {', '.join(missing_topics) if missing_topics else 'none'}"])
        if errors:
            lines.extend(["", "## Errors", "", *[f"- {error}" for error in errors]])
        (reports_dir / "content-audit.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bank", type=Path, default=ROOT / "data" / "questions.json")
    parser.add_argument("--facts", type=Path, default=ROOT / "data" / "facts.jsonl")
    parser.add_argument("--pages", type=Path, default=ROOT / "sources" / "extracted-pages.jsonl")
    parser.add_argument("--manifest", type=Path, default=ROOT / "sources" / "source_manifest.json")
    parser.add_argument("--minimum-concepts", type=int, default=90)
    parser.add_argument("--minimum-variants", type=int, default=120)
    args = parser.parse_args()
    report = validate(args.bank, args.facts, args.pages, args.manifest, args.minimum_concepts, args.minimum_variants)
    print(json.dumps({"passed": report["passed"], "errors": report["errors"], "counts": report["counts"]}, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
