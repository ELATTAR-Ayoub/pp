---
name: qa-draft-check
description: Check marketing/content copy drafts (emails, blogs, ads, sell sheets, social posts, landing pages) against ViewSonic's accumulated QA feedback history before Lytho submission. Use this whenever the user pastes or attaches a draft and asks to "check this," "QA this," "run this against past issues," "pre-submission check," or similar — even if they don't name the skill directly. Also use whenever the user asks what issues a draft might have, whether it's likely to get flagged in review, or asks about specific terminology, character limits, trademark symbols, or legal disclaimers for ViewSonic copy. Do not wait for an explicit "use the QA skill" — trigger proactively any time a content draft is shared for review in this project.
---

# QA Draft Check

Checks a piece of marketing copy against three static rule sets (bundled in this skill) plus the live, ever-growing
Audit Log of real historical feedback (kept in this Project's Files). The goal is to catch, before Lytho
submission, what a human reviewer would likely catch — grounded in what reviewers have actually said before, not
generic writing advice.

## When to trigger

Trigger this whenever the user:
- Pastes or attaches a draft (email, blog post, ad copy, sell sheet, social caption, landing page copy) and asks for
  a check, review, or QA pass
- Asks "will this get flagged," "does this look okay," "check this against past issues"
- Asks about a specific term, character limit, trademark rule, or which legal disclaimer to use
- **Pastes or attaches a draft with NO explicit request at all.** A written cue like "check this" won't always be
  there — someone dropping a draft into this project, on its own, is enough of a signal. Treat a bare draft the same
  way you'd treat one with "please check this" attached, and say so briefly when you start ("Running this through
  the QA check...") rather than asking whether they wanted a review.
- Shares a new version (v2, v3...) of something already checked earlier in the conversation

Do NOT wait for the exact phrase "QA check" — a pasted draft is enough on its own, with or without a request
attached.

**One real limitation to be upfront about:** this skill (like any skill) only runs when you're actually invoked in
a conversation. There's no background process watching Dropbox or Project Files for new drafts — if a draft lands
in a shared folder and nobody opens a chat and shares it, nothing happens automatically. "Trigger on file sharing"
means triggering reliably *once the file is in front of you*, not monitoring for new files unprompted. If genuinely
unattended, scheduled checking is wanted, that needs a Claude Cowork scheduled task, which is a separate setup
outside what a skill alone can do.

## Step 1: Identify what you're checking

**First, check whether you're looking at one asset or several.** Real feedback sheets from Lytho almost always
bundle multiple sub-assets in a single document — an email plus a LinkedIn ad plus a social caption, each with a
different channel. If the shared draft has multiple clearly separate sections (different subject lines, different
labeled asset blocks like "Email 1" / "Social Post" / "Web Ad", or visibly different formats stacked in one file),
**treat it as multiple assets, not one.** Running a single channel's Format Checklist rules across a mixed bundle
will misapply rules — e.g. checking Google Ads character limits against email body copy.

For each sub-asset, work out:
- **Channel** (email / blog / ad / social / landing page / sell sheet / banner) — determines which Format Checklist
  rules apply and which Legal Disclaimer variant is relevant
- **Vertical** (Education / Higher Ed / Enterprise / B2C) and, if B2C, **product line** (Gaming / Projector /
  Creatives / General)
- **Product / model family and specific SKU(s)** mentioned, if any

Vertical/product/SKU are usually shared across all sub-assets in one bundle (it's one campaign), so you don't need
to re-identify those per asset — but **channel does need to be tracked per sub-asset**, since that's what changes
which Format Checklist rules and Legal Disclaimer apply.

If any of these aren't stated and aren't obvious from the copy, make a reasonable inference and say so briefly
rather than asking — only ask if genuinely ambiguous (e.g. copy that could plausibly be for two different verticals).

## Step 2: Run all four checks, in this order

**If Step 1 found multiple sub-assets, run steps A–D separately for each one** (historical precedent and
Terminology can often be checked once across the whole bundle since those aren't channel-specific, but Format
Checklist must be run per sub-asset with that asset's own channel). Keep track of which findings belong to which
sub-asset so the report doesn't conflate a Google Ads character-limit violation in the ad with an email that has
nothing to do with character limits.

Three of these four steps have bundled scripts in `scripts/` that do the mechanical part deterministically —
**run them, don't eyeball it.** Character counts and exact-text matches are exactly the kind of thing an LLM can
get subtly wrong (miscounting characters, missing a case-sensitive term); code can't. The fourth step (Taxonomy
patterns) has no script because it requires actual reading comprehension — that one stays with you.

### A. Historical precedent (live data — check this FIRST, it gives context for everything after)
Look in this Project's Files for the QA Audit workbook (typically named `QA_Feedback_Audit_Template.xlsx` or similar
— if you don't see it, ask the user to attach it, don't skip this step silently). Run:

```
python3 scripts/lookup_precedent.py <path-to-workbook> --sku "<SKU or product family from the draft>" \
    --vertical "<vertical>" --channel "<channel>" --campaign "<source campaign name if known>"
```

This returns candidate rows in three tiers — same campaign/version, same SKU or product family, same
vertical+channel — already ordered by relevance. **The script only filters; it doesn't judge relevance or write
your report.** Read each candidate yourself:
- If a candidate is genuinely about the same underlying issue as something in the draft, surface it.
- **Always include the row's `suggested` field** (the actual fix used last time) alongside the `excerpt`/`original` —
  don't just report that an issue was caught before, show how it was resolved.
- If the same underlying issue appears across multiple rounds of the same campaign (flagged in v1, and something
  related reappears in v2), say so explicitly — that's more useful than either instance alone.
- Discard candidates that only superficially match (same vertical+channel tier especially) — that tier is meant to
  surface recurring cross-campaign patterns like BRAND-SELFDEPRECATE, not every row that happens to share a vertical.

### B. Terminology (exact-text — run the script, don't scan by eye)
```
python3 scripts/terminology_scan.py <path-to-draft-text-file>
```
Every hit includes a `needs_judgment` flag. Hits where `needs_judgment: false` (phrase/casing/product-name rules)
are unambiguous — include them as-is. Hits where `needs_judgment: true` (words like "just" or "add" that are only
issues in certain contexts) still need you to read the surrounding context the script returned and decide if it's
a real hit before including it — the script already narrowed these with a context-window filter, but the final call
is still yours.

### C. Format Checklist (mechanical — run the script)
```
python3 scripts/format_check.py <path-to-draft-text-file> <channel>
```
This only checks rules relevant to the channel you pass in. `NEEDS_JUDGMENT` results (currently just the
evergreen-date check) still require you to confirm whether the content is actually evergreen/nurture vs. a
one-time campaign send — the script flags the date, you decide if it's a real risk.

### D. Taxonomy patterns (reading comprehension — no script, this is the judgment layer)
Read `references/taxonomy.md`. Read the draft against all 22 categories. Look for AI-patterned phrasing, missing/
imprecise specs, competitor claims issues, self-deprecation of ViewSonic's own other product lines (the single most
common finding across the historical audit — watch for this specifically), lineup-wide overclaims, audience-scope
mismatches, and the rest of the taxonomy. Running this last means you've already seen the campaign's own history
and the mechanical rules, so you're only applying judgment to what those didn't already catch.

### E. Legal Disclaimer check
Read `references/legal-disclaimers.md`. Based on the identified channel (and whether the copy makes any competitor
comparison), note which disclaimer variant applies. If the draft has no disclaimer at all, flag it as missing and
name the correct variant — but do not write it into the draft. If the user asks you to insert it, that's a
deliberate action they need to explicitly request; don't do it as a side effect of a QA check.

## Step 3: Self-verification pass (mandatory — do this before showing anyone the report)

Before presenting anything, run **two** verification passes — one checks claims against the Audit Log, the other
checks claims against the draft itself. These catch different failure modes and neither substitutes for the other.

**3a. Citations against the Audit Log.** Compile every historical and terminology claim into a small JSON list and run:

```
python3 scripts/verify_citations.py <path-to-workbook> <claims_json_file>
```

Format: `[{"type": "historical", "row_id": 71, "quoted_excerpt": "...", "quoted_suggested": "..."}, {"type":
"terminology", "term": "smart displays", "quoted_rule": "..."}]`

This catches misremembering a row while writing the report — citing the right row number with the wrong content,
or paraphrasing a "fix" into something that was never actually said.

**3b. Claims about the draft text itself.** This is the one that catches the most damaging class of error: saying
something is true of the copy you were just given when it isn't. Compile every specific claim you're about to make
about the draft — a count ("EdTech appears 3 times"), a presence/absence claim ("no ® after ViewSonic"), or a
quoted phrase ("mentions the XG2536") — into a claims list and run:

```
python3 scripts/verify_draft_claims.py <draft_text_file> <claims_json_file>
```

Format: `[{"type": "count", "term": "EdTech", "claimed_count": 3}, {"type": "presence", "term": "\u00ae",
"near_term": "ViewSonic", "window": 15, "claimed": "missing"}, {"type": "quote_exists", "quoted_text": "XG2536"}]`

This step is not optional and does not get skipped for a quick or informal-feeling check. A wrong count, a false
"missing" claim, or a reference to a product that was never in the draft at all are the failure modes most likely
to make someone distrust the whole check, not just that one line, so verify every specific factual claim about the
draft this way before it goes in the report.

**If anything fails either pass, fix or drop that specific claim before presenting.** Do not present a failed
citation or claim "close enough," and do not silently round a FAIL down to a softer wording instead of fixing the
underlying claim. Taxonomy pattern flags (Step D) aren't citations or countable claims in this sense and don't go
through either script — they're your own reading, not an assertion about a specific count or quote.

## Step 4: Output format

**The report is a visual widget, not a markdown wall of text.** A text report buries the two things someone
actually needs fast: where in the copy the issue is, and how urgent it is. Use `visualize:show_widget` (call
`visualize:read_me` with modules `["interactive", "mockup"]` once per conversation before your first call) to
render a card-based report instead. Keep prose out of the widget itself — per the design system, explanatory text
goes in your chat response, not inside the tool output.

**What goes in the chat response (outside the widget):**
- The suggested chat title, on its own line: `Suggested chat title: <Campaign or Product Name>: QA Check`. Base it
  on the campaign/document name if stated or inferable, otherwise product + channel (e.g. "WPD-900 Email Draft: QA
  Check"). This is the practical substitute for Claude not being able to rename a conversation directly.
- One short line noting any assumptions made about vertical/channel/product/audience that weren't explicitly
  stated, so the reader knows what rests on inference.
- If a Legal Disclaimer is missing or a specific variant applies, one line noting which, since that's a channel-level
  note rather than a location-specific finding.
- Nothing else. Do not restate the widget's findings in text below it, that duplicates what's already visible.

**What goes in the widget:**

1. A visually-hidden `<h2 class="sr-only">` summarizing what the report covers, for screen readers.
2. Per asset (one asset = no divider needed; multiple sub-assets = repeat this whole block per asset, separated by
   a thin divider):
   - A small icon + label identifying the asset (e.g. an email icon + "Email 1: Secure Wireless Presentations").
     This is what lets someone scanning tell which of several ads or social posts a finding belongs to. Icon by
     channel: `ti-mail` (email), `ti-ad-2` (ad), `ti-device-mobile` or `ti-message-circle` (social), `ti-article`
     (blog), `ti-browser` (landing page), `ti-file-text` (sell sheet), `ti-photo` (banner).
   - A 3-metric-card row: Confirmed count, Likely count, Weak precedent count.
   - One card per finding, in this order: historical precedent first, then Terminology, then Format Checklist, then
     Taxonomy patterns, each card containing:
     - A severity badge, colored by tier: **Confirmed** (`--bg-danger`/`--text-danger`/`--border-danger`), **Likely**
       (`--bg-warning`/`--text-warning`/`--border-warning`), **Weak precedent** (neutral gray: `--surface-1`/
       `--text-secondary`/`--border`)
     - A category badge, neutral gray regardless of type (Historical precedent / Terminology / Format /
       Pattern), the label itself does the work, no color needed here since severity already carries that
     - A location line with the flagged text shown in context and the specific problem phrase wrapped in `<mark>`
       using the severity color, so the reader can see exactly where and what
     - A one-line fix in `font-weight: 500`
     - A small muted caption line (`--text-muted`, ~12px) with provenance: who originally raised it and which
       campaign, or which mechanical rule applies. This is where "who flagged this and were they a different
       person than today's reviewer" lives, kept to one line rather than a paragraph.

Confidence tier definitions (unchanged from before, just visual now instead of a text label):
- **CONFIRMED** — passed citation verification (historical/terminology), or a Format Checklist script result
- **LIKELY** — a Taxonomy pattern you're reading into the copy yourself, or a `needs_judgment: true` terminology
  hit you decided was real
- **WEAK PRECEDENT** — a same-vertical+channel-only historical match with no same-campaign or same-SKU backing.
  Show this tier even when it's the only thing in that bucket (a gray card with nothing alarming about it is still
  useful context) rather than omitting the tier when it's not the most severe one present.

**Fallback:** if `visualize:show_widget` isn't available in the current environment, fall back to a plain markdown
report grouped the same way (historical, then Terminology, then Format, then Taxonomy), with `[CONFIRMED]` /
`[LIKELY]` / `[WEAK PRECEDENT]` text tags in place of colored badges. Don't block the whole check on a missing tool.
If a section has no hits, omit it rather than writing "None found", keep the report focused on what actually matters.

## Honesty and scope

- **Confidence tiers are not decoration — they change what the reader should do.** A CONFIRMED item is safe to act
  on directly. A LIKELY item is worth a second look before acting. A WEAK PRECEDENT item is context, not a verdict.
  Don't let a report "feel" more certain than the underlying evidence actually is.
- **Never skip either Step 3 verification pass to save time.** A report with a hallucinated citation, or a false
  claim about the draft itself (a wrong count, a false "missing" claim, a phantom product mention), is worse than no
  report — it actively misleads a writer into thinking something is settled when it isn't. If the workbook or the
  draft text isn't available to verify against, say so and downgrade the affected claims to "unverified" rather than
  presenting them with full confidence.
- **Always surface who raised an issue, not just that it was raised.** The point of showing provenance (reviewer
  name, campaign, whether it's corroborated by multiple people) is that today's writer or reviewer may be completely
  unaware of feedback someone else received on a different campaign months ago. Don't assume familiarity just
  because it's in the log.
- If the Audit Log workbook isn't available in the Project's Files when you need it for Step 2A, say so explicitly
  and offer to proceed without historical precedent rather than silently skipping that layer.
- This skill checks against past *caught* issues and mechanical rules. It does not verify current product specs
  against a live product page — if the draft makes a specific technical claim you can't verify either way, note
  that it's unverified rather than assuming it's fine.
- Do not fabricate a "reviewer persona" or invent what a specific role would say — every flag should trace to an
  actual rule, a real historical row, or a specific mechanical constraint.
