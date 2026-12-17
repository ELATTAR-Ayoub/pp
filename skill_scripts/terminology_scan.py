#!/usr/bin/env python3
"""
Deterministic terminology scanner. Exact-text / regex matching only — no semantic
judgment. Run this instead of eyeballing the draft for known terms; it will not
miss a literal match and won't hallucinate one that isn't there.

Usage: python3 terminology_scan.py <draft_text_file>
Or import scan_terminology(text) directly.
"""
import json
import re
import sys
from pathlib import Path

RULES_PATH = Path(__file__).parent / "terminology_rules.json"


def load_rules():
    with open(RULES_PATH) as f:
        return json.load(f)


CONTEXT_HINTS = {
    "add": ["slot-in", "slot in", "OPS", "swap"],
}

# Very common words need a context window check, or every draft would false-positive.
LOW_PRECISION_TERMS = {"add"}

# "just" can't be reliably filtered by nearby keywords the way "add" can — the risky
# usage is a grammatical pattern (a minimizer before an effort/comparison claim), not
# a topic. Match the two specific constructions actually seen historically instead of
# every occurrence of the word.
JUST_PATTERNS = [
    (r"\bjust\s+by\s+\w+ing\b", "'just by [verb]ing' — minimizes the effort described"),
    (r"\bjust\s+as\s+\w+\b(?!\s+as\b)", "'just as [x]' with no completing comparison — vague, no stated comparison point"),
]


def scan_terminology(text):
    rules = load_rules()
    hits = []
    for rule in rules:
        term = rule["term"]
        match_type = rule["match_type"]
        aliases = rule.get("aliases", [])
        all_terms = [term] + aliases

        # "just" uses specific construction patterns, not blind word matching
        if match_type == "hedging_word" and term.lower() == "just":
            for pattern, pattern_desc in JUST_PATTERNS:
                for m in re.finditer(pattern, text, re.IGNORECASE):
                    start = max(0, m.start() - 60)
                    end = min(len(text), m.end() + 60)
                    context = text[start:end].replace("\n", " ")
                    hits.append({
                        "matched_text": m.group(),
                        "rule_term": term,
                        "context": f"...{context}...",
                        "correct_form": rule["correct_form"],
                        "rule": f"{rule['rule']} (matched pattern: {pattern_desc})",
                        "times_seen_historically": rule["times_seen"],
                        "status": rule["status"],
                        "match_type": match_type,
                        "needs_judgment": True,
                        "position": m.start(),
                    })
            continue  # skip the generic word-boundary path below for this rule

        for t in all_terms:
            flags = re.IGNORECASE if match_type != "exact_word_case_sensitive" else 0
            pattern = r"\b" + re.escape(t) + r"\b"
            matches = list(re.finditer(pattern, text, flags))

            for m in matches:
                start = max(0, m.start() - 60)
                end = min(len(text), m.end() + 60)
                context = text[start:end].replace("\n", " ")

                # Context-window filter for high-noise common words
                if term.lower() in LOW_PRECISION_TERMS:
                    hints = CONTEXT_HINTS.get(term.lower(), [])
                    if hints and not any(h.lower() in context.lower() for h in hints):
                        continue  # skip — no supporting context nearby, likely not a real hit

                hits.append({
                    "matched_text": m.group(),
                    "rule_term": term,
                    "context": f"...{context}...",
                    "correct_form": rule["correct_form"],
                    "rule": rule["rule"],
                    "times_seen_historically": rule["times_seen"],
                    "status": rule["status"],
                    "match_type": match_type,
                    "needs_judgment": match_type in ("hedging_word", "context_dependent"),
                    "position": m.start(),
                })
    hits.sort(key=lambda h: h["position"])
    return hits


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 terminology_scan.py <draft_text_file>", file=sys.stderr)
        sys.exit(1)
    with open(sys.argv[1]) as f:
        draft_text = f.read()
    results = scan_terminology(draft_text)
    print(json.dumps(results, indent=2))
