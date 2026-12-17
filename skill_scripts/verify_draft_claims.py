#!/usr/bin/env python3
"""
Verifies claims made ABOUT THE DRAFT ITSELF (counts, presence/absence, quoted
phrases) against the literal draft text, before those claims are allowed into a
report. This exists because verify_citations.py only checks claims against the
Audit Log; it says nothing about whether a claim about the submitted copy is
actually true of that copy. Three real failure modes this catches:

  - "EdTech appears 3 times" when it actually appears once -> count mismatch
  - "missing (R) after ViewSonic" when one is actually present -> false absence
  - referencing a product/phrase that never appears in the draft at all -> fabrication

Usage:
  python3 verify_draft_claims.py <draft_text_file> <claims_json_path>

claims_json format - a list of claim objects, each one of:
  {"type": "count", "term": "EdTech", "claimed_count": 3}
  {"type": "presence", "term": "\u00ae", "claimed": "missing", "near_term": "ViewSonic", "window": 15}
  {"type": "quote_exists", "quoted_text": "XG2536"}
"""
import json
import re
import sys


def check_count(text, claim):
    term = claim["term"]
    actual = len(re.findall(re.escape(term), text, re.IGNORECASE))
    claimed = claim["claimed_count"]
    if actual == claimed:
        return {"status": "PASS", "actual_count": actual}
    return {"status": "FAIL", "reason": f"Claimed {claimed} occurrence(s) of \"{term}\", draft actually has {actual}",
            "actual_count": actual}


def check_presence(text, claim):
    term = claim["term"]
    near = claim.get("near_term")
    window = claim.get("window", 15)
    claimed = claim["claimed"]  # "present" or "missing"

    if near:
        # Check within `window` characters after each occurrence of near_term
        found_near = False
        occurrences = []
        for m in re.finditer(re.escape(near), text, re.IGNORECASE):
            snippet = text[m.end():m.end() + window]
            occurrences.append(snippet)
            if term in snippet:
                found_near = True
        actual = "present" if found_near else "missing"
        if actual == claimed:
            return {"status": "PASS", "actual": actual}
        return {"status": "FAIL",
                "reason": f"Claimed \"{term}\" is {claimed} near \"{near}\", but it's actually {actual}",
                "context_checked": occurrences[:5]}
    else:
        found = term in text
        actual = "present" if found else "missing"
        if actual == claimed:
            return {"status": "PASS", "actual": actual}
        return {"status": "FAIL", "reason": f"Claimed \"{term}\" is {claimed}, but it's actually {actual}"}


def check_quote_exists(text, claim):
    quoted = claim["quoted_text"]
    if quoted.lower() in text.lower():
        return {"status": "PASS"}
    return {"status": "FAIL",
            "reason": f"Quoted text \"{quoted}\" does not appear anywhere in the draft, this looks fabricated"}


CHECKERS = {"count": check_count, "presence": check_presence, "quote_exists": check_quote_exists}


def verify_claims(draft_text, claims):
    results = []
    for claim in claims:
        ctype = claim.get("type")
        checker = CHECKERS.get(ctype)
        if not checker:
            results.append({**claim, "status": "SKIPPED", "reason": f"Unknown claim type '{ctype}'"})
            continue
        result = checker(draft_text, claim)
        results.append({**claim, **result})
    return results


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 verify_draft_claims.py <draft_text_file> <claims_json_path>", file=sys.stderr)
        sys.exit(1)
    with open(sys.argv[1]) as f:
        draft_text = f.read()
    with open(sys.argv[2]) as f:
        claims = json.load(f)

    results = verify_claims(draft_text, claims)
    print(json.dumps(results, indent=2))

    fails = [r for r in results if r["status"] == "FAIL"]
    if fails:
        print(f"\n{len(fails)} of {len(results)} claims FAILED verification against the actual draft text.", file=sys.stderr)
        sys.exit(1)
