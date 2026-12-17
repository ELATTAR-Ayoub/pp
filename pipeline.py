"""
Gemini QA pipeline lab. Four variants of the qa-draft-check skill, same output shape,
so they can be scored against each other.

  V1 naive      one call, whole SKILL.md + references pasted in, model does everything
  V2 scripted   code does the mechanical rules, one LLM call does the taxonomy, code verifies quotes
  V3 lenses     code rules + 4 narrow LLM calls (one lens each, with a procedure) + quote check + judge call
  V4 vote       V3 run N times, a finding is kept by how many runs found it

Key from env GEMINI_API_KEY. Responses are cached in cache/ so re-scoring costs nothing.
"""
import base64, concurrent.futures as cf, hashlib, json, os, re, sys, time
from pathlib import Path
import requests

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "skill_scripts"))
from terminology_scan import scan_terminology      # the skill's own scripts, unchanged
from format_check import run_format_checks

KEY = os.environ.get("GEMINI_API_KEY", "")
API = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
CACHE = ROOT / "cache"


def rd(p):
    return (ROOT / p).read_text(encoding="utf-8")


# ----------------------------------------------------------------------------- LLM call
def call(model, system, parts, schema, tag=""):
    body = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema},
    }
    h = hashlib.sha256((model + tag + json.dumps(body, sort_keys=True)).encode()).hexdigest()[:20]
    cp = CACHE / f"{h}.json"
    if cp.exists():
        return json.loads(cp.read_text(encoding="utf-8"))
    err = None
    for attempt in range(6):
        try:
            r = requests.post(API.format(model), headers={"x-goog-api-key": KEY}, json=body, timeout=600)
            if r.status_code in (429, 500, 503):
                err = f"{r.status_code} {r.text[:200]}"
                time.sleep(8 * (attempt + 1))
                continue
            r.raise_for_status()
            d = r.json()
            text = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"] if not p.get("thought"))
            out = json.loads(text)
            out["_usage"] = d.get("usageMetadata", {})
            cp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
            return out
        except Exception as e:  # malformed JSON, network: retry
            err = repr(e)[:300]
            time.sleep(5)
    raise RuntimeError(f"{model} failed: {err}")


S, A, O = "STRING", "ARRAY", "OBJECT"


def obj(props, req=None):
    return {"type": O, "properties": props, "required": req or list(props)}


# ----------------------------------------------------------------------------- stage 0: structure
STRUCT_SCHEMA = obj({
    "vertical": {"type": S}, "product": {"type": S},
    "assets": {"type": A, "items": obj({
        "name": {"type": S},
        "channel": {"type": S, "enum": ["email", "blog", "ad", "social", "landing page", "sell sheet", "banner"]},
        "blocks": {"type": A, "items": obj({
            "role": {"type": S, "enum": ["title", "heading", "body", "label", "cta", "footer"]},
            "label": {"type": S},
            "text": {"type": S}})}})}})

STRUCT_SYS = """You transcribe a marketing draft into blocks. You do not edit, fix, summarise or reorder words.
- Copy every character exactly as it appears, including symbols such as (R), degrees, inch marks and emoji.
- Join a line that was only wrapped for layout into one block; re-join a word hyphenated across a line break.
- One block = one heading, one paragraph, one labelled field, or one CTA line.
- A labelled field ("Subject line", "Preheader", "Headline 1", "Description", "Post copy", "CTA", "Hashtags" ...): put the label
  exactly as written in `label` and ONLY the field's value in `text`. `label` is "" when the block has no field label.
- A document title or campaign name above the assets is its own asset named "Document title" with one title block.
- If the file holds several separate assets (an email plus an ad, etc.), return each as its own asset with its channel.
- vertical is one of Education / Higher Ed / Enterprise / B2C. product is the model family or SKU named."""


def squash(s):
    return re.sub(r"\s+", "", s).lower()


def structure(doc, model):
    """LLM splits the draft into assets and blocks; code proves the transcript against the source."""
    if doc["kind"] == "pdf":
        parts = [{"inline_data": {"mime_type": "application/pdf", "data": base64.b64encode(doc["bytes"]).decode()}},
                 {"text": "Transcribe this draft."}]
    else:
        parts = [{"text": "Transcribe this draft:\n\n" + doc["text"]}]
    st = call(model, STRUCT_SYS, parts, STRUCT_SCHEMA, "struct")
    src = squash(doc["source_text"])
    n, bad, covered = 0, [], 0
    for a in st["assets"]:
        for b in a["blocks"]:
            n += 1
            b["id"] = f"B{n:02d}"
            sq = squash(b["text"])
            if sq in src:
                covered += len(sq)
            else:
                bad.append(b["id"])
    st["proof"] = {"blocks": n, "blocks_not_in_source": bad, "source_coverage": round(covered / max(1, len(src)), 3)}
    return st


def render(st):
    out = []
    for a in st["assets"]:
        out.append(f"=== ASSET: {a['name']} | channel: {a['channel']} ===")
        out += [f"[{b['id']}|{b['role']}{'|' + b['label'] if b.get('label') else ''}] {b['text']}" for b in a["blocks"]]
    return "\n".join(out)


def asset_text(a):
    return "\n".join((b["label"] + ": " if b.get("label") else "") + b["text"] for b in a["blocks"])


FIELD_KEYS = (("headline", "headline"), ("description", "description"), ("subject", "subject"), ("preview", "preview"), ("preheader", "preview"))


def asset_fields(a):
    """Labelled fields for the skill's format_check (its own optional `fields` argument), so 'Headline 1' is still a headline."""
    f = {}
    for b in a["blocks"]:
        lab = (b.get("label") or "").lower()
        for k, key in FIELD_KEYS:
            if k in lab:
                f.setdefault(key, []).append(b["text"].strip())
                break
    return f or None


# ----------------------------------------------------------------------------- stage 1: code rules
HYPE = ["easy", "easier", "seamless", "seamlessly", "effortless", "crisp", "streamlined", "simple", "powerful",
        "stunning", "robust", "cutting-edge", "elevate", "unlock", "transform", "revolutionary", "ultimate"]


def find_block(a, needle):
    for b in a["blocks"]:
        if needle.lower() in b["text"].lower():
            return b["id"]
    return a["blocks"][0]["id"] if a["blocks"] else ""


def code_checks(st):
    """Everything that does not need reading comprehension. Returns (findings, facts for the LLM)."""
    F, facts = [], []
    for a in st["assets"]:
        text, ch = asset_text(a), a["channel"]
        for h in scan_terminology(text):
            F.append({"source": "code", "category": "TERMINOLOGY", "asset": a["name"],
                      "block_id": find_block(a, h["matched_text"]), "quote": h["matched_text"],
                      "problem": h["rule"], "fix": h["correct_form"], "rule_term": h["rule_term"], "context": h["context"],
                      "tier": "LIKELY" if h["needs_judgment"] else "CONFIRMED"})
        for r in run_format_checks(text, ch, asset_fields(a)):
            if r["status"] == "OK":
                continue
            m = re.search(r'"(.+?)" is \d+', r["detail"]) or re.search(r"'(.+?)' at position", r["detail"])
            q = m.group(1) if m else ""
            F.append({"source": "code", "category": "FORMAT", "asset": a["name"],
                      "block_id": find_block(a, q) if q else "", "quote": q,
                      "problem": f"{r['rule']}: {r['detail']}", "fix": "", "rule_name": r["rule"],
                      "tier": "LIKELY" if r["status"] == "NEEDS_JUDGMENT" else "CONFIRMED"})
        # --- added checks (not in the skill; same spirit) ---
        if ch in ("email", "sell sheet", "landing page", "blog") and not re.search(
                r"subject to change|all rights reserved|©|\(c\)\s*\d{4}", text, re.I):
            variant = {"email": "Email - standard", "sell sheet": "Sell Sheet", "landing page": "Web / Landing Page",
                       "blog": "Blog"}[ch]
            F.append({"source": "code", "category": "LEGAL-DISCLAIMER", "asset": a["name"], "block_id": "", "quote": "",
                      "problem": f"No legal disclaimer found in this {ch}.", "fix": f"Add the '{variant}' disclaimer variant.",
                      "tier": "CONFIRMED"})
        forms = {}
        for b in a["blocks"]:
            for m in re.finditer(r"[A-Za-z][A-Za-z]*(?:-[A-Za-z]+)+|[A-Za-z]{3,}", b["text"]):
                w = m.group()
                if w.isupper():
                    continue                                    # caps headings and acronyms
                if "-" not in w and b["role"] in ("title", "heading", "label"):
                    continue                                    # title-case headings are not an inconsistency
                start = m.start() == 0 or b["text"][:m.start()].rstrip()[-1:] in ".!?:"
                if start and "-" not in w:
                    continue                                    # sentence-initial capital
                forms.setdefault(w.lower(), {}).setdefault(w, b["id"])
        for low, fs in forms.items():
            if len(fs) > 1:
                names = sorted(fs)
                F.append({"source": "code", "category": "CONSISTENCY-CASING", "asset": a["name"],
                          "block_id": fs[names[-1]], "quote": names[-1],
                          "problem": "Same term written with different capitalisation: " + " / ".join(names),
                          "fix": "Pick one form and use it throughout.", "tier": "CONFIRMED"})
        body = " ".join(b["text"] for b in a["blocks"])
        rep = {w: len(re.findall(r"\b" + re.escape(w) + r"\b", body, re.I)) for w in HYPE}
        rep = {w: c for w, c in rep.items() if c >= 2}
        if rep:
            facts.append(f"[{a['name']}] marketing-adjective counts (exact, counted by code): "
                         + ", ".join(f"'{w}' x{c}" for w, c in rep.items()))
        nums = re.findall(r"[^.\n]{0,40}\d[\d.,]*\s?(?:%|\"|°|-inch|inch|nits|K\b|Hz|ms)[^.\n]{0,25}", body)
        if nums:
            facts.append(f"[{a['name']}] every numeric/spec mention (extracted by code): " + " | ".join(s.strip() for s in nums))
        acr = sorted({m for b in a["blocks"] if b["role"] == "body" for m in re.findall(r"\b[A-Z]{2,5}\b", b["text"])})
        if acr:
            facts.append(f"[{a['name']}] acronyms used in body copy: " + ", ".join(acr))
    return F, facts


# ----------------------------------------------------------------------------- stage 2: LLM
def taxonomy():
    cats = {}
    for sec in re.split(r"\n## ", rd("refs/taxonomy.md"))[1:]:
        cid = sec.split(" ")[0]
        cats[cid] = "## " + sec.strip()
    return cats


FIND_SCHEMA = obj({
    "worksheet": {"type": A, "items": {"type": S}},
    "findings": {"type": A, "items": obj({
        "category": {"type": S}, "block_id": {"type": S}, "quote": {"type": S},
        "why": {"type": S}, "problem": {"type": S}, "fix": {"type": S},
        "needs_fact_check": {"type": "BOOLEAN"}})}})

EVIDENCE = """RULES OF EVIDENCE (code enforces these after you answer):
1. Every finding names one block_id and a quote copied character-for-character from that block (4 to 25 words is ideal).
   Code searches for your quote in that block. If it is not there, the finding is deleted. Never paraphrase inside quote.
2. Use only the category IDs given to you. If a concern fits none of them, leave it out.
3. Do not report anything in ALREADY CHECKED BY CODE. Those are settled; repeating them is noise.
4. You cannot see ViewSonic's spec sheets. When a finding depends on a product fact you cannot confirm from the draft
   itself, set needs_fact_check=true and phrase the problem as what must be verified, not as an error.
5. Counts and numbers: use the CODE FACTS given to you. Do not count anything yourself.
6. Fill "worksheet" first by doing the PROCEDURE, one line per step result. Then write findings. An empty findings
   list is a correct answer when the procedure turns up nothing."""

COMPANY = """COMPANY CONTEXT (ViewSonic sells all of these, today, side by side):
interactive flat panels (ViewBoard, IFP series), commercial displays (CDE series, incl. OS-Free CDE G3),
direct-view LED in both all-in-one kits and modular multi-cabinet walls, LCD video walls, projectors,
monitors (gaming, ColorPro, business; single- and dual-monitor setups), slot-in PCs (OPS), wireless presentation
systems (WPD-900), and software (myViewBoard, Manager). Copy for one line must not run down another."""

LENSES = {
    "accuracy": (["ACC-CLAIMS", "ACC-SPECS", "ACC-MECH", "ACC-CONTRA", "ACC-SCOPE", "ACC-LINEUP"], """PROCEDURE
1. List every factual claim: numbers, specs, sizes, ratings, superlatives ("fastest", "any", "every", "from anywhere",
   "100%"), and every stated benefit that implies a measurable result (cost, time, tickets, security).
2. Compare the claims with each other, pair by pair. Does one number, size, resolution or statement disagree with or
   undercut another anywhere in the same asset? (ACC-CONTRA / ACC-SPECS)
3. For each absolute or superlative: is it literally true as written? What would a reviewer ask to see proof of? (ACC-CLAIMS)
4. For each spec: is it precise enough to be checked (which models, which sizes, which unit, full SKU)? Is a spec a buyer
   needs missing or ambiguous? (ACC-SPECS)
5. For each verb describing what the product does or how a benefit arises: does the cause really produce the effect
   as stated? (ACC-MECH)
6. For each "the series / the lineup / every": could it be true of only some models? (ACC-LINEUP)
7. For each named device, platform or use case: does naming it make the product look narrower than it is? (ACC-SCOPE)"""),
    "brand": (["BRAND-SELFDEPRECATE", "BRAND-CONFUSE", "STRAT-PRIORITY", "LEGAL-IPCHECK"], """PROCEDURE
1. List every phrase that sets this product against an alternative or a "before": "unlike", "without the", "no more",
   "eliminating", "traditional", "older", "once exclusive", "instead of", "why buy", "shouldn't", "aren't just".
2. For each one, name the alternative being put down. Then check COMPANY CONTEXT: does ViewSonic itself sell that
   alternative, or an older generation of it? If yes it is BRAND-SELFDEPRECATE - the most common finding in ViewSonic's
   review history, so do this step for every phrase, including mild ones.
3. Does any sentence steer the buyer to a cheaper option than the product this asset exists to sell? (STRAT-PRIORITY)
4. Does any ordinary word double as a competitor's brand name? Is any slogan or pop-culture phrase borrowed?"""),
    "style": (["STYLE-AI", "STYLE-FILLER", "TONE-FORMALITY", "TONE-NEGFRAME", "TONE-VERTICAL"], """PROCEDURE
1. Read CODE FACTS for repeated adjectives. A word used several times, or used in two different senses, is a finding;
   quote one occurrence and name the count code gave you.
2. For each sentence ask: if I delete it, is any concrete information lost? If not it is STYLE-FILLER.
3. Mark sentences with machine-written habits: stacked triplets, "X, while Y" on repeat, empty openers, vague
   intensifiers, modifiers attached to the wrong noun. (STYLE-AI)
4. Does any headline or line lead with a problem, mistake or fear rather than the benefit? (TONE-NEGFRAME)
5. Is the register right for this channel and this audience? (TONE-FORMALITY / TONE-VERTICAL)
Limit: report at most the 6 strongest style findings. A reviewer ignores a wall of nitpicks."""),
    "fit": (["AUD-SCOPE", "PROC-CONSIST", "FMT-MISSING", "TIME-STALE", "OTHER"], """PROCEDURE
1. State who this asset is for (from its title, labels and copy). Then list every room, role, use case and region named.
   Does each belong to that audience? Does a URL, region code or example point at a different market? (AUD-SCOPE)
2. Compare the assets and sections with each other: is the product named the same way everywhere, are the same claims
   worded consistently, is every term introduced before it is abbreviated? (PROC-CONSIST)
3. For this channel, which structural elements does a finished asset need (subject, preview line, CTA, model list,
   contact line)? Which are absent? (FMT-MISSING)
4. Any date, deadline or event that will be stale when this runs? (TIME-STALE)
5. Plain copy-editing errors a proofreader would mark: grammar, missing punctuation, a connective with nothing to
   connect to. Use category OTHER for these."""),
}


VISUAL = (["AUD-SCOPE", "TONE-NEGFRAME", "TONE-VERTICAL", "PROC-CONSIST", "ACC-CONTRA"], """PROCEDURE
You are given the original file as well as its transcript. Look at the pictures and layout, not the wording.
1. Describe each image in one line: who is in it, what setting, what the product is shown doing.
2. State the audience and settings the copy names. Does each image show that audience and one of those settings?
   An image from another vertical (students in enterprise copy, an office in classroom copy) is AUD-SCOPE.
3. Does any image contradict a claim in the copy (a visible bezel beside "bezel-free", a dim room beside "bright rooms")?
4. Does any image show stress, failure or a problem rather than the benefit? (TONE-NEGFRAME)
For quote, copy the line of draft text that the image conflicts with (for an audience mismatch, the line that names
the audience), and describe the image in problem.""")


def llm_block(st, code_f, facts):
    done = "\n".join(f"- [{f['category']}] {f['problem']}" for f in code_f) or "- (nothing)"
    return (f"DRAFT (vertical: {st['vertical']}; product: {st['product']})\n{render(st)}\n\n"
            f"CODE FACTS\n" + ("\n".join(facts) or "(none)") + f"\n\nALREADY CHECKED BY CODE\n{done}")


FULL_REFS = None


def full_refs():
    """Everything the original skill puts in front of Claude, so no lens works from a slice."""
    global FULL_REFS
    if FULL_REFS is None:
        skill = rd("refs/SKILL.md")
        honesty = skill[skill.index("## Honesty and scope"):]
        FULL_REFS = ("\n\nFULL REFERENCE SET (the same material the original skill reads; use all of it, the examples and "
                     "reviewer notes are real ViewSonic review history)\n\n" + rd("refs/taxonomy.md") + "\n\n" + rd("refs/terminology.md")
                     + "\n\n" + rd("refs/format-checklist.md") + "\n\n" + rd("refs/legal-disclaimers.md") + "\n\n" + honesty)
    return FULL_REFS


def run_lens(model, name, st, code_f, facts, tag, doc=None, house=False, full=False):
    ids, proc = VISUAL if name == "visual" else LENSES[name]
    if full:
        proc = proc.replace("Limit: report at most the 6 strongest style findings. A reviewer ignores a wall of nitpicks.", "") + full_refs()
        tag += "-full"
    if house:
        proc += "\n\nHOUSE FORMAT RULES (apply the ones for this channel; report a breach as FMT-MISSING or PROC-CONSIST)\n" + rd("refs/format-checklist.md")
    cats = taxonomy()
    system = ("You are a senior copy QA reviewer for ViewSonic marketing. You apply ONE lens and nothing else.\n\n"
              + COMPANY + "\n\nCATEGORIES FOR THIS LENS\n" + "\n\n".join(cats[i] for i in ids)
              + "\n\n" + proc + "\n\n" + EVIDENCE)
    parts = [{"text": llm_block(st, code_f, facts)}]
    if name == "visual":
        parts.insert(0, {"inline_data": {"mime_type": "application/pdf", "data": base64.b64encode(doc["bytes"]).decode()}})
    out = call(model, system, parts, FIND_SCHEMA, f"lens-{name}-{tag}" + ("-house" if house else ""))
    for f in out["findings"]:
        f["source"], f["lens"] = "llm", name
    return out["findings"]


def run_single(model, st, code_f, facts, tag):
    """V2: one engineered call covering the whole taxonomy."""
    system = ("You are a senior copy QA reviewer for ViewSonic marketing.\n\n" + COMPANY + "\n\nCATEGORIES\n"
              + rd("refs/taxonomy.md") + "\n\nPROCEDURE\nRead the draft against every category above, one at a time.\n\n"
              + EVIDENCE)
    out = call(model, system, [{"text": llm_block(st, code_f, facts)}], FIND_SCHEMA, f"single-{tag}")
    for f in out["findings"]:
        f["source"], f["lens"] = "llm", "single"
    return out["findings"]


def run_naive(model, doc, tag):
    """V1: what you get by pasting the skill into Gemini. No code, no procedure, no proof."""
    system = "\n\n".join(rd(p) for p in ["refs/SKILL.md", "refs/taxonomy.md", "refs/terminology.md",
                                          "refs/format-checklist.md", "refs/legal-disclaimers.md"])
    system += ("\n\nYou cannot run the scripts; do those checks yourself. The audit workbook is unavailable; skip step A. "
               "Return every finding as JSON. quote = the flagged text copied from the draft.")
    if doc["kind"] == "pdf":
        parts = [{"inline_data": {"mime_type": "application/pdf", "data": base64.b64encode(doc["bytes"]).decode()}},
                 {"text": "QA this draft."}]
    else:
        parts = [{"text": "QA this draft:\n\n" + doc["text"]}]
    schema = obj({"findings": {"type": A, "items": obj({"category": {"type": S}, "quote": {"type": S},
                                                         "problem": {"type": S}, "fix": {"type": S}})}})
    out = call(model, system, parts, schema, f"naive-{tag}")
    for f in out["findings"]:
        f["source"], f["lens"], f["block_id"] = "llm", "naive", ""
    return out["findings"]


# ----------------------------------------------------------------------------- stage 3: proof
def norm(s):
    s = s.replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip().strip('."\'').lower()


def verify_quotes(findings, st):
    """A finding survives only if its quote is literally in the draft. Returns (kept, dropped)."""
    blocks = {b["id"]: b["text"] for a in st["assets"] for b in a["blocks"]}
    whole = norm(" ".join(blocks.values()))
    kept, dropped = [], []
    for f in findings:
        q = norm(f.get("quote", ""))
        if f["source"] == "code" and not q:
            kept.append(f); continue
        if q and q in norm(blocks.get(f.get("block_id", ""), "")):
            f["quote_check"] = "exact, in cited block"; kept.append(f)
        elif q and q in whole:
            f["block_id"] = next(i for i, t in blocks.items() if q in norm(t)) if any(q in norm(t) for t in blocks.values()) else ""
            f["quote_check"] = "exact, block corrected by code"; kept.append(f)
        else:
            f["quote_check"] = "NOT FOUND IN DRAFT"; dropped.append(f)
    return kept, dropped


JUDGE_SCHEMA = obj({"verdicts": {"type": A, "items": obj({
    "n": {"type": "INTEGER"}, "reason": {"type": S},
    "verdict": {"type": S, "enum": ["KEEP", "DROP", "MERGE"]}, "merge_into": {"type": "INTEGER"}},
    ["n", "reason", "verdict"])}})

TRIAGE_SCHEMA = obj({"verdicts": {"type": A, "items": obj({
    "n": {"type": "INTEGER"}, "reason": {"type": S},
    "verdict": {"type": S, "enum": ["MAJOR", "MINOR", "MERGE", "INVALID"]}, "merge_into": {"type": "INTEGER"}},
    ["n", "reason", "verdict"])}})

TRIAGE_SYS = """You are the second reviewer. A first pass produced candidate findings on a ViewSonic marketing draft.
You do NOT decide what the writer gets to see. You sort. Deleting a real issue costs a whole review round;
showing a small one costs ten seconds, so nothing is removed for being small or for being "normal marketing".

For each candidate give exactly one verdict:
INVALID - only when the finding is factually wrong about the draft: the quoted text does not say what the finding
          claims, or the draft itself already contains the thing said to be missing. Never use INVALID for taste.
MERGE   - same point about the same text as another candidate; merge_into = the number of the better-worded one.
MAJOR   - accuracy, contradiction, unproven or absolute claims, specs, brand self-deprecation, competitor, legal,
          audience or region mismatch, missing required element. Anything a product manager or legal would want to see.
MINOR   - style, repetition, rhythm, tone, punctuation, undefined acronyms, phrasing preferences.
Give the reason first (one sentence), then the verdict. Judge every candidate; do not add new ones.

""" + COMPANY

JUDGE_SYS = """You are the second reviewer. A first pass produced candidate findings on a ViewSonic marketing draft.
Your job is to throw out the weak ones so the writer only sees what a real ViewSonic reviewer would mark.

For each candidate, decide:
DROP  - the quoted text does not actually show the stated problem; or it is generic writing advice with no tie to the
        category definition; or it asserts a product fact as wrong without evidence in the draft (and is not phrased
        as "verify"); or it is a matter of taste a reviewer would not bother to write down.
MERGE - it says the same thing about the same text as another candidate; give merge_into = the number of the better one.
KEEP  - everything else. When unsure between KEEP and DROP for an accuracy, brand or legal point, KEEP:
        a missed real issue costs a review round, a spare flag costs ten seconds.
Give the reason first (one sentence), then the verdict. Judge every candidate; do not add new ones.

""" + COMPANY


def triage(model, st, findings, tag):
    """Sort, don't delete: only duplicates and factually wrong findings are removed."""
    llm = [f for f in findings if f["source"] == "llm" and f.get("lens") != "visual"]   # triage reads text only; it cannot judge an image finding
    if not llm:
        return findings, []
    lst = "\n".join(f"{i}. [{f['category']}] block {f['block_id']} quote: \"{f['quote']}\"\n   problem: {f['problem']}"
                    for i, f in enumerate(llm, 1))
    out = call(model, TRIAGE_SYS, [{"text": f"DRAFT\n{render(st)}\n\nCANDIDATES\n{lst}"}], TRIAGE_SCHEMA, f"triage-{tag}")
    v = {x["n"]: x for x in out["verdicts"]}
    kept, cut = [f for f in findings if f["source"] == "code"] + [dict(f, weight="MAJOR", judge="image finding: not checkable by text triage") for f in findings if f.get("lens") == "visual"], []
    for i, f in enumerate(llm, 1):
        x = v.get(i, {"verdict": "MAJOR", "reason": "not judged"})
        v_ = x["verdict"]
        if v_ == "MERGE":                     # a merge may only fold a finding into one of the SAME category;
            t = x.get("merge_into")            # otherwise two different points about one sentence collapse into one
            if not t or not (1 <= t <= len(llm)) or llm[t - 1]["category"] != f["category"]:
                v_ = "MINOR" if f["category"].startswith(("STYLE", "TONE", "OTHER")) else "MAJOR"
        f = dict(f, judge=f"{x['verdict']}: {x['reason']}", weight=v_)
        (kept if v_ in ("MAJOR", "MINOR") else cut).append(f)
    return kept, cut


def judge(model, st, findings, tag):
    llm = [f for f in findings if f["source"] == "llm"]
    if not llm:
        return findings, []
    cats = rd("refs/taxonomy.md")
    lst = "\n".join(f"{i}. [{f['category']}] block {f['block_id']} quote: \"{f['quote']}\"\n   problem: {f['problem']}\n   fix: {f['fix']}"
                    for i, f in enumerate(llm, 1))
    out = call(model, JUDGE_SYS + "\n\nCATEGORY DEFINITIONS\n" + cats,
               [{"text": f"DRAFT\n{render(st)}\n\nCANDIDATES\n{lst}"}], JUDGE_SCHEMA, f"judge-{tag}")
    v = {x["n"]: x for x in out["verdicts"]}
    kept, cut = [f for f in findings if f["source"] == "code"], []
    for i, f in enumerate(llm, 1):
        x = v.get(i, {"verdict": "KEEP", "reason": "not judged"})
        f["judge"] = f"{x['verdict']}: {x['reason']}"
        (kept if x["verdict"] == "KEEP" else cut).append(f)
    return kept, cut


# ----------------------------------------------------------------------------- variants
def load_doc(name):
    if name != "sellsheet" and (ROOT / f"docs/{name}.pdf").exists():
        import io, pypdf
        raw = (ROOT / f"docs/{name}.pdf").read_bytes()
        return {"kind": "pdf", "bytes": raw, "source_text": "\n".join((pg.extract_text() or "") for pg in pypdf.PdfReader(io.BytesIO(raw)).pages)}
    if name == "sellsheet":
        return {"kind": "pdf", "bytes": (ROOT / "docs/sellsheet.pdf").read_bytes(),
                "source_text": rd("docs/sellsheet.textlayer.txt")}
    t = rd(f"docs/{name}.txt")
    return {"kind": "text", "text": t, "source_text": t}


def tier(f):
    if f["source"] == "code":
        return f["tier"]
    return "VERIFY" if f.get("needs_fact_check") else "LIKELY"


def run(variant, model, docname, runtag, judge_model=None):
    doc = load_doc(docname)
    st = structure(doc, model)
    res = {"variant": variant, "model": model, "doc": docname, "run": runtag, "structure_proof": st["proof"],
           "dropped_quote": [], "dropped_judge": []}
    if variant == "V1":
        f = run_naive(model, doc, runtag)
        res["findings"], res["dropped_quote"] = verify_quotes(f, st)
        res["findings"] = res["findings"] + res["dropped_quote"]   # V1 has no proof step: bad quotes ship
        return res
    code_f, facts = code_checks(st)
    if variant == "V2":
        f = run_single(model, st, code_f, facts, runtag)
        res["findings"], res["dropped_quote"] = verify_quotes(code_f + f, st)
        return res
    v9 = variant == "V9"                      # V7 + every lens gets the full reference set, no cap on style findings
    v7 = variant in ("V7", "V9")              # V5 + house format rules in the fit lens + a lens that looks at the images
    names = list(LENSES) + (["visual"] if v7 and doc["kind"] == "pdf" else [])
    with cf.ThreadPoolExecutor(5) as ex:
        parts = list(ex.map(lambda n: run_lens(model, n, st, code_f, facts, runtag, doc, v7 and n == "fit" and not v9, v9), names))
    f = [x for p in parts for x in p]
    kept, res["dropped_quote"] = verify_quotes(code_f + f, st)
    res["prejudge"] = kept
    if variant == "V3n":                      # lenses + quote proof, no second pass
        res["findings"] = kept
    elif variant in ("V5", "V7", "V9"):                     # lenses + quote proof + triage (sort, don't delete)
        res["findings"], res["dropped_judge"] = triage(judge_model or model, st, kept, runtag + variant.replace("V5", "") + (judge_model or ""))
    else:                                     # V3: strict keep/drop judge
        res["findings"], res["dropped_judge"] = judge(judge_model or model, st, kept, runtag + (judge_model or ""))
    return res


if __name__ == "__main__":
    variant, model, docname, runtag = sys.argv[1:5]
    r = run(variant, model, docname, runtag)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(r, indent=1, ensure_ascii=False))
