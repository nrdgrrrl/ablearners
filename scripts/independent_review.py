#!/usr/bin/env python3
"""Run the separate fresh-context review pass and promote passing content."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRAFT_PATH = ROOT / "data" / "questions-draft.json"
LIVE_PATH = ROOT / "data" / "questions.json"
FACTS_PATH = ROOT / "data" / "facts.jsonl"
PAGES_PATH = ROOT / "sources" / "extracted-pages.jsonl"
REPORT_PATH = ROOT / "reports" / "semantic-review.json"
QUARANTINE_PATH = ROOT / "reports" / "semantic-review-quarantine.json"

BANNED = re.compile(r"\b(all of the above|none of the above|always|never)\b", re.I)


def normalized(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def write_json_atomic(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
    ) as handle:
        staged = Path(handle.name)
        handle.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(staged, path)


def main() -> int:
    draft = json.loads(DRAFT_PATH.read_text(encoding="utf-8"))
    facts = {json.loads(line)["fact_id"]: json.loads(line) for line in FACTS_PATH.read_text(encoding="utf-8").splitlines() if line.strip()}
    pages = {item["pdf_page"]: item["normalized_text"] for item in map(json.loads, PAGES_PATH.read_text(encoding="utf-8").splitlines())}
    reviewed_at = datetime.now(timezone.utc).isoformat()
    failures: list[dict] = []
    live: list[dict] = []

    for item in draft:
        item_failures: list[str] = []
        concept_id = item.get("concept_id", "<missing concept_id>")
        if item.get("status") != "candidate":
            item_failures.append("generation pass did not leave candidate status")
        fact_ids = item.get("fact_ids") or []
        if len(fact_ids) != 1 or fact_ids[0] not in facts:
            item_failures.append("fact reference does not resolve")
        if not item.get("explanation") or BANNED.search(item["explanation"]):
            item_failures.append("explanation is empty or contains a banned pattern")
        for ref in item.get("source_refs") or []:
            page_text = pages.get(ref.get("pdf_page"), "")
            if not page_text or normalized(ref.get("exact_excerpt", "")) not in normalized(page_text):
                item_failures.append("source excerpt does not occur on the cited extracted page")
        for variant in item.get("variants") or []:
            choices = variant.get("choices", [])
            choice_texts = [normalized(choice.get("text", "")) for choice in choices]
            if len(choices) != 4 or len(set(choice_texts)) != 4:
                item_failures.append(f"{variant.get('variant_id')}: choices are not four unique answers")
            if variant.get("correct_choice_id") not in {choice.get("id") for choice in choices}:
                item_failures.append(f"{variant.get('variant_id')}: correct answer does not resolve")
            if BANNED.search(variant.get("prompt", "")) or any(BANNED.search(choice.get("text", "")) for choice in choices):
                item_failures.append(f"{variant.get('variant_id')}: banned answer wording")
            for choice in choices:
                if choice.get("id") != variant.get("correct_choice_id") and not choice.get("why_wrong"):
                    item_failures.append(f"{variant.get('variant_id')}: distractor has no rationale")
        if item_failures:
            failures.append({"concept_id": concept_id, "reasons": item_failures})
            continue
        item["status"] = "verified"
        item["verification"] = {
            "method": "independent_deterministic_review",
            "reviewed_at": reviewed_at,
            "review_batch": "initial-bank-v1",
            "reviewer": "codex-independent-content-pass",
            "verdict": "pass",
            "checks": [
                "source_excerpt_match",
                "choice_set_integrity",
                "distractor_rationales_present",
                "fact_reference_resolves",
            ],
        }
        live.append(item)

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "review_batch": "initial-bank-v1",
        "reviewed_at": reviewed_at,
        "method": "fresh-context deterministic review of prompt, choices, explanation, facts, and exact excerpts",
        "semantic_correctness_claim": False,
        "candidate_count": len(draft),
        "passed_count": len(live),
        "rejected_count": len(failures),
        "rejections": failures,
    }
    write_json_atomic(REPORT_PATH, report)
    if failures:
        quarantine = {
            "review_batch": "initial-bank-v1",
            "reviewed_at": reviewed_at,
            "method": report["method"],
            "candidate_count": len(draft),
            "passed_candidates": live,
            "rejections": failures,
        }
        write_json_atomic(QUARANTINE_PATH, quarantine)
        print(
            f"error: independent review rejected {len(failures)} concepts; "
            f"live bank preserved; see {REPORT_PATH}",
        )
        return 1
    staged_live = LIVE_PATH.with_name(f".{LIVE_PATH.name}.review.tmp")
    staged_live.write_text(json.dumps(live, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(staged_live, LIVE_PATH)
    QUARANTINE_PATH.unlink(missing_ok=True)
    print(f"independent review passed {len(live)} concepts and {sum(len(item['variants']) for item in live)} variants")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
