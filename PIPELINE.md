# qa-draft-check on Gemini: how the pipeline works

Locked in on 2026-12-16. This is the version that matched Claude Opus + the skill on the LDE-COB sell sheet
(17 of 17 findings, in one run, three separate runs in a row).

- Pipeline: `skill_pipeline2.py` (reading step, editor, report) on top of `skill_pipeline.py` (skill steps 1, 2A, 2B/2C judgment, 2E) and `pipeline.py` (Gemini calls, transcript, code checks).
- Model: `gemini-2.5-pro`. Gemini 3.1 Pro was worse on the older pipeline and has NOT been rerun on this one.
- Goal: replace the Claude skill for the coworker with a website function on Gemini, same quality or better, in ONE run.

## Run it

```
set PYTHONUTF8=1
set GEMINI_API_KEY=<key>          (never write the key into this folder)
python skill_pipeline2.py <doc> <runs> [models]
python skill_pipeline2.py sellsheet 1 gemini-2.5-pro
```

`<doc>` is a name in `docs/` (`sellsheet` = `docs/sellsheet.pdf`, `seeded` = `docs/seeded.txt`).
Output: `out/v2_<doc>.json` (every finding card plus hand-off counts). Gemini answers are cached in `cache/`.
Needs: Python, `pypdf`, `openpyxl`, `Pillow`.

## The rule that must not be broken

Everything the skill has is used the way the skill uses it. The skill's scripts in `skill_scripts/` are unmodified copies
and are called as-is. The skill's reference files in `refs/` are given to the model whole. The step order and the report
labels come from `SKILL.md`. Anything added on top is listed under "Additions" below and must stay labelled as an addition.

## Steps, in order

| # | Step | Skill step | Who | What happens | Code |
|---|---|---|---|---|---|
| 1 | Read the file | (addition) | Gemini, proved by code | PDF is transcribed into assets and blocks (title, heading, body, cta, footer). Code compares the transcript with the PDF text layer, whitespace stripped, and reports coverage. Needed because the PDF text layer is letter-spaced ("Vie w S on ic") and the skill's exact-match scripts silently pass on it. | `pipeline.structure` |
| 2 | Identify | Step 1 | Gemini | Asset type, channel, vertical, product, mapped to the spellings used in the workbook. | `skill_pipeline.identify` |
| 3 | Past feedback | 2A | Script + Gemini | `lookup_precedent.py` returns candidate workbook rows. Gemini returns only row id + block id + quote. Code copies the reviewer's excerpt, suggested fix, stakeholder and source from the workbook, so the model cannot reword history. | `skill_pipeline.precedent` |
| 4 | Terminology | 2B | Script | `terminology_scan.py`, unchanged. Hits marked "needs judgment" go to Gemini, as SKILL.md says. | `pipeline.code_checks`, `skill_pipeline.judge_hits` |
| 5 | Format | 2C | Script | `format_check.py`, unchanged, per asset and channel. | same |
| 6 | Legal disclaimer | 2E | Gemini + code | Gemini names the applicable variant heading from `legal-disclaimers.md`; code checks whether the disclaimer is present. Nothing is inserted automatically. | `skill_pipeline.legal` |
| 7 | Sentence sheet (W1) | 2D | Code + Gemini | Code splits the draft into numbered sentences and extracts "atoms": numbers/specs, absolute words, comparisons, connectives, opening phrases. Gemini must return every sentence and rule on every atom with a fixed list of rulings. | `prep`, `W1_SYS` |
| 8 | Category sheet (W2) | 2D | Gemini | One answer for each of the 22 taxonomy categories at document level: what it checked, found or not, cards. Under OTHER it must report three checks by name: acronym, punctuation, url. | `W2_SYS` |
| 9 | Rule sheet + images (W3) | 2C layout | Gemini | Gets the PDF plus every embedded picture separately, enlarged. Describes each picture (people, age, clothing, activity, setting), picks what vertical it reads as, and gives a verdict on every rule in `format-checklist.md`. | `W3_SYS` |
| 10 | Editor | (addition) | Gemini | Merges candidates that make the same point about the same quote into final cards. Every candidate must be accounted for. May drop only for five listed reasons. | `ED_SYS` |
| 11 | Verify citations | 3a | Script | `verify_citations.py`, unchanged, on every historical and terminology citation. | `run` |
| 12 | Verify draft claims | 3b | Script | `verify_draft_claims.py`, unchanged: every quote must exist in the draft. A finding whose main quote fails is removed; a failing supporting quote is blanked. | `run` |
| 13 | Report | Step 4 | Code | Sections in skill order: Historical precedent, Terminology, Format, Pattern. Tiers: CONFIRMED, LIKELY, WEAK PRECEDENT. | `run` |

Steps 3 to 9 run in parallel. It is one pass. There is no voting and no "run it three times and merge".

## The hand-off contract (the JSON card)

Every finding, in every step, is the same card. Code refuses a card that breaks it.

| Field | What goes in it |
|---|---|
| `title` | What is wrong, under 70 characters. Names the thing, not the category. |
| `quote` | Flagged text, copied character-for-character. Empty only when something is absent. |
| `related_quote` | The other text it conflicts with (the second number, the heading naming the audience). |
| `description` | What is wrong, concretely. Minimum 120 characters. |
| `explanation` | Why a ViewSonic reviewer flags it: the rule or definition, or the product it collides with, and what goes wrong if it ships. Minimum 150 characters. |
| `rule_source` | A taxonomy category ID or the exact format-checklist rule name. Must exist. |
| `fix` | A concrete rewrite or action. |
| `severity` | MAJOR (accuracy, contradiction, unproven claim, specs, brand, legal, audience, missing element) or MINOR (style, repetition, grammar). |

## What code enforces on every Gemini answer

If any check fails, the exact defects are sent back and the step is redone once (`ask`).

| Step | Rejected when |
|---|---|
| W1 | A sentence id is missing; an atom was not ruled on; a ruling is not "fine" but no card was written |
| W2 | A taxonomy category is missing; a size range exists with specs stated once and ACC-LINEUP has no card; OTHER does not name the acronym / punctuation / url checks |
| W3 | A format rule has no verdict; a picture reads as a different vertical and there is no card; a breach has no card |
| Editor | A candidate is not accounted for or is used twice |
| All | `description` under 120 or `explanation` under 150 characters; `rule_source` is not a real category or rule |

## The reviewing stance (why it finds what Claude finds)

Diagnosis from Gemini's own recorded answers: it SAW every claim it missed and answered "yes, plausible". Asking for an
opinion gets leniency. So the prompt (`STANCE`) and the worksheets force a literal reading:

- An absolute word (free, anywhere, every, no, effortless, seamless) is read literally and put next to every number in the draft.
- A promised outcome with no test, source or figure in the draft is unverified. A spec used to justify an outcome ("with 600 nits ... even in brightly lit rooms") is a claim to verify.
- A comparison names a loser; if ViewSonic sells the loser, the line runs down a ViewSonic product.
- A claim about one line is checked against how the other lines are positioned (OS-Free, slot-in PCs, video walls). W1 has a field for this.
- A connective ("also") must point at something earlier in its block. An opening phrase must describe the subject after the comma.

Guardrails against false alarms: headings and taglines are not sentences; "no extra parts / without X" stating a benefit is
not negative framing; trademark symbols, character limits and glossary terms are code's job; never assert a product fact
that cannot be known, say "verify" and against what.

## Findings that skip the editor

The editor reads text only, so it wrongly deleted these. They go straight to the report:

- W3 cards (seen on the page or in a picture).
- The ACC-LINEUP card (a verify-per-model card asserts nothing).
- Code-made cards.

## Additions that are NOT in the skill

| Addition | Why |
|---|---|
| Transcribe and prove the PDF | Skill scripts pass silently on the broken text layer |
| W1 / W2 / W3 forced worksheets | Gemini waves claims through unless made to rule on each |
| Editor step | Three worksheets report the same point |
| Code check: repeated marketing words | Exact counts; model miscounts |
| Code check: product name written two ways | "COB Series" vs "COB series" was missed by the model |
| Code check: bullet-heading style on sell sheets | Model read the rule and passed it |
| Code check: disclaimer presence, numeric inventory, acronyms as facts | Inputs for the reading steps |
| `COMPANY` card in `pipeline.py` | My own summary of what ViewSonic sells. NOT from the skill. Needs the coworker's correction. |

## Why each earlier gap existed

| Gap vs Claude | Cause | Fix |
|---|---|---|
| 600 nits; bezel-free vs 99% | Asked for an opinion, got "plausible" | Forced literal ruling per atom |
| Stray "also"; "Once exclusive" modifier | Nothing asked about them | Code lists connectives and opening phrases as atoms |
| Bullet-heading rule | Model passed it | Code check on heading structure |
| Hero image (students on an enterprise sheet) | Pictures too small inside the page | Each picture attached separately, enlarged |
| Specs implied for every size | Editor deleted it | Bypasses the editor |
| Weak explanations | No required shape | JSON card with minimum lengths and a real rule source |
| Wrong findings | No guardrails | Guardrails + five allowed drop reasons |
| Strict keep/drop judge (older version) | Deleted real findings | Removed; do not bring back |
| Giving more reference text alone | No improvement | Not the bottleneck |

## Evidence

| Test | Result |
|---|---|
| Claude Opus + skill on the sell sheet (3 runs) | 13, 11, 13 findings; 17 distinct. Files: `out/opus_sellsheet_r1..3.json` |
| This pipeline, Gemini 2.5 Pro, sell sheet (3 separate single runs) | All 17 in each run; 0 invented quotes; 0 failed checks. Files: `out/v2_sellsheet.json`, `out/v2_sellsheet_run.txt` |
| Skill pasted into Gemini (starting point) | About 2 to 5 of 17 |
| Planted-error draft `docs/seeded.txt` | Spot-checked only on this version; one false alarm from the name-capitalisation check |

Grading is done by hand, same point as Claude. Regex matching was tried and gave wrong scores; do not use it.

## Known limits

- Tuned on ONE real file. 17 of 17 may not hold on others. Needs 3 to 4 more drafts with the coworker's Claude reports.
- The real QA Audit workbook was never provided. Steps 3 and 11 are tested only on `docs/QA_Feedback_Audit_FIXTURE.xlsx`, a 14-row stand-in built from examples in the skill's reference files.
- The baseline is my own Opus runs without the workbook, not the coworker's actual report.
- Noise: 2 to 4 strict "prove this" flags per run ("faster installation", "seamless", "replaced in minutes"); 0 to 1 plain wrong.
- The name-capitalisation check is too eager on ordinary phrases.
- Embedded pictures are taken from page 1 only.
- No website yet. The server side must be Python so the skill's scripts run unmodified.
- This folder is not under version control.

---

# Update 2026-12-17: the 17 of 17 was a tuned-file score

The version above scored 17 of 17 on the sell sheet because it was tuned on that sheet. On the first unseen file
(VX2758, 4 short assets) it matched only 7 of Claude's 19. The locked files are kept as `skill_pipeline2_LOCKED_2026-12-16.py`
and `pipeline_LOCKED_2026-12-16.py`. `skill_pipeline2.py` and `pipeline.py` now carry these general fixes:

| Fix | Why |
|---|---|
| Transcript keeps a field's label separate from its text; labelled fields are passed to `format_check` through its own `fields` argument | "Headline 1: text" on one line stopped the character-limit check |
| Code check: brand written with wrong capitals | The skill's trademark script is case-sensitive and cannot see "Viewsonic" |
| "Near glossary term" atoms ("Smarter" on SMART) | Gemini was told glossary terms were code's job |
| Headings, subject lines, ad headlines and CTAs are ruled on for claims | They were exempt, so "The fastest ..." was never judged |
| W4 asset sheet: each asset checked against itself (label vs copy, one product throughout, headline vs CTA, dates vs campaign, names) | Nothing compared the parts of an asset |
| Script "needs judgment" hits are shown to the reading steps | The judging step dropped the date hit |
| Editor: asset-sheet and code cards cannot be dropped; "already checked by code" must match a real code hit | It deleted real findings with that excuse |
| A campaign title above several assets is context, not an asset | It was being checked as an email |
| Any PDF in `docs/` loads; pictures from every page | Only the sell sheet loaded before |

Test set (one run each, graded by hand against Claude Opus + skill; files in `out/v3_*` and `out/opus_*`):

| File | Claude found | Gemini same | Missed |
|---|---|---|---|
| sellsheet (tuned on) | 17 | 17 | 0 |
| vx2758 (fixes were made against it) | 19 | 18 | 1 |
| bts (not tuned on, but same template as vx2758) | 25 | 23 + 1 weaker | 1 |
| gen_a (written by me, planted mistakes, never tuned on) | 32 | 30 | 2 |
| gen_b (written by me, subtle mistakes, never tuned on) | 11 | 8 | 3 |

Known problems: duplicate cards on text files (rule-sheet cards skip the editor), brand-casing check fires on URLs,
"incomplete disclaimer" and "banner names no brand" not caught, invented "missing SKU suffix" findings.
Rule: a score only counts on a file the pipeline was not tuned on.
