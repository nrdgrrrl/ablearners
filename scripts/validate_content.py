#!/usr/bin/env python3
"""Deterministic source, schema, duplication, and coverage validation."""

from __future__ import annotations

import argparse
import difflib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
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
    pages = {item.get("pdf_page"): item.get("normalized_text", "") for item in load_jsonl(pages_path)}
    errors: list[str] = []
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
        if qtype == "sign-signal-road-marking":
            visual_concepts.add(concept_id)
        if qtype == "rule-scenario":
            rule_concepts.add(concept_id)
        if item.get("status") != "verified":
            item_errors.append("active item is not verified")
        verification = item.get("verification") or {}
        required_checks = {"source_excerpt_match", "single_correct_answer", "distractor_review", "semantic_source_review"}
        if verification.get("verdict") != "pass" or not required_checks.issubset(set(verification.get("checks", []))):
            item_errors.append("independent semantic review did not pass")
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

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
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
            f"**Guide pages:** {manifest.get('pdf_page_count')} (extracted {manifest.get('extraction', {}).get('page_count', '?')})",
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
