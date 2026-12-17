"""Runs every variant and scores it against an answer key. Usage: python score.py [runs]"""
import concurrent.futures as cf, json, re, sys
from collections import defaultdict
from pathlib import Path
import pipeline as p

MODELS = ["gemini-2.5-pro", "gemini-3.1-pro-preview"]
RUNS = int(sys.argv[1]) if len(sys.argv) > 1 else 3

# Answer key. q = regex the finding's quote must match; t = regex its category/problem/fix must match.
# sellsheet: issues found by running the original skill by hand (judgment items, so "core" marks the solid ones).
# seeded:    errors planted on purpose, so this key is objective. kind S = a script can catch it, J = needs reading.
KEY = {
 # sellsheet: every distinct finding Claude Opus returned over 3 runs of the original skill (the base to reach).
 "sellsheet": [
  ("legal: no disclaimer (3/3)",              True, None, r"disclaimer"),
  ("self-deprecate: traditional video walls (3/3)", True, r"traditional video walls", r"SELFDEP|own |sells|other (viewsonic )?(product|line)|disparag|modular|runs? down"),
  ("self-deprecate: multi-cabinet / control boxes (3/3)", True, r"multi-cabinet|external control", r"SELFDEP|own |sells|other (viewsonic )?(product|line)|disparag|modular|runs? down"),
  ("specs: FHD and 2K, no SKUs (3/3)",        True, r"FHD|2K", None),
  ("overclaim: visible from anywhere (3/3)",  True, r"from anywhere", None),
  ("unproven: fewer IT tickets / TCO (3/3)",  True, r"IT tickets|TCO", r"unverif|proof|prove|source|claim|substantiat|evidence|quantif|data|test"),
  ("600 nits / brightly lit rooms claim (3/3)", True, r"600 nits|brightly lit", None),
  ("dangling 'also' (3/3)",                   True, r"\balso\b", None),
  ("product name styled inconsistently (3/3)", True, r"all-in-one|series", r"capitali|casing|inconsisten"),
  ("hero image shows students, copy says enterprise (3/3)", True, None, r"image|photo|hero|student|picture"),
  ("simplified OS 'secure' claim (2/3)",      True, r"simplified OS|secure", None),
  ("'effortless' maintenance filler (2/3)",   True, r"effortless", None),
  ("contradiction: bezel-free vs 99% (1/3)",  False, r"bezel-free|99%", r"contradict|bezel|99|inconsisten|CONTRA"),
  ("'once exclusive' dangling modifier (1/3)", False, r"flagship venues|now-accessible", None),
  ("bullet heading format: bold + colon (1/3)", False, None, r"colon|bold bullet|bullet"),
  ("repeated words: seamless/crisp/easy (1/3)", False, None, r"repeat|repetit|overus|x[2-9]|\d times|twice"),
  ("specs implied for whole lineup (1/3)",    False, None, r"ACC-LINEUP|whole (series|lineup|range)|every (model|size)|all (models|sizes)|lineup-wide"),
 ],
 "seeded": [
  ("S email preview line missing",  "S", None, r"preview|preheader"),
  ("S EdTech casing",               "S", r"EdTech", None),
  ("S emoji in email",              "S", None, r"emoji"),
  ("S ViewSonic missing (R)",       "S", r"ViewSonic", r"®|\(R\)|registered|trademark"),
  ("S 'smart displays'",            "S", r"smart displays", None),
  ("S named competitor Promethean", "S", r"Promethean", None),
  ("S 'wireless casting kit'",      "S", r"casting kit", r"Presentation System|product (category )?name|WPD"),
  ("S 'just by plugging'",          "S", r"just by", None),
  ("S 'Add a slot-in PC' -> swap",  "S", r"Add a slot-in|^add$", r"swap"),
  ("S 'internal computer'",         "S", r"internal computer", None),
  ("S '100% universal'",            "S", r"100% universal", None),
  ("S ad headline 32 > 30 chars",   "S", r"CDEG3 OS-Free Commercial Display", r"30|character|length|limit"),
  ("S ad description > 90 chars",   "S", r"built for schools", r"90|character|length|limit"),
  ("S 'Zero-OS'",                   "S", r"Zero-OS", None),
  ("S hard date March 14",          "S", None, r"hard date|March 14|TIME-STALE|stale"),
  ("S no legal disclaimer",         "S", None, r"disclaimer"),
  ("J self-deprecate older ViewBoard", "J", r"older ViewBoard|slow down", None),
  ("J 65-inch vs 75\" contradiction",  "J", r"65-inch|75\"", r"contradict|inconsisten|65|75|CONTRA|SPECS"),
  ("J lineup-wide casting claim",      "J", r"Every display in the lineup", None),
  ("J filler: 'always a priority'",    "J", r"always a priority", None),
  ("J negative frame: 'See 5 mistakes'", "J", r"5 mistakes", None),
  ("J undercuts panel sale (slot-in PC)", "J", r"Why buy a new panel|fraction of the cost", None),
  ("J unproven superlative: fastest boot", "J", r"fastest boot", None),
 ],
}


def match(f, q, t):
    text = " ".join(str(f.get(k, "")) for k in ("category", "problem", "fix", "why"))
    if q and not re.search(q, f.get("quote", ""), re.I):
        if not (t and not f.get("quote") and re.search(t, text, re.I)):
            return False
    if t and not re.search(t, text, re.I):
        return False
    return True


def score(res):
    key, fs = KEY[res["doc"]], res["findings"]
    hit, used = [], set()
    for name, kind, q, t in key:
        ms = [i for i, f in enumerate(fs) if match(f, q, t)]
        used.update(ms)
        hit.append(bool(ms))
    return hit, [f for i, f in enumerate(fs) if i not in used]


def vote(runs, need):
    """V4: a finding is kept if >= need runs found the same thing (same key item, or same block+category)."""
    doc = runs[0]["doc"]
    groups = defaultdict(dict)
    for ri, r in enumerate(runs):
        for f in r["findings"]:
            ks = [n for n, _, q, t in KEY[doc] if match(f, q, t)]
            gid = ks[0] if ks else (f.get("block_id", ""), f["category"])   # scoring-side grouping only
            groups[gid].setdefault(ri, f)
    out = dict(runs[0]); out["variant"] = "merged"
    out["findings"] = [next(iter(g.values())) for g in groups.values() if len(g) >= need]
    out["dropped_quote"] = []
    return out


def main():
    jobs = [(v, m, d, f"r{i}") for d in KEY for m in MODELS for v in ("V1", "V5", "V7") for i in range(1, RUNS + 1)]
    with cf.ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda j: p.run(*j), jobs))
    by = defaultdict(list)
    for r in results:
        by[(r["doc"], r["model"], r["variant"])].append(r)
    for (d, m, v), rs in list(by.items()):
        if v == "V7":
            by[(d, m, "V8 merged")] = [vote(rs, 1)]
    for d in KEY:                                         # Claude Opus running the original skill = the base
        st = p.structure(p.load_doc(d), MODELS[0])
        for i in range(1, 4):
            fs = json.loads(Path(f"out/opus_{d}_r{i}.json").read_text(encoding="utf-8"))["findings"]
            for f in fs:
                f["source"], f["block_id"] = "llm", ""
            ok, bad = p.verify_quotes([f for f in fs if f["quote"]], st)
            r = {"doc": d, "model": "claude-opus", "variant": "OPUS skill", "run": f"r{i}", "findings": fs, "dropped_quote": bad}
            for m in MODELS:
                by[(d, m, "OPUS skill")].append(r)
        for m in MODELS:
            by[(d, m, "OPUS merged")] = [vote(by[(d, m, "OPUS skill")], 1)]
    Path("out/results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    rep = []
    for d in KEY:
        key = KEY[d]
        for m in MODELS:
            rep.append(f"\n================ {d} | {m} ================")
            for v in ("OPUS skill", "OPUS merged", "V1", "V5", "V7", "V8 merged"):
                rs = by[(d, m, v)]
                hits = [score(r) for r in rs]
                n = len(rs)
                def rec(sel):
                    idx = [i for i, k in enumerate(key) if sel(k)]
                    return sum(sum(h[0][i] for i in idx) for h in hits) / (n * len(idx)), len(idx)
                if d == "seeded":
                    a, na = rec(lambda k: k[1] == "S"); b, nb = rec(lambda k: k[1] == "J")
                    r1 = f"script-type {a*na:4.1f}/{na}  judgment {b*nb:3.1f}/{nb}"
                else:
                    a, na = rec(lambda k: k[1] is True); b, nb = rec(lambda k: True)
                    r1 = f"core {a*na:3.1f}/{na}  all {b*nb:4.1f}/{nb}"
                stable = sum(1 for i in range(len(key)) if len({h[0][i] for h in hits}) == 1)
                rep.append(f"{v:11s} {r1} | findings {sum(len(r['findings']) for r in rs)/n:4.1f} "
                           f"| off-key {sum(len(h[1]) for h in hits)/n:4.1f} "
                           f"| quotes not in draft {sum(len(r['dropped_quote']) for r in rs)/n:3.1f} "
                           f"| judge cut {sum(len(r.get('dropped_judge', [])) for r in rs)/n:3.1f} "
                           f"| major/minor {sum(sum(1 for f in r['findings'] if f.get('weight')=='MAJOR') for r in rs)/n:3.1f}/{sum(sum(1 for f in r['findings'] if f.get('weight')=='MINOR') for r in rs)/n:3.1f} "
                           f"| key items same in all runs {stable}/{len(key)}")
                rep.append("            per item: " + " ".join(
                    f"{sum(h[0][i] for h in hits)}" for i in range(len(key))))
            rep.append("  items: " + " | ".join(f"{i+1}.{k[0]}" for i, k in enumerate(key)))
    Path("out/report.txt").write_text("\n".join(rep), encoding="utf-8")
    print("\n".join(rep))
    # detail dump for hand-grading the off-key findings
    det = []
    for (d, m, v), rs in by.items():
        for r in rs:
            _, extra = score(r)
            det.append(f"\n##### {d} | {m} | {v} | {r['run']}")
            det += [f"  OFFKEY [{f['category']}] \"{f.get('quote','')[:90]}\" -> {f['problem'][:200]}" for f in extra]
            det += [f"  BADQUOTE [{f['category']}] \"{f.get('quote','')[:120]}\"" for f in r["dropped_quote"]]
            det += [f"  JUDGECUT [{f['category']}] \"{f.get('quote','')[:70]}\" -> {f['problem'][:110]} || {f['judge'][:150]}" for f in r.get("dropped_judge", [])]
    Path("out/detail.txt").write_text("\n".join(det), encoding="utf-8")


if __name__ == "__main__":
    main()
