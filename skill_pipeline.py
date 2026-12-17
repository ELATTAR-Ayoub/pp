"""
The qa-draft-check skill, step for step, on Gemini.

Every file the skill ships is used the way SKILL.md says to use it:
  Step 1   identify assets / channel / vertical / product           SKILL.md "Step 1" text  -> model
  Step 2A  historical precedent                                     lookup_precedent.py (unchanged) -> model judges relevance
  Step 2B  terminology                                              terminology_scan.py (unchanged); needs_judgment hits -> model
  Step 2C  format checklist                                         format_check.py (unchanged); NEEDS_JUDGMENT -> model
  Step 2D  taxonomy patterns                                        taxonomy.md + all references -> model (lenses, claim audit, image check)
  Step 2E  legal disclaimer                                         legal-disclaimers.md -> model names the variant
  Step 3a  citations vs Audit Log                                   verify_citations.py (unchanged)
  Step 3b  claims vs the draft                                      verify_draft_claims.py (unchanged)
  Step 4   report, skill's order and tiers (CONFIRMED / LIKELY / WEAK PRECEDENT)
Additions that are not in the skill are marked ADDED.
"""
import concurrent.futures as cf, json, re, sys
from pathlib import Path
import pipeline as p
from lookup_precedent import lookup_precedent            # skill scripts, imported as-is
import verify_citations, verify_draft_claims
from audit_log_columns import read_rows
import openpyxl

S, A, O, B, I = "STRING", "ARRAY", "OBJECT", "BOOLEAN", "INTEGER"
SKILL = p.rd("refs/SKILL.md")


def sec(start, end):
    a = SKILL.index(start)
    return SKILL[a:SKILL.index(end, a + 1)].strip()


SK_STEP1 = sec("## Step 1", "## Step 2")
SK_A = sec("### A. Historical precedent", "### B.")
SK_B = sec("### B. Terminology", "### C.")
SK_C = sec("### C. Format Checklist", "### D.")
SK_D = sec("### D. Taxonomy patterns", "### E.")
SK_E = sec("### E. Legal Disclaimer check", "## Step 3")
SK_HONESTY = SKILL[SKILL.index("## Honesty and scope"):]


# ---------------------------------------------------------------- Step 1
def workbook_vocab(wb_path):
    ws = openpyxl.load_workbook(wb_path, data_only=True)["Audit Log"]
    rows = list(read_rows(ws))
    return rows, {k: sorted({str(r[k]) for r in rows if r[k]}) for k in ("vertical", "channel", "product_family")}


def identify(model, st, vocab):
    """Skill Step 1, plus mapping to the workbook's own spellings so lookup_precedent's exact matches can hit."""
    schema = p.obj({"vertical": {"type": S}, "product_family": {"type": S}, "sku": {"type": S}, "campaign": {"type": S},
                    "assets": {"type": A, "items": p.obj({"name": {"type": S}, "workbook_channel": {"type": S}})},
                    "assumptions": {"type": S}})
    system = ("Follow this step of the QA skill exactly.\n\n" + SK_STEP1 +
              "\n\nThe Audit Log uses these exact spellings. Pick from them when one fits; otherwise answer in your own words.\n"
              + json.dumps(vocab, ensure_ascii=False) +
              "\n\nsku = the specific model number if the draft states one, else empty. campaign = campaign/source name if stated, else empty.")
    return p.call(model, system, [{"text": p.render(st)}], schema, "identify")


# ---------------------------------------------------------------- Step 2A
def precedent(model, st, ident, wb_path, tag):
    out = []
    chan = {a["name"]: a["workbook_channel"] for a in ident["assets"]}
    seen = {}
    for a in st["assets"]:
        res = lookup_precedent(wb_path, sku=ident["sku"] or None, product_family=ident["product_family"] or None,
                               vertical=ident["vertical"] or None, channel=chan.get(a["name"]) or None,
                               campaign=ident["campaign"] or None)
        c = res.get("counts", {})
        bounds = [("same_campaign", c.get("same_campaign", 0)), ("same_sku", c.get("same_sku", 0)),
                  ("same_vertical_channel", c.get("same_vertical_channel", 0))]
        i = 0
        for tier, n in bounds:
            for row in res["candidates"][i:i + min(n, 25)]:
                seen.setdefault(int(row["row_id"]), (tier, row))
            i += min(n, 25)
    if not seen:
        return [], 0
    cand = "\n".join(f"row_id {rid} | tier {t} | {r['source']} | {r['channel']} | category {r['category']}\n"
                     f"   excerpt: {r['excerpt']}\n   flagged original: {r['original']}\n   suggested: {r['suggested']}"
                     for rid, (t, r) in seen.items())
    schema = p.obj({"matches": {"type": A, "items": p.obj({"row_id": {"type": I}, "block_id": {"type": S},
                                                             "quote": {"type": S}, "why_same_issue": {"type": S}})}})
    system = ("Follow this step of the QA skill exactly.\n\n" + SK_A +
              "\n\nYou return ONLY the row_id of each candidate that is genuinely about the same underlying issue as "
              "something in the draft, the block_id, and the exact quote from the draft that shows it. Do not restate the "
              "row: code copies the excerpt, the suggested fix and the reviewer from the workbook, so they cannot be misquoted. "
              "Return no match for a candidate that only superficially fits.")
    res = p.call(model, system, [{"text": f"DRAFT\n{p.render(st)}\n\nCANDIDATES FROM lookup_precedent.py\n{cand}"}], schema, "precedent-" + tag)
    for m in res["matches"]:
        if m["row_id"] not in seen:
            continue                                                    # model named a row the script did not return
        tier, r = seen[m["row_id"]]
        out.append({"source": "llm", "lens": "precedent", "category": "HISTORICAL", "block_id": m["block_id"], "quote": m["quote"],
                    "row_id": m["row_id"], "problem": str(r["excerpt"]), "original": str(r["original"]), "fix": str(r["suggested"]),
                    "why": m["why_same_issue"], "lookup_tier": tier,
                    "provenance": f"{r['stakeholder']} | {r['source']} | round {r['round']} | Audit Log row {m['row_id']}"})
    return out, len(seen)


# ---------------------------------------------------------------- Step 2B/2C judgment hits
def judge_hits(model, st, hits, tag):
    if not hits:
        return []
    schema = p.obj({"decisions": {"type": A, "items": p.obj({"n": {"type": I}, "reason": {"type": S}, "real_hit": {"type": B}})}})
    lst = "\n".join(f"{i}. [{h['category']}] matched \"{h.get('quote','')}\" | rule: {h['problem']} | context: {h.get('context','')}"
                    for i, h in enumerate(hits, 1))
    system = ("Follow these steps of the QA skill exactly. The scripts already ran; these are the hits they marked as needing "
              "your judgment. Decide each one from its context.\n\n" + SK_B + "\n\n" + SK_C + "\n\n" + p.rd("refs/terminology.md"))
    res = p.call(model, system, [{"text": f"DRAFT\n{p.render(st)}\n\nHITS NEEDING JUDGMENT\n{lst}"}], schema, "hits-" + tag)
    d = {x["n"]: x for x in res["decisions"]}
    return [dict(h, judge=d.get(i, {}).get("reason", "")) for i, h in enumerate(hits, 1) if d.get(i, {"real_hit": True})["real_hit"]]


# ---------------------------------------------------------------- Step 2D claim audit (ADDED: forces a verdict per claim)
AUDIT_SCHEMA = p.obj({"blocks": {"type": A, "items": p.obj({"block_id": {"type": S}, "claims": {"type": A, "items": p.obj({
    "quote": {"type": S},
    "kind": {"type": S, "enum": ["spec or number", "benefit or outcome", "absolute or superlative", "comparison", "security or safety", "descriptive word only"]},
    "proof_a_reviewer_would_ask_for": {"type": S}, "is_the_spec_strong_enough_for_the_claim": {"type": S},
    "clash_with_another_block_or_viewsonic_line": {"type": S}, "would_deleting_it_lose_information": {"type": S},
    "flag": {"type": B}, "category": {"type": S}, "problem": {"type": S}, "fix": {"type": S}})}})}})

AUDIT_SYS = ("You are running step D of the QA skill.\n\n" + SK_D + """

You do it block by block and audit EVERY claim. You do not skip a block and you do not skip a claim because it sounds
like normal marketing. For each body block list every claim: each number or spec, each promised benefit or outcome
(cost, time, tickets, ease, security), each absolute, each comparison, and each adjective that carries a promise.
For each claim answer the fixed questions, using what you know about the product category:
- proof_a_reviewer_would_ask_for: what test, source or spec-sheet line would back it? "none needed" only for plain facts.
- is_the_spec_strong_enough_for_the_claim: if a number supports a benefit, is it good enough by industry norms?
- clash_with_another_block_or_viewsonic_line: does it disagree with another block, or with how ViewSonic positions
  another of its products (see the references: OS-Free, slot-in PCs, video walls)?
- would_deleting_it_lose_information: if no, it is filler.
Set flag=true when any answer reveals a problem; category = a taxonomy ID; write problem and fix.
Do not flag anything listed under ALREADY CHECKED BY CODE (trademark symbols, character limits, glossary terms).
quote must be copied character-for-character from the block; verify_draft_claims.py deletes findings whose quote is not in the draft.

""" + p.COMPANY)


def claim_audit(model, st, code_f, facts, tag):
    out = p.call(model, AUDIT_SYS + p.full_refs(), [{"text": p.llm_block(st, code_f, facts)}], AUDIT_SCHEMA, "audit-" + tag)
    return [dict(c, block_id=b["block_id"], source="llm", lens="audit") for b in out["blocks"] for c in b["claims"] if c["flag"]]


# ---------------------------------------------------------------- Step 2E
def legal(model, st, ident, tag):
    ref = p.rd("refs/legal-disclaimers.md")
    heads = re.findall(r"^## (.+)$", ref, re.M)
    schema = p.obj({"assets": {"type": A, "items": p.obj({
        "name": {"type": S}, "makes_competitor_comparison": {"type": B},
        "third_party_marks_named": {"type": A, "items": {"type": S}},
        "variant": {"type": S, "enum": heads + ["no disclaimer needed for this channel"]}, "note": {"type": S}})}})
    present = {a["name"]: bool(re.search(r"subject to change|all rights reserved|©|\(c\)\s*\d{4}", p.asset_text(a), re.I)) for a in st["assets"]}
    system = ("Follow this step of the QA skill exactly.\n\n" + SK_E + "\n\n" + ref +
              "\n\nthird_party_marks_named = other companies' names or trademarks that appear in the draft, copied exactly.")
    facts = "\n".join(f"- {n}: disclaimer text {'FOUND' if v else 'NOT FOUND'} by code" for n, v in present.items())
    res = p.call(model, system, [{"text": f"{p.render(st)}\n\nCODE FACTS\n{facts}"}], schema, "legal-" + tag)
    out = []
    for a in res["assets"]:
        if a["name"] in present and not present[a["name"]] and a["variant"] in heads:
            marks = [m for m in a["third_party_marks_named"] if m.lower() in p.render(st).lower()]
            out.append({"source": "code+llm", "lens": "legal", "category": "LEGAL-DISCLAIMER", "asset": a["name"], "block_id": "", "quote": "",
                        "problem": f"No legal disclaimer in this asset. Applicable variant: \"{a['variant']}\"."
                                   + (f" Third-party marks in the copy: {', '.join(marks)}." if marks else "") + " " + a["note"],
                        "fix": f"Add the \"{a['variant']}\" disclaimer (not inserted automatically, per the skill).", "tier": "CONFIRMED"})
    return out


# ---------------------------------------------------------------- run
def run(docname, model, tag, wb_path="docs/QA_Feedback_Audit_FIXTURE.xlsx"):
    doc = p.load_doc(docname)
    st = p.structure(doc, model)                                           # ADDED: transcript, proven against the source
    wb = str(p.ROOT / wb_path) if wb_path else None
    rows, vocab = workbook_vocab(wb) if wb else ([], {})
    ident = identify(model, st, vocab)                                     # Step 1
    code_f, facts = p.code_checks(st)                                      # Steps 2B + 2C scripts (+ ADDED casing check, counts)
    sure = [f for f in code_f if f["tier"] == "CONFIRMED" and f["category"] != "LEGAL-DISCLAIMER"]
    unsure = [f for f in code_f if f["tier"] == "LIKELY"]
    names = list(p.LENSES) + (["visual"] if doc["kind"] == "pdf" else [])
    with cf.ThreadPoolExecutor(8) as ex:
        f_prec = ex.submit(precedent, model, st, ident, wb, tag) if wb else None      # Step 2A
        f_hits = ex.submit(judge_hits, model, st, unsure, tag)                         # 2B/2C judgment
        f_lens = [ex.submit(p.run_lens, model, n, st, code_f, facts, tag, doc, False, True) for n in names]   # 2D
        f_aud = ex.submit(claim_audit, model, st, code_f, facts, tag)                  # 2D (ADDED)
        f_leg = ex.submit(legal, model, st, ident, tag)                                # 2E
        prec, n_cand = f_prec.result() if f_prec else ([], 0)
        hits = f_hits.result(); pattern = [x for f in f_lens for x in f.result()] + f_aud.result(); leg = f_leg.result()
    pattern, bad_block = p.verify_quotes(pattern, st)                      # fixes block ids; real proof is 3b below
    pattern, cut = p.triage(model, st, pattern, tag + "-skill")            # ADDED: merge duplicates, sort major/minor
    prec, _ = p.verify_quotes(prec, st)

    # ---- Step 3a: verify_citations.py, unchanged
    cite = [{"type": "historical", "row_id": f["row_id"], "quoted_excerpt": f["problem"], "quoted_suggested": f["fix"]} for f in prec]
    term = [f for f in sure + hits if f["category"] == "TERMINOLOGY"]
    cite += [{"type": "terminology", "term": f["rule_term"], "quoted_rule": f["problem"]} for f in term]
    cite_res = verify_citations.verify_claims(wb, cite) if wb and cite else []
    for f, r in zip(prec + term, cite_res):
        f["citation_check"] = r["status"]
    # ---- Step 3b: verify_draft_claims.py, unchanged
    draft_text = "\n".join(b["text"] for a in st["assets"] for b in a["blocks"])
    every = prec + sure + hits + pattern
    claims, owner = [], []
    for f in every:
        if f.get("quote"):
            claims.append({"type": "quote_exists", "quoted_text": f["quote"]}); owner.append(f)
        if f.get("rule_name") == "Registered trademark symbol placement":
            claims.append({"type": "presence", "term": "®", "near_term": f["quote"], "window": 15, "claimed": "missing"}); owner.append(f)
    draft_res = verify_draft_claims.verify_claims(draft_text, claims)
    failed = []
    for f, r in zip(owner, draft_res):
        f["draft_check"] = "FAIL" if (r["status"] == "FAIL" or f.get("draft_check") == "FAIL") else "PASS"
    dropped = [f for f in every if f.get("draft_check") == "FAIL" or f.get("citation_check") == "FAIL"]
    ok = lambda f: f not in dropped

    # ---- Step 4: skill's order and tiers
    for f in prec:
        f["tier"] = "WEAK PRECEDENT" if f["lookup_tier"] == "same_vertical_channel" else "CONFIRMED"
    for f in hits:
        f["tier"] = "LIKELY"
    for f in pattern:
        f["tier"] = "LIKELY"
    report = ([dict(f, section="Historical precedent") for f in prec if ok(f)]
              + [dict(f, section="Terminology") for f in sure + hits if f["category"] == "TERMINOLOGY" and ok(f)]
              + [dict(f, section="Format") for f in sure + hits if f["category"] != "TERMINOLOGY" and ok(f)] + [dict(f, section="Format") for f in leg]
              + [dict(f, section="Pattern") for f in pattern if ok(f)])
    return {"doc": docname, "model": model, "run": tag, "identified": ident, "transcript_proof": st["proof"],
            "precedent_candidates": n_cand, "findings": report,
            "checks": {"verify_citations": [r["status"] for r in cite_res], "verify_draft_claims_run": len(draft_res),
                       "verify_draft_claims_fail": sum(r["status"] == "FAIL" for r in draft_res),
                       "dropped_after_verification": len(dropped), "merged_or_invalid_in_triage": len(cut)}}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    docs = sys.argv[1].split(","); runs = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    jobs = [(d, m, f"r{i}") for d in docs for m in ["gemini-3.1-pro-preview", "gemini-2.5-pro"] for i in range(1, runs + 1)]
    with cf.ThreadPoolExecutor(6) as ex:
        R = list(ex.map(lambda j: run(*j), jobs))
    Path("out/skill_pipeline.json").write_text(json.dumps(R, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    for r in R:
        print(f"\n===== {r['doc']} | {r['model']} | {r['run']} | identified: {r['identified']['vertical']} / {r['identified']['product_family']} / "
              f"{[a['workbook_channel'] for a in r['identified']['assets']]} | precedent candidates {r['precedent_candidates']} | {r['checks']}")
        for f in r["findings"]:
            print(f"  {f['section'][:10]:10s} [{f['tier']}] [{f['category']}] \"{f.get('quote','')[:34]}\" : {f['problem'][:120]}" + (f" || {f['provenance']}" if f.get("provenance") else ""))
