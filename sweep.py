"""Test: instead of 'find issues', force a verdict on every claim in every block (no block can be skipped)."""
import json, sys, concurrent.futures as cf
import pipeline as p
S, A, O = "STRING", "ARRAY", "OBJECT"
SCHEMA = p.obj({"blocks": {"type": A, "items": p.obj({
    "block_id": {"type": S},
    "claims": {"type": A, "items": p.obj({
        "quote": {"type": S},
        "kind": {"type": S, "enum": ["spec or number", "benefit or outcome", "absolute or superlative", "comparison", "security or safety", "descriptive word only"]},
        "proof_a_reviewer_would_ask_for": {"type": S},
        "is_the_spec_strong_enough_for_the_claim": {"type": S},
        "clash_with_another_block_or_viewsonic_line": {"type": S},
        "would_deleting_it_lose_information": {"type": S},
        "flag": {"type": "BOOLEAN"}, "category": {"type": S}, "problem": {"type": S}, "fix": {"type": S}})}})}})
SYS = ("You are a senior copy QA reviewer for ViewSonic marketing. You go through the draft block by block and audit "
       "EVERY claim in it. You do not skip a block and you do not skip a claim because it sounds like normal marketing.\n\n"
       + p.COMPANY + """

For each body block, list every claim: each number or spec, each promised benefit or outcome (cost, time, tickets,
ease, security), each absolute, each comparison, and each adjective that carries a promise ("secure", "effortless",
"seamless"). For each claim answer the fixed questions honestly, using what you know about the product category:
- proof_a_reviewer_would_ask_for: what test, source or spec sheet line would back it? "none needed" only for plain facts.
- is_the_spec_strong_enough_for_the_claim: if a number is used to support a benefit, is that number actually high or
  good enough, by industry norms, to support it?
- clash_with_another_block_or_viewsonic_line: does it disagree with another block, or with how ViewSonic positions
  another of its products (see the reference set: OS-Free, slot-in PCs, video walls)?
- would_deleting_it_lose_information: if no, it is filler.
Set flag=true when any answer reveals a problem, pick the category ID from the taxonomy, and write problem and fix.
quote must be copied character-for-character from the block; code deletes findings whose quote is not in the draft.
""" + p.full_refs())
def run(model, tag):
    st = p.structure(p.load_doc("sellsheet"), model)
    out = p.call(model, SYS, [{"text": "DRAFT\n" + p.render(st)}], SCHEMA, "sweep-" + tag)
    fs = [dict(c, block_id=b["block_id"], source="llm", lens="sweep") for b in out["blocks"] for c in b["claims"] if c["flag"]]
    n = sum(len(b["claims"]) for b in out["blocks"])
    kept, bad = p.verify_quotes(fs, st)
    return model, tag, n, kept, bad
if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    jobs = [(m, f"r{i}") for m in ["gemini-3.1-pro-preview", "gemini-2.5-pro"] for i in (1, 2, 3)]
    with cf.ThreadPoolExecutor(6) as ex:
        R = list(ex.map(lambda j: run(*j), jobs))
    json.dump([{"model": m, "run": t, "findings": k} for m, t, n, k, b in R], open("out/sweep_sellsheet.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for m, t, n, kept, bad in R:
        print("=====", m, t, "| claims audited", n, "| flagged", len(kept), "| bad quotes", len(bad))
        for f in kept:
            print(f"  [{f['category']}] \"{f['quote'][:40]}\" : {f['problem'][:165]}")
