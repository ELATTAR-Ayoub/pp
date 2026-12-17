#!/usr/bin/env python3
"""
Deterministic format & compliance checker. Character counting and structural-element
detection — no semantic judgment needed for these, so don't estimate character counts,
run this.

Usage: python3 format_check.py <draft_text_file> <channel>
Or import run_format_checks(text, channel, fields=None) directly.

`fields` (optional dict) lets the caller pass explicitly-labeled fields (e.g.
{"headline": "...", "description": "..."}) for accurate per-field char-limit checks.
Without it, the script does a best-effort scan of the raw text for lines that look
like labeled fields (e.g. "Headline: ...").
"""
import json
import re
import sys
from pathlib import Path

RULES_PATH = Path(__file__).parent / "format_rules.json"

EMOJI_PATTERN = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF]"
)
DATE_PATTERN = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}(-\d{1,2})?\b",
    re.IGNORECASE,
)


def load_rules():
    with open(RULES_PATH) as f:
        return json.load(f)


def _extract_labeled_fields(text):
    """Best-effort extraction of 'Label: value' lines for char-limit checks."""
    fields = {}
    for line in text.split("\n"):
        m = re.match(r"\s*(Headline|Description|Subject(?: Line)?|Preview(?: Line)?)\s*:\s*(.+)", line, re.IGNORECASE)
        if m:
            label = m.group(1).lower().replace(" line", "").strip()
            fields.setdefault(label, []).append(m.group(2).strip())
    return fields


def run_format_checks(text, channel, fields=None):
    rules = load_rules()
    channel = channel.lower()
    findings = []

    if fields is None:
        fields = _extract_labeled_fields(text)

    # Character limits
    for rule in rules["char_limits"]:
        if channel not in [c.lower() for c in rule["applies_to_channel"]] and "*" not in rule["applies_to_channel"]:
            continue
        hint = rule["field_hint"]
        values = fields.get(hint, [])
        for v in values:
            length = len(v)
            if length > rule["max_chars"]:
                findings.append({
                    "rule": rule["rule"],
                    "status": "VIOLATION",
                    "detail": f"\"{v}\" is {length} characters — exceeds {rule['max_chars']} character limit by {length - rule['max_chars']}",
                })
            else:
                findings.append({
                    "rule": rule["rule"],
                    "status": "OK",
                    "detail": f"\"{v}\" is {length} characters — within {rule['max_chars']} character limit",
                })

    # Required elements
    for rule in rules["required_elements"]:
        if channel not in [c.lower() for c in rule["applies_to_channel"]]:
            continue
        found = any(hint.lower() in text.lower() for hint in rule["look_for"])
        findings.append({
            "rule": rule["rule"],
            "status": "OK" if found else "MISSING",
            "detail": "Found" if found else f"No match for any of: {rule['look_for']}",
        })

    # Forbidden elements
    for rule in rules["forbidden_elements"]:
        if channel not in [c.lower() for c in rule["applies_to_channel"]]:
            continue
        if rule["check"] == "emoji_regex":
            found = EMOJI_PATTERN.findall(text)
            findings.append({
                "rule": rule["rule"],
                "status": "VIOLATION" if found else "OK",
                "detail": f"Found emoji(s): {found}" if found else "No emojis found",
            })

    # Symbol requirements (trademark)
    for rule in rules["symbol_requirements"]:
        for brand in rule["brand_terms"]:
            for m in re.finditer(r"\b" + re.escape(brand) + r"\b", text):
                window = text[m.end():m.end() + 5]
                has_symbol = rule["required_symbol"] in window or "(R)" in window or "(TM)" in window
                findings.append({
                    "rule": rule["rule"],
                    "status": "OK" if has_symbol else "MISSING",
                    "detail": f"'{brand}' at position {m.start()} — symbol {'present' if has_symbol else 'missing'}",
                })
                break  # only flag first mention per brand term, per the rule's own note

    # Date staleness risk (informational only — needs human judgment on evergreen vs. campaign-specific)
    for rule in rules["date_risk"]:
        if channel not in [c.lower() for c in rule["applies_to_channel"]]:
            continue
        dates_found = DATE_PATTERN.findall(text)
        if dates_found:
            findings.append({
                "rule": rule["rule"],
                "status": "NEEDS_JUDGMENT",
                "detail": f"Specific date(s) found in copy — confirm this is a one-time send, not evergreen/nurture content: {DATE_PATTERN.findall(text)}",
            })

    return findings


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 format_check.py <draft_text_file> <channel>", file=sys.stderr)
        sys.exit(1)
    with open(sys.argv[1]) as f:
        draft_text = f.read()
    results = run_format_checks(draft_text, sys.argv[2])
    print(json.dumps(results, indent=2))
