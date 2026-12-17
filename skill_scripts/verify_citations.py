#!/usr/bin/env python3
"""
Verifies that every citation in a drafted report actually matches the source data,
before the report is shown to anyone. This exists because an LLM can misremember a
row's content while writing a report — cite row 71 but describe row 68's issue, or
paraphrase a "suggested fix" into something that was never actually said. This script
catches that class of error deterministically.

This is NOT a style check and NOT a re-run of the taxonomy judgment — it only checks
"does this citation match reality," nothing more.

Usage:
  python3 verify_citations.py <workbook_path> <claims_json_path>

claims_json format — a list of claim objects, each one of:
  {"type": "historical", "row_id": 71, "quoted_excerpt": "...", "quoted_suggested": "..."}
  {"type": "terminology", "term": "smart displays", "quoted_rule": "..."}

Returns PASS/FAIL per claim with the actual source text for comparison, so a FAIL is
directly actionable — you see immediately what the real citation should have been.
"""
import json
import sys
from pathlib import Path
from difflib import SequenceMatcher

try:
    import openpyxl
except ImportError:
    print("This script requires openpyxl (pip install openpyxl --break-system-packages)", file=sys.stderr)
    sys.exit(1)

SCRIPT_DIR = Path(__file__).parent
TERMINOLOGY_PATH = SCRIPT_DIR / "terminology_rules.json"

from audit_log_columns import read_rows

SIMILARITY_THRESHOLD = 0.5  # loose — this catches fabrication, not minor paraphrase drift


def _similar(a, b):
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def load_audit_log_rows(workbook_path):
    wb = openpyxl.load_workbook(workbook_path, data_only=True)
    ws = wb["Audit Log"]
    rows = {}
    for row in read_rows(ws):
        try:
            rows[int(row["row_id"])] = row
        except (TypeError, ValueError):
            continue
    return rows


def load_terminology_rules():
    with open(TERMINOLOGY_PATH) as f:
        return {r["term"].lower(): r for r in json.load(f)}


def verify_claims(workbook_path, claims):
    audit_rows = load_audit_log_rows(workbook_path)
    term_rules = load_terminology_rules()
    results = []

    for claim in claims:
        ctype = claim.get("type")

        if ctype == "historical":
            row_id = claim.get("row_id")
            row = audit_rows.get(row_id)
            if row is None:
                results.append({**claim, "status": "FAIL",
                                 "reason": f"row_id {row_id} does not exist in Audit Log — citation is fabricated"})
                continue

            excerpt_sim = _similar(claim.get("quoted_excerpt", ""), row["excerpt"] or "")
            suggested_sim = _similar(claim.get("quoted_suggested", ""), row["suggested"] or "")

            if excerpt_sim < SIMILARITY_THRESHOLD and claim.get("quoted_excerpt"):
                results.append({**claim, "status": "FAIL",
                                 "reason": "quoted_excerpt does not match row content",
                                 "actual_excerpt": row["excerpt"], "actual_suggested": row["suggested"],
                                 "actual_source": row["source"], "actual_stakeholder": row["stakeholder"]})
                continue
            if suggested_sim < SIMILARITY_THRESHOLD and claim.get("quoted_suggested"):
                results.append({**claim, "status": "FAIL",
                                 "reason": "quoted_suggested does not match row content",
                                 "actual_excerpt": row["excerpt"], "actual_suggested": row["suggested"],
                                 "actual_source": row["source"], "actual_stakeholder": row["stakeholder"]})
                continue

            results.append({**claim, "status": "PASS",
                             "actual_source": row["source"], "actual_stakeholder": row["stakeholder"],
                             "actual_round": row["round"]})

        elif ctype == "terminology":
            term = claim.get("term", "").lower()
            rule = term_rules.get(term)
            if rule is None:
                results.append({**claim, "status": "FAIL",
                                 "reason": f"'{claim.get('term')}' is not in terminology_rules.json — not a real rule"})
                continue
            rule_sim = _similar(claim.get("quoted_rule", ""), rule["rule"])
            if rule_sim < SIMILARITY_THRESHOLD and claim.get("quoted_rule"):
                results.append({**claim, "status": "FAIL",
                                 "reason": "quoted_rule does not match the actual rule text",
                                 "actual_rule": rule["rule"], "actual_times_seen": rule["times_seen"]})
                continue
            results.append({**claim, "status": "PASS", "actual_times_seen": rule["times_seen"]})

        else:
            results.append({**claim, "status": "SKIPPED",
                             "reason": f"Unknown claim type '{ctype}' — only 'historical' and 'terminology' are verifiable this way"})

    return results


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 verify_citations.py <workbook_path> <claims_json_path>", file=sys.stderr)
        sys.exit(1)
    with open(sys.argv[2]) as f:
        claims = json.load(f)
    results = verify_claims(sys.argv[1], claims)
    print(json.dumps(results, indent=2, default=str))

    fails = [r for r in results if r["status"] == "FAIL"]
    if fails:
        print(f"\n{len(fails)} of {len(results)} claims FAILED verification — do not present these as-is.", file=sys.stderr)
        sys.exit(1)
