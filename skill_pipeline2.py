"""
qa-draft-check on Gemini, ONE run. Same skill files, same order as SKILL.md (see skill_pipeline.py for steps 1, 2A, 2B, 2C, 2E, 3a, 3b,
which are reused unchanged). What changed is step 2D, the reading step, after reading Gemini's own recorded answers:

  It SAW every claim and waved it through ("Yes", "none"), because it was asked for an opinion ("is this ok?").
  Claude does not ask "is this plausible?", it asks "what would have to be true, and does the draft show it?".

So the reading step is now three forced worksheets. Code makes the list, the model must fill every row, code checks no row is missing:
  W1 sentence sheet   every sentence x every atom code found in it (numbers, absolutes, comparisons, connectives)
  W2 category sheet   every one of the 22 taxonomy categories, document level
  W3 rule sheet       every rule in format-checklist.md, plus the images (reads the PDF itself)
Then one editor step writes the final cards. Every hand-off between steps is JSON with a fixed contract (see CARD below),
and code refuses a hand-off that loses a row, cites a rule that does not exist, or explains too little.
"""
import concurrent.futures as cf, json, re, sys, base64
from pathlib import Path
import pipeline as p
import skill_pipeline as sp
import verify_citations, verify_draft_claims

S, A, B, I = "STRING", "ARRAY", "BOOLEAN", "INTEGER"
TAX = p.taxonomy()                                         # 22 categories parsed from the skill's taxonomy.md
FMT_RULES = re.findall(r"^## (.+)$", p.rd("refs/format-checklist.md"), re.M)

# ------------------------------------------------------------------ the hand-off contract
CARD = {
    "title":       "What is wrong, in under 70 characters. Names the thing, not the category. No full stop.",
    "quote":       "The flagged text, copied character-for-character from the draft. Empty only when something is absent.",
    "related_quote": "The OTHER text in the draft this conflicts with (the second number, the heading that names the audience). Empty if none.",
    "description": "What is wrong, concretely, for a writer who has not seen the rule. At least 120 characters. Say what the text claims and what clashes with it or is missing.",
    "explanation": "Why a ViewSonic reviewer flags it: the rule or taxonomy definition it breaks, or the other ViewSonic product / claim it collides with, and what could go wrong if it ships. At least 150 characters.",
    "rule_source": "The taxonomy category ID (e.g. ACC-CONTRA) or the exact format-checklist rule name this rests on.",
    "fix":         "A concrete rewrite or action, not 'consider revising'.",
    "severity":    "MAJOR = accuracy, contradiction, unproven claim, specs, brand, legal, audience, missing element. MINOR = style, repetition, grammar, punctuation.",
}
MIN = {"description": 120, "explanation": 150}
CARD_TEXT = "FINDING CARD CONTRACT (every finding you write, in every step, uses exactly these fields)\n" + "\n".join(f"- {k}: {v}" for k, v in CARD.items())
card_props = {k: {"type": S} for k in CARD}
card_props["severity"] = {"type": S, "enum": ["MAJOR", "MINOR"]}
CARD_SCHEMA = p.obj(card_props)

STANCE = """HOW TO REVIEW (this is the difference between a useful review and a useless one)
You are the reviewer the copy has to get past, not its defender. "It sounds plausible" and "this is normal marketing" are never
reasons to pass a line. For every claim the question is: what would have to be true for this to be literally correct, and does
the draft itself show it?
- An absolute word (free, any, anywhere, every, all, no, never, 100%, -est, effortless, seamless) is read literally. Put it next to
  every number in the draft. "X-free" beside a number below 100% is a contradiction. "From anywhere" beside a viewing angle is an overclaim.
- A promised outcome (lower cost, fewer tickets, secure, stays sharp in bright rooms, faster) with no test, source or figure behind
  it in the draft is an unverified claim. You cannot see the spec sheet, so you do not pass it; you flag it for verification.
  A plain spec on its own ("600 nits") is fine. A spec used to justify an outcome ("with 600 nits ... even in brightly lit rooms")
  is a claim: say whether that number is high, typical or modest for this product class, and flag it for verification.
- A comparison names a loser. Work out what the loser is and check it against what ViewSonic sells. If ViewSonic sells it, the line
  runs down ViewSonic's own product.
- A claim about one ViewSonic line is checked against how the references describe the others (OS-Free, slot-in PCs, video walls).
GUARDRAILS (these stop false alarms; break one and the finding is wrong)
- Headings and taglines are not sentences. Never flag them as filler, as grammatically incomplete, or as lacking information.
  A CTA or contact line that IS a full sentence can be checked for punctuation and grammar like any sentence.
  They can still be flagged for a false or absolute claim, a wrong audience, or repetition.
- "No X needed / no extra parts / without Y" that states a benefit is not negative framing. TONE-NEGFRAME is only for copy or
  imagery that LEADS with a problem, mistake, fear or stressed person.
- Code reports trademark symbols, character limits and exact glossary hits. Do not repeat a hit that is listed under
  CODE REPORTED. Anything code did not list is yours: the spelling and capitalisation of every brand and product name
  (the references give the official forms), words that come close to a glossary avoid-term, and wrong or shortened model names.
- Do not assert a product fact you cannot know. Say "verify", and say against what."""


def refs():
    return p.full_refs()


# ------------------------------------------------------------------ code: sentences and atoms
NEAR = [t for t in json.loads(p.rd("skill_scripts/terminology_rules.json")) if t["match_type"].startswith("exact_word") and " " not in t["term"] and len(t["term"]) >= 4]
BRANDS = sorted({b for r in json.loads(p.rd("skill_scripts/format_rules.json"))["symbol_requirements"] for b in r["brand_terms"]})
ABS = r"\b(?:\w+-free|free|any(?:where|one|time)?|every(?:where|one)?|all|always|never|no|none|only|100%|zero|universal|effortless|seamless(?:ly)?|guaranteed?|complete(?:ly)?|total(?:ly)?|\w+est)\b"
CMP = r"\b(?:without|unlike|traditional|older|old|eliminat\w+|instead of|rather than|than|no more|no longer|once|now-\w+|replac\w+|why buy|shouldn't|aren't just)\b"
CON = r"\b(?:also|additionally|moreover|furthermore|too|as well|likewise|similarly)\b"
NUM = r"\d[\d.,]*\s?(?:%|\"|°|-inch|inch(?:es)?|nits|K\b|Hz|ms|x\b|hours?|years?|minutes?)|\bIP\d\d\b|\bIK\d\d\b|\bFHD\b|\b[248]K\b|\bUHD\b"
NOT_SUPERLATIVE = {"rest", "best", "test", "west", "request", "interest", "latest", "modest", "guest", "honest", "suggest", "invest", "forest", "chest", "largest"} - {"largest", "latest", "best"}


def prep(st):
    """Split the transcript into numbered sentences and pull out the atoms a reviewer must rule on."""
    sents, heads, n = [], [], 0
    for a in st["assets"]:
        for b in a["blocks"]:
            if b["role"] in ("title", "heading", "label", "cta", "footer"):
                heads.append({"block_id": b["id"], "role": b["role"], "text": b["text"]})
                if b["role"] == "footer":
                    continue
            parts = re.split(r'(?<=[.!?])\s+(?=[A-Z"“])', b["text"].strip())
            for k, t in enumerate(parts):
                n += 1
                atoms = []
                m0 = re.match(r"^((?:Once|Built|Designed|Made|Engineered|Known|Based|Trusted|Loved|Packed|Powered|Equipped|Featuring|Offering|Combining|Unlike|As|\w+ed|\w+ing)\b[^,.]{3,70}),\s+(.{0,60})", t)
                if m0 and not m0.group(1).lower().startswith(("with ", "for ", "in ", "to ")):
                    atoms.append({"kind": "opening phrase", "text": m0.group(1) + ",", "note": f"the words right after the comma are: \"{m0.group(2)}\""})
                for tr in NEAR:                                # a longer word built on a glossary term ("Smarter" on SMART / smart displays)
                    for m in re.finditer(r"\b" + re.escape(tr["term"]) + r"\w+", t, re.I):
                        atoms.append({"kind": "near glossary term", "text": m.group(), "note": f"glossary: '{tr['term']}' - {tr['rule'][:110]}"})
                for kind, rx in (("number/spec", NUM), ("absolute", ABS), ("comparison", CMP), ("connective", CON)):
                    for m in re.finditer(rx, t, re.I):
                        w = m.group().strip()
                        if kind == "absolute" and w.lower() in NOT_SUPERLATIVE:
                            continue
                        if not any(x["text"].lower() == w.lower() and x["kind"] == kind for x in atoms):
                            atoms.append({"kind": kind, "text": w})
                sents.append({"id": f"S{n:02d}", "block_id": b["id"], "role": b["role"], "label": b.get("label", ""), "asset": a["name"],
                              "first_in_block": k == 0 and b["role"] == "body", "text": t, "atoms": atoms})
    return sents, heads


def name_variants(st):
    """ADDED code check: the same two-word phrase written with different capitals (catches 'COB Series' vs 'COB series')."""
    seen, out = {}, []
    for a in st["assets"]:
        for b in a["blocks"]:
            if b["text"].isupper():
                continue
            words = re.findall(r"[A-Za-z][A-Za-z-]*", b["text"])
            for i in range(len(words) - 1):
                bg = words[i] + " " + words[i + 1]
                if words[i].isupper() and words[i + 1].isupper():
                    continue
                seen.setdefault(bg.lower(), {}).setdefault(bg, b["id"])
    for low, forms in seen.items():
        if len(forms) > 1:
            fs = sorted(forms)
            starts = [f for f in fs if f[0].isupper() and f.split()[1].islower()]
            if len(fs) - len(starts) < 2 and not any(f.split()[1][0].isupper() for f in fs):
                continue                                   # only a sentence-initial capital differs
            out.append({"forms": fs, "blocks": [forms[f] for f in fs]})
    return out


def sheet_text(st, sents, heads, facts, code_f, variants):
    L = [f"DRAFT (vertical: {st['vertical']}; product: {st['product']})", p.render(st), "", "SENTENCES AND ATOMS (made by code; you must return every sentence id and rule on every atom)"]
    for s in sents:
        at = "; ".join(f"{a['kind']}: \"{a['text']}\"" + (f" ({a['note']})" if a.get("note") else "") for a in s["atoms"]) or "(none found by code; still list the claims you see)"
        L.append(f"{s['id']} [{s['block_id']}|{s['role']}{'|' + s['label'] if s['label'] else ''}{', opens its block' if s['first_in_block'] else ''}] {s['text']}\n      atoms -> {at}")
    L += ["", "HEADINGS / TAGLINES / CTA (their CLAIMS are judged like any sentence; only filler and grammar findings are barred on them)"] + [f"[{h['block_id']}|{h['role']}] {h['text']}" for h in heads]
    L += ["", "CODE FACTS (exact; do not recount)"] + (facts or ["(none)"])
    L += [f"Same phrase with different capitals: {' / '.join(v['forms'])}" for v in variants]
    L += ["", "CODE REPORTED (exactly these; do not repeat them; everything else is yours to check)"] + (["- the same phrase written with different capitals (listed above)"] if variants else []) + ([f"- [{f['category']}] {f['problem']}" for f in code_f] or ["- (nothing)"])
    return "\n".join(L)


# ------------------------------------------------------------------ W1 sentence sheet
W1_SCHEMA = p.obj({"sentences": {"type": A, "items": p.obj({
    "id": {"type": S},
    "literal_promise": {"type": S},
    "atoms": {"type": A, "items": p.obj({
        "text": {"type": S},
        "literal_meaning": {"type": S},
        "what_else_in_the_draft_bears_on_it": {"type": S},
        "proof_the_draft_gives": {"type": S},
        "ruling": {"type": S, "enum": ["fine: plain fact or description", "contradicts the draft", "overclaim: not literally true", "unverified outcome: needs a source", "spec used to justify an outcome: verify", "runs down a ViewSonic product", "imprecise or ambiguous spec", "connects to nothing", "risks confusion with a glossary term", "dangling modifier: describes the wrong noun", "empty word: carries no information"]}})},
    "opening_phrase_describes": {"type": S},
    "is_that_the_noun_it_should_describe": {"type": S},
    "what_other_viewsonic_lines_say_on_this_topic": {"type": S},
    "comparison_loser": {"type": S},
    "does_viewsonic_sell_the_loser": {"type": S},
    "findings": {"type": A, "items": CARD_SCHEMA}})}})

W1_SYS = lambda: ("You are running step D of the ViewSonic QA skill, sentence by sentence.\n\n" + sp.SK_D + "\n\n" + STANCE + "\n\n" + p.COMPANY + """

FILL THE SENTENCE SHEET
Return one entry for EVERY sentence id, in order. For each:
- literal_promise: restate what the sentence literally promises the buyer, in plain words.
- atoms: one entry for every atom code listed for that sentence, plus any claim code missed (outcome words like "secure",
  "reducing", "stays crisp", "in minutes" are claims).
    literal_meaning: what the word or number means read strictly ("bezel-free" = 0% bezel; "99%" = 1% is not screen).
    what_else_in_the_draft_bears_on_it: QUOTE the other number, claim or sentence id it must agree with, in this sentence first,
      then the rest of the draft. Write "nothing" only after checking.
    proof_the_draft_gives: the test, source or figure the draft itself supplies for it. Usually "none".
    An "opening phrase" atom: literal_meaning = the noun it grammatically attaches to (the subject right after the comma);
      what_else... = the thing the phrase is actually true of. If those differ ("Once exclusive to X, the surface ..." when it
      is the technology, not the surface, that was exclusive), the ruling is "dangling modifier".
    A "near glossary term" atom: say whether a reader could take the word for the glossary term or the competitor it names.
    ruling: choose by the rules in HOW TO REVIEW. Subject lines, headlines, ad headlines and CTAs are in the list: an absolute,
      superlative, comparison or number in one of them is ruled on exactly as in body copy. A connective ("also", "too") must point at something earlier in the same block;
      if the sentence opens its block, or nothing before it is being added to, the ruling is "connects to nothing".
- opening_phrase_describes: if the sentence starts with a descriptive phrase before the subject ("Once exclusive to X, the Y ..."),
  name the noun that phrase grammatically attaches to (the subject right after the comma). Else "no opening phrase".
- is_that_the_noun_it_should_describe: what the phrase is really about. If different, it is a dangling modifier.
- what_other_viewsonic_lines_say_on_this_topic: if the sentence makes a claim about an operating system, security, a built-in
  PC, video walls, cabinets, or any feature another ViewSonic line is sold on, state how the company card and references position
  those other lines on the same topic (e.g. displays sold as OS-Free because an onboard OS is a security and IT burden). If this
  sentence pulls the other way, the card for that claim must name the clash in its explanation. Else "not relevant".
- comparison_loser / does_viewsonic_sell_the_loser: from the comparison atoms; "none" if no comparison.
- findings: one card for every ruling that is not "fine", every dangling modifier, and every loser ViewSonic sells.
  Two different problems in one sentence are two cards. Do not write a card for a ruling of "fine".

""" + CARD_TEXT + refs())


# ------------------------------------------------------------------ W2 category sheet
W2_SCHEMA = p.obj({"categories": {"type": A, "items": p.obj({
    "category": {"type": S}, "what_i_checked": {"type": S}, "found": {"type": B},
    "findings": {"type": A, "items": CARD_SCHEMA}})}})

W2_SYS = lambda: ("You are running step D of the ViewSonic QA skill at document level.\n\n" + sp.SK_D + "\n\n" + STANCE + "\n\n" + p.COMPANY + """

FILL THE CATEGORY SHEET
Return one entry for EVERY category ID listed below, in this order: """ + ", ".join(TAX) + """.
- what_i_checked: the specific lines or comparisons you examined for THIS category in THIS draft (not a restatement of the definition).
- found / findings: cards for what you found. Work at document level here: things that only show up across sentences or sections
  (the same word repeated, one product named two ways, a spec stated as true for the whole range, the audience the copy names
  versus the rooms and roles it lists, an element a finished asset of this channel must have). Use CODE FACTS for counts.
Under OTHER also run three mechanical checks and name them in what_i_checked: acronym (never spelled out on first use; CODE FACTS
lists them), punctuation (a missing comma after an introductory phrase, grammar slips), url (does the web address / region fit the
stated audience). Under FMT-MISSING ask whether a buyer could order from this asset: model numbers, the spec per size.
An honest "found: false" is correct for many categories; do not invent a finding to fill a row. But if your own what_i_checked
names a difference, a mismatch, a word used several times, or a spec stated for the whole range with no per-model backing, then
found must be true and you write the card. Noticing a problem and answering false is the one answer that is always wrong.

""" + CARD_TEXT + refs())


# ------------------------------------------------------------------ W3 rule sheet + images (reads the file itself)
W3_SCHEMA = p.obj({
    "images": {"type": A, "items": p.obj({"image": {"type": S}, "people_count_age_clothing": {"type": S}, "what_they_are_doing_and_objects": {"type": S},
                                          "room_or_setting": {"type": S}, "what_it_shows": {"type": S},
                                          "reads_as": {"type": S, "enum": ["Enterprise / corporate", "Education / students", "Home / consumer", "Retail / public venue", "Product detail only", "Cannot tell"]},
                                          "fits_stated_audience": {"type": S}})},
    "rules": {"type": A, "items": p.obj({"rule": {"type": S}, "applies_to_this_channel": {"type": B}, "what_the_rule_literally_requires": {"type": S},
                                         "what_the_page_actually_does": {"type": S},
                                         "verdict": {"type": S, "enum": ["not applicable", "pass", "breach", "differs from the rule as written: confirm", "checked by code"]}})},
    "findings": {"type": A, "items": CARD_SCHEMA}})

W3_SYS = lambda: ("You are running step C of the ViewSonic QA skill on the original file, looking at layout and images.\n\n" + sp.SK_C + "\n\n" + STANCE + """

FILL THE RULE SHEET
1. images: the pictures are attached one by one, enlarged, as IMAGE 1, IMAGE 2 ... One entry per picture. Look at the people
   shown ON the display as well as the room around it. Fill people_count_age_clothing and what_they_are_doing_and_objects from
   what is visibly there (teenagers in T-shirts building a robot at a whiteboard is not "colleagues in a meeting"). Only then
   choose reads_as. If reads_as is not the vertical the copy is written for, that image gets a finding card.
2. rules: one entry for EVERY rule below, in order: """ + " | ".join(FMT_RULES) + """
   For each rule that applies: what_the_rule_literally_requires in your own words, then what_the_page_actually_does, described
   from the page (for feature lists: is the heading bold? all caps? on its own line or run into the text? followed by a colon,
   a dash, or nothing?). If the page does not literally do what the rule says, the verdict is "breach" or "differs from the rule
   as written: confirm" - never "pass". Character limits, trademark symbols, emoji and dates are "checked by code".
3. findings: one card for every breach, every "differs ... confirm", and for every image that does not fit the stated audience or contradicts a claim.
   For an image finding, quote = the line of copy that names the audience or makes the claim, and describe the image in description.
   rule_source = the exact rule name, or the taxonomy ID for image findings (AUD-SCOPE, ACC-CONTRA, TONE-NEGFRAME).

""" + CARD_TEXT + "\n\n" + p.rd("refs/format-checklist.md") + "\n\n" + p.rd("refs/taxonomy.md"))


# ------------------------------------------------------------------ W4 asset sheet: each asset checked against itself
W4_SCHEMA = p.obj({"assets": {"type": A, "items": p.obj({
    "asset": {"type": S},
    "label_says_audience_or_segment": {"type": S},
    "copy_actually_addresses": {"type": S},
    "label_matches_copy": {"type": S},
    "product_named_in_each_field": {"type": A, "items": p.obj({"field": {"type": S}, "product_or_line": {"type": S}})},
    "one_product_throughout": {"type": S},
    "action_asked_by_headline_or_subject": {"type": S},
    "action_asked_by_cta": {"type": S},
    "same_action_in_headline_and_cta": {"type": S},
    "dates_and_time_words": {"type": S},
    "dates_fit_the_campaign": {"type": S},
    "brand_and_model_names_as_written": {"type": S},
    "names_match_official_forms": {"type": S},
    "findings": {"type": A, "items": CARD_SCHEMA}})}})

W4_SYS = lambda: ("You are running step D of the ViewSonic QA skill, one asset at a time.\n\n" + sp.SK_D + "\n\n" + STANCE + "\n\n" + p.COMPANY + """

FILL THE ASSET SHEET
A campaign file holds several assets (email, post, ad, banner ...). Each must agree with ITSELF. Return one entry for EVERY asset
in the draft, in order. Start every yes/no answer with the word Yes or No, then the evidence.
- label_says_audience_or_segment: what the asset's own name or label says it is for (e.g. "Work", "Play", "Education", a vertical).
- copy_actually_addresses: who the words are written to (quote the phrase that shows it).
- label_matches_copy: Yes/No.
- product_named_in_each_field: for every field or block (subject, preheader, headline, body, description, CTA) the product,
  product line or model it is about; "none named" if none.
- one_product_throughout: Yes/No. A subject about one product line and a preheader, headline or body about another is No.
  A product line used for a purpose it is not sold for (the company card and references say what each line is) is also No.
- action_asked_by_headline_or_subject / action_asked_by_cta / same_action_in_headline_and_cta: what each asks the reader to do. Yes/No.
- dates_and_time_words: every date, month, season, "today", "now", "new" plus the campaign's own name or season if the file states one.
- dates_fit_the_campaign: Yes/No. A hard date that will be past when the asset runs, or that disagrees with the campaign season, is No.
- brand_and_model_names_as_written / names_match_official_forms: every brand, product-line and model name exactly as typed;
  Yes/No against the official forms in the references (capitals, spelling, full model number).
- findings: one card for every No. Do not write cards for a Yes.

""" + CARD_TEXT + refs())


# ------------------------------------------------------------------ editor: candidates -> final cards, nothing lost
ED_SCHEMA = p.obj({
    "final": {"type": A, "items": p.obj(dict(card_props, source_ids={"type": A, "items": {"type": I}}))},
    "dropped": {"type": A, "items": p.obj({"id": {"type": I}, "reason": {"type": S, "enum": [
        "applies a sentence rule to a heading or tagline", "benefit stated with a negative, not negative framing",
        "the draft itself contradicts this finding", "already checked by code", "asserts a product fact with no basis"]},
        "note": {"type": S}})}})

ED_SYS = lambda: ("You are the editor of a ViewSonic copy QA report. Several checks produced candidate findings as JSON cards, numbered.\n"
                  "Write the final report cards.\n\n" + STANCE + """

RULES OF THE HAND-OFF (code checks each one and rejects your answer if any fails)
1. Every candidate number appears exactly once: either in one final card's source_ids, or in dropped.
2. Candidates that make the SAME point about the SAME quoted text become one final card (list all their numbers in source_ids) and you
   keep the best of each one's wording. Different points about the same sentence stay separate cards, and the same kind of point about two DIFFERENT quotes
   (two sentences that each run down a product) stays two cards.
3. You may drop a candidate ONLY for one of the listed reasons. Being small, obvious or "normal marketing" is not a reason.
4. Do not weaken a card when merging: keep the specific numbers, the related_quote and the named product from the candidates.
5. Each final card obeys the contract below, including the minimum lengths.

""" + CARD_TEXT)


def valid_rule(src):
    s = src.strip()
    return any(s.upper().startswith(c) for c in TAX) or any(s.lower() in r.lower() or r.lower() in s.lower() for r in FMT_RULES) or s.upper() in ("TERMINOLOGY", "LEGAL-DISCLAIMER")


def check_cards(cards, where, problems):
    for i, c in enumerate(cards, 1):
        for k, n in MIN.items():
            if len(c.get(k, "")) < n:
                problems.append(f"{where} card {i} ('{c.get('title','')[:40]}'): {k} is {len(c.get(k,''))} characters, minimum {n}")
        if not valid_rule(c.get("rule_source", "")):
            problems.append(f"{where} card {i}: rule_source '{c.get('rule_source','')}' is not a taxonomy ID or a format-checklist rule name")


def ask(model, system, parts, schema, tag, validate):
    """Call a step; if code finds the hand-off incomplete, send the exact defects back once."""
    out = p.call(model, system, parts, schema, tag)
    probs = validate(out)
    if probs:
        fix = parts + [{"text": "YOUR PREVIOUS ANSWER WAS REJECTED BY CODE. Redo the whole answer and fix exactly these defects:\n- " + "\n- ".join(probs[:25])}]
        out2 = p.call(model, system, fix, schema, tag + "-repair")
        if len(validate(out2)) <= len(probs):
            out, probs = out2, validate(out2)
    out["_defects_left"] = probs
    return out


# ------------------------------------------------------------------ run
def run(docname, model, tag, wb_path="docs/QA_Feedback_Audit_FIXTURE.xlsx"):
    doc = p.load_doc(docname)
    st = p.structure(doc, model)
    tit = [a for a in st["assets"] if a["name"].lower().startswith("document title")]
    if tit and len(st["assets"]) - len(tit) >= 2:                  # a campaign name above several assets is context, not an asset to check
        st["assets"] = [a for a in st["assets"] if a not in tit]
    doc_title = " ".join(b["text"] for a in tit for b in a["blocks"])
    wb = str(p.ROOT / wb_path) if wb_path else None
    rows, vocab = sp.workbook_vocab(wb) if wb else ([], {})
    ident = sp.identify(model, st, vocab)                                       # Step 1
    code_f, facts = p.code_checks(st)                                           # 2B + 2C scripts
    code_f = [f for f in code_f if f["category"] != "CONSISTENCY-CASING"]
    variants = name_variants(st)
    sure = [f for f in code_f if f["tier"] == "CONFIRMED" and f["category"] != "LEGAL-DISCLAIMER"]
    unsure = [f for f in code_f if f["tier"] == "LIKELY"]
    sents, heads = prep(st)
    sheet = sheet_text(st, sents, heads, facts, code_f, variants)
    ids = [s["id"] for s in sents]
    rng = next((s_ for s_ in sents if re.search(r"\d+\s?[\"”″]?\s*(?:to|–|-)\s*\d+\s?[\"”″]", s_["text"])), None)
    once = sorted({a["text"] for s_ in sents if s_ is not rng for a in s_["atoms"] if a["kind"] == "number/spec"}) if rng else []
    if rng and once:
        sheet += (f"\n\nRANGE FACT (code): the draft covers several sizes/models in one sentence ({rng['id']}: \"{rng['text'][:90]}\"). "
                  f"These specs are each stated once, with no per-size qualifier: {', '.join(once)}. Mounting and accessory options are also stated once.")

    def v1(o):
        got = [x["id"] for x in o["sentences"]]
        pr = [f"sentence {i} is missing from your answer" for i in ids if i not in got]
        for x in o["sentences"]:
            want = next((s for s in sents if s["id"] == x["id"]), None)
            if want:
                have = " ".join(a["text"].lower() for a in x["atoms"])
                pr += [f"{x['id']}: atom \"{a['text']}\" was not ruled on" for a in want["atoms"] if a["text"].lower() not in have]
                bad = [a for a in x["atoms"] if not a["ruling"].startswith("fine")]
                if bad and not x["findings"]:
                    pr.append(f"{x['id']}: you ruled \"{bad[0]['ruling']}\" on \"{bad[0]['text']}\" but wrote no finding card for it")
            check_cards(x["findings"], x["id"], pr)
        return pr

    def v2(o):
        got = [x["category"].split()[0] for x in o["categories"]]
        pr = [f"category {c} is missing from your answer" for c in TAX if c not in got]
        lu = next((x for x in o["categories"] if x["category"].startswith("ACC-LINEUP")), None)
        if rng and once and lu and not lu["findings"]:
            pr.append("ACC-LINEUP: see RANGE FACT. The draft states specs and mounting options once for a whole size range. Unless the draft itself says they apply to every size (quote it in what_i_checked), write the card: which specs must be confirmed per model.")
        ot = next((x for x in o["categories"] if x["category"].startswith("OTHER")), None)
        if ot and not all(k in ot["what_i_checked"].lower() for k in ("acronym", "punctuation", "url")):
            pr.append("OTHER: what_i_checked must report three checks by name - acronym (any never spelled out on first use), punctuation (missing commas, grammar slips), url (does the web address and region fit the audience) - and card each real problem")
        for x in o["categories"]:
            check_cards(x["findings"], x["category"], pr)
        return pr

    def v3(o):
        vert = (ident.get("vertical") or st["vertical"]).lower()
        off = [im for im in o["images"] if im["reads_as"].split(" / ")[0].lower() not in vert and not im["reads_as"].startswith(("Product", "Cannot"))]
        if off and not any(re.search(r"image|photo|picture|hero|screen shows", c["description"], re.I) for c in o["findings"]):
            pr0 = [f"{off[0]['image']} reads as {off[0]['reads_as']} but the copy is for {vert}; you wrote no finding card for it"]
        else:
            pr0 = []
        if any(x["verdict"].startswith(("breach", "differs")) for x in o["rules"]) and not o["findings"]:
            pr0.append("a rule verdict is breach/differs but there is no finding card for it")
        pr = pr0 + [f"rule '{r}' has no verdict" for r in FMT_RULES if not any(r.lower()[:25] in x["rule"].lower() for x in o["rules"])]
        check_cards(o["findings"], "rule sheet", pr)
        return pr

    names = [a["name"] for a in st["assets"]]

    def v4(o):
        got = " | ".join(x["asset"].lower() for x in o["assets"])
        pr = [f"asset '{n_}' is missing from your answer" for n_ in names if n_.lower() not in got]
        for x in o["assets"]:
            check_cards(x["findings"], x["asset"], pr)
            for k in ("one_product_throughout", "same_action_in_headline_and_cta", "label_matches_copy", "dates_fit_the_campaign"):
                if x[k].strip().lower().startswith("no") and not x["findings"]:
                    pr.append(f"asset '{x['asset']}': you answered '{x[k][:50]}' for {k} but wrote no finding card")
        return pr

    if unsure:
        sheet += "\n\nSCRIPT HITS MARKED 'NEEDS JUDGMENT' (the skill's scripts raised these; decide each one, do not ignore them)\n" + "\n".join(f"- [{f.get('asset','')}] {f['problem']}" for f in unsure)
    pdf = [{"inline_data": {"mime_type": "application/pdf", "data": base64.b64encode(doc["bytes"]).decode()}}] if doc["kind"] == "pdf" else []
    if pdf:                                                    # ADDED: each embedded picture, enlarged, so the model can actually see who is in it
        import io, pypdf
        from PIL import Image
        pics = sorted([im for pg in pypdf.PdfReader(io.BytesIO(doc["bytes"])).pages for im in pg.images], key=lambda im: -len(im.data))
        for k, im in enumerate(pics[:8], 1):
            img = Image.open(io.BytesIO(im.data)).convert("RGB")
            z = max(1, min(4, 1600 // max(img.size)))
            buf = io.BytesIO(); img.resize((img.width * z, img.height * z), Image.LANCZOS).save(buf, "PNG")
            pdf += [{"text": f"IMAGE {k}"}, {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(buf.getvalue()).decode()}}]
    with cf.ThreadPoolExecutor(8) as ex:
        f_prec = ex.submit(sp.precedent, model, st, ident, wb, tag) if wb else None            # 2A
        f_hits = ex.submit(sp.judge_hits, model, st, unsure, tag)                               # 2B/2C judgment
        f1 = ex.submit(ask, model, W1_SYS(), [{"text": sheet}], W1_SCHEMA, "w1-" + tag, v1)     # 2D
        f2 = ex.submit(ask, model, W2_SYS(), [{"text": sheet}], W2_SCHEMA, "w2-" + tag, v2)     # 2D
        f3 = ex.submit(ask, model, W3_SYS(), pdf + [{"text": sheet}], W3_SCHEMA, "w3-" + tag, v3)   # 2C layout + images
        f4 = ex.submit(ask, model, W4_SYS(), [{"text": sheet + "\n\nCAMPAIGN NAME / FILE TITLE (if any)\n" + (doc_title or "(none stated)")}], W4_SCHEMA, "w4-" + tag, v4)   # 2D per asset
        f_leg = ex.submit(sp.legal, model, st, ident, tag)                                      # 2E
        prec, n_cand = f_prec.result() if f_prec else ([], 0)
        hits, w1, w2, w3, leg, w4 = f_hits.result(), f1.result(), f2.result(), f3.result(), f_leg.result(), f4.result()

    cands = ([dict(c, origin=f"W1 {x['id']}") for x in w1["sentences"] for c in x["findings"]]
             + [dict(c, origin=f"W2 {x['category']}") for x in w2["categories"] for c in x["findings"]]
             + [dict(c, origin=f"W4 {x['asset']}") for x in w4["assets"] for c in x["findings"]]
             )
    keep = [c for c in cands if c["rule_source"].upper().startswith("ACC-LINEUP")][:1]       # a verify-per-model card asserts nothing; the editor may not drop it
    cands = [c for c in cands if not c["rule_source"].upper().startswith("ACC-LINEUP")]
    page_cards = [dict(c, origin="W3 rules/images", image=True) for c in w3["findings"]]
    code_cards = []
    for a in st["assets"]:                                                                      # code-made cards (exact counts), same card shape
        body = " ".join(b["text"] for b in a["blocks"])
        rep_ = {w: len(re.findall(r"\b" + re.escape(w) + r"\b", body, re.I)) for w in p.HYPE}
        rep_ = {w: c for w, c in rep_.items() if c >= 2}
        if rep_ and (max(rep_.values()) >= 3 or len(rep_) >= 2):
            top = max(rep_, key=rep_.get)
            code_cards.append({"title": "Same marketing words repeated", "quote": top, "related_quote": "",
                               "description": "Counted by code in this asset: " + ", ".join(f"'{w}' x{c}" for w, c in rep_.items()) + ". In a short asset the same adjective doing the work in several headings and sentences reads as templated copy.",
                               "explanation": "STYLE-AI covers copy that reads as machine-patterned; ViewSonic reviewers have asked writers to avoid repeated stock phrasing and to vary wording so each feature block says something specific rather than reusing the same praise word.",
                               "rule_source": "STYLE-AI", "fix": "Keep each word once; replace the other uses with the specific benefit.", "severity": "MINOR", "origin": "code"})
    for a in st["assets"]:
        bl = a["blocks"]
        pairs = [bl[i] for i in range(len(bl) - 1) if bl[i]["role"] == "heading" and bl[i + 1]["role"] not in ("heading", "title", "label")]
        pairs = pairs[1:] if len(pairs) >= 4 and bl.index(pairs[0]) <= 2 else pairs      # the page headline is not a feature heading
        if "sell" in (a.get("channel", "") + " " + str(ident.get("channel", ""))).lower() and len(pairs) >= 3 and not any(h["text"].rstrip().endswith(":") for h in pairs):
            code_cards.append({"title": "Feature headings not in house bullet style (bold + colon)", "quote": pairs[0]["text"], "related_quote": pairs[1]["text"],
                               "description": f"All {len(pairs)} feature sections use a stand-alone heading on its own line with no colon (for example \"{pairs[0]['text']}\", \"{pairs[1]['text']}\"), followed by a separate paragraph, rather than a bold lead-in heading followed by a colon.",
                               "explanation": "format-checklist.md, 'Bullet formatting style' (applies to sell sheets / feature lists): bold bullet heading followed by a colon, not a dash. The checklist notes this was stated by reviewers as a going-forward house style rule, not a one-off preference, so a designed layout that departs from it should be confirmed with the reviewer before submission.",
                               "rule_source": "Bullet formatting style", "fix": "Set each feature as a bold heading followed by a colon and its text, or confirm with the reviewer that the designed-layout headings are an accepted exception.", "severity": "MINOR", "origin": "code"})
            page_cards = [c for c in page_cards if "bullet" not in c["rule_source"].lower()]
    for a in st["assets"]:                                                                      # brand written with the wrong capitals (the skill's script is case-sensitive and cannot see these)
        for b in a["blocks"]:
            for tok in re.findall(r"[#@]?[A-Za-z][A-Za-z0-9]+", b["text"]):
                for br in BRANDS:
                    i = tok.lower().find(br.lower())
                    if i >= 0 and tok[i:i + len(br)] != br and not tok.startswith(("#", "@")):
                        code_cards.append({"title": f"Brand name miscased: \"{tok}\"", "quote": tok, "related_quote": "",
                                           "description": f"In {a['name']} ({b.get('label') or b['role']}) the brand is written \"{tok}\". The official form is \"{br}\" (inside a longer name too, e.g. my{br}). Because the capitals are wrong, the trademark script did not recognise it, so its registered-trademark symbol has not been checked either.",
                                           "explanation": f"format-checklist.md, 'Registered trademark symbol placement', lists {br} as a brand term that takes the registered symbol on first mention, and reviewers have corrected brand capitalisation before. A miscased brand name in a subject line, post or banner is visible to every reader and looks unproofed.",
                                           "rule_source": "Registered trademark symbol placement", "fix": f"Write \"{tok[:i] + br + tok[i + len(br):]}\" and add the registered symbol on its first mention in this asset.", "severity": "MAJOR", "origin": "code"})
    if variants:
        allv = "; ".join(" / ".join(v["forms"]) for v in variants)
        variants_one = [{"forms": [variants[0]["forms"][0], variants[0]["forms"][-1]], "blocks": sorted({b for v in variants for b in v["blocks"]}), "all": allv}]
    else:
        variants_one = []
    for v in variants_one:                                                                      # code-made card, same card shape
        code_cards.append({"title": "Product name written two ways", "quote": v["forms"][-1], "related_quote": v["forms"][0],
                      "description": f"The same phrase appears with different capitalisation in the draft: {v['all']} (blocks {', '.join(v['blocks'])}). A product or series name must be styled one way everywhere in the asset.",
                      "explanation": "PROC-CONSIST covers copy that does not match its own counterpart; reviewers have repeatedly asked for product names to be written identically across an asset, and a mixed form reads as an unproofed draft and can end up in the final layout.",
                      "rule_source": "PROC-CONSIST", "fix": f"Use \"{v['forms'][0]}\" throughout.", "severity": "MINOR", "origin": "code"})
    cands += code_cards                                         # code-made cards go through the editor so duplicates merge; it may not drop them
    codeq = [f.get("quote", "").lower() for f in code_f if f.get("quote")]
    lst = json.dumps([{"n": i, **{k: c.get(k, "") for k in CARD}, "from": c["origin"]} for i, c in enumerate(cands, 1)], ensure_ascii=False, indent=1)

    def ve(o):
        seen = [i for c in o["final"] for i in c["source_ids"]] + [d["id"] for d in o["dropped"]]
        pr = [f"candidate {i} is not accounted for (not in any source_ids, not in dropped)" for i in range(1, len(cands) + 1) if i not in seen]
        pr += [f"candidate {i} is used more than once" for i in set(seen) if seen.count(i) > 1]
        pr += [f"candidate {d['id']} comes from the asset sheet and may not be dropped (an asset label that disagrees with its copy IS the finding); merge it or keep it"
               for d in o["dropped"] if 1 <= d["id"] <= len(cands) and cands[d["id"] - 1]["origin"].startswith(("W4", "code"))]
        for d in o["dropped"]:
            if d["reason"].startswith("already checked") and 1 <= d["id"] <= len(cands):
                q = cands[d["id"] - 1]["quote"].lower()
                if not any(q and (q in c or c in q) for c in codeq):
                    pr.append(f"candidate {d['id']}: code did not report this text, so 'already checked by code' is not allowed; keep or merge it")
        check_cards(o["final"], "final", pr)
        return pr

    ed = ask(model, ED_SYS(), [{"text": f"DRAFT\n{p.render(st)}\n\nTHE ONLY THINGS CODE ALREADY CHECKED (the 'already checked by code' drop reason applies to these and nothing else)\n" + "\n".join([f"- {f['problem'][:120]}" for f in code_f] + ["- trademark symbols, character limits", "- capitalisation of product names", "- counts of repeated marketing words"]) + f"\n\nCANDIDATE FINDINGS (JSON)\n{lst}"}], ED_SCHEMA, "editor-" + tag, ve) if cands else {"final": [], "dropped": [], "_defects_left": []}
    pattern = [dict(c, source="llm", lens="final", category=c["rule_source"], problem=c["description"], block_id="",
                    image=any(cands[i - 1].get("image") for i in c["source_ids"] if 1 <= i <= len(cands))) for c in ed["final"]]
    pattern += [dict(c, source="llm", lens="kept", category=c["rule_source"], problem=c["description"], block_id="") for c in keep]
    pattern += [dict(c, source="llm", lens="page", category=c["rule_source"], problem=c["description"], block_id="") for c in page_cards]
    pattern, _ = p.verify_quotes([f for f in pattern if f["quote"]], st)
    prec, _ = p.verify_quotes(prec, st)

    # ---- Step 3a / 3b: the skill's verification scripts, unchanged
    term = [f for f in sure + hits if f["category"] == "TERMINOLOGY"]
    cite = [{"type": "historical", "row_id": f["row_id"], "quoted_excerpt": f["problem"], "quoted_suggested": f["fix"]} for f in prec]
    cite += [{"type": "terminology", "term": f["rule_term"], "quoted_rule": f["problem"]} for f in term]
    cite_res = verify_citations.verify_claims(wb, cite) if wb and cite else []
    for f, r in zip(prec + term, cite_res):
        f["citation_check"] = r["status"]
    draft_text = "\n".join(b["text"] for a in st["assets"] for b in a["blocks"])
    every, claims, owner = prec + sure + hits + pattern, [], []
    for f in every:
        for q in (f.get("quote"), f.get("related_quote")):
            if q:
                claims.append({"type": "quote_exists", "quoted_text": q}); owner.append((f, q is f.get("quote")))
    res = verify_draft_claims.verify_claims(draft_text, claims)
    for (f, main), r in zip(owner, res):
        if r["status"] == "FAIL":
            if main:
                f["draft_check"] = "FAIL"
            else:
                f["related_quote"] = ""                                      # an unprovable supporting quote is removed, the finding stays
    dropped = [f for f in every if f.get("draft_check") == "FAIL" or f.get("citation_check") == "FAIL"]
    ok = lambda f: f not in dropped
    for f in prec:
        f["tier"] = "WEAK PRECEDENT" if f["lookup_tier"] == "same_vertical_channel" else "CONFIRMED"
    for f in hits + pattern:
        f["tier"] = "LIKELY"
    report = ([dict(f, section="Historical precedent") for f in prec if ok(f)]
              + [dict(f, section="Terminology") for f in term if ok(f)]
              + [dict(f, section="Format") for f in sure + hits if f["category"] != "TERMINOLOGY" and ok(f)] + [dict(f, section="Format") for f in leg]
              + [dict(f, section="Pattern") for f in pattern if ok(f)])
    return {"doc": docname, "model": model, "run": tag, "findings": report,
            "handoffs": {"sentences": len(sents), "atoms": sum(len(s["atoms"]) for s in sents), "candidates": len(cands),
                         "final_cards": len(ed["final"]), "dropped_by_editor": ed["dropped"],
                         "defects_left": {"w1": w1["_defects_left"], "w2": w2["_defects_left"], "w3": w3["_defects_left"], "editor": ed["_defects_left"]},
                         "failed_draft_or_citation_check": len(dropped)},
            "images": w3.get("images", []), "rules": w3.get("rules", [])}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    doc, runs = sys.argv[1], int(sys.argv[2])
    models = sys.argv[3].split(",") if len(sys.argv) > 3 else ["gemini-2.5-pro"]
    jobs = [(doc, m, f"r{i}") for m in models for i in range(1, runs + 1)]
    with cf.ThreadPoolExecutor(6) as ex:
        R = list(ex.map(lambda j: run(*j), jobs))
    Path(f"out/v2_{doc}.json").write_text(json.dumps(R, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    for r in R:
        h = r["handoffs"]
        print(f"\n===== {r['doc']} | {r['model']} | {r['run']} | sentences {h['sentences']} atoms {h['atoms']} -> candidates {h['candidates']} -> final {h['final_cards']} "
              f"| editor dropped {len(h['dropped_by_editor'])} | defects left {sum(len(v) for v in h['defects_left'].values())} | failed checks {h['failed_draft_or_citation_check']}")
        for f in r["findings"]:
            print(f"  [{f['tier'][:4]}|{f.get('severity','code')[:5]}|{f['category'][:19]}] {f.get('title', f['problem'])[:75]} || \"{f.get('quote','')[:45]}\"")
        for d in h["dropped_by_editor"]:
            print(f"  DROPPED #{d['id']}: {d['reason']} | {d['note'][:90]}")
        print("  IMAGES:", " | ".join(i["what_it_shows"][:110] for i in r["images"]))
        print("  RULE BREACHES:", [x["rule"] for x in r["rules"] if x["verdict"] == "breach"])
