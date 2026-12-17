# Issue Taxonomy

Each category is a pattern-level check requiring reading comprehension, not exact-text matching.

## STYLE-AI — AI-patterned / unnatural phrasing
- **Definition:** Copy reads as machine-generated: choppy rhythm, generic transitions, or phrasing a human editor flags as 'not how we'd say it.'
- **Example:** Reviewer note: "avoid usage of these AI-patterned phrases"; "make it sound more natural, rather than quick and choppy."
- **Split Type:** Style/Tone | **Automatable:** High

## TONE-FORMALITY — Copy too formal/stiff for the channel
- **Definition:** Distinct from STYLE-AI: this is about register (formal vs. conversational), not about sounding machine-generated. Grammatically fine, natural-sounding copy can still be flagged as too stiff for the channel.
- **Example:** "Overall, copy is too formal, needs to sound more conversational"; "Needs to be more conversational" flagged on a separate campaign.
- **Split Type:** Style/Tone | **Automatable:** Medium

## STYLE-FILLER — Vague / corporate filler phrases
- **Definition:** Statements that sound like copy but carry no concrete claim or information — cuttable without losing meaning.
- **Example:** "Bringing modern tech into every classroom is always a priority" (cut); "climb the ladder" (corporate); "your monitor matters just as much" (meaningless — just as much as what?).
- **Split Type:** Style/Tone | **Automatable:** High

## ACC-CLAIMS — Competitor / claims accuracy
- **Definition:** Named competitors used where policy requires generic phrasing; claims stated without a verified test or source behind them.
- **Example:** Named competitor replaced with "other brands"; claim flagged because "this was only tested on ViewSonic panels."
- **Split Type:** Accuracy/Completeness | **Automatable:** Medium

## ACC-SPECS — Missing or imprecise technical specs
- **Definition:** Product specs (size, color, SKU) omitted, wrong, or inconsistent with specs stated elsewhere in the same asset.
- **Example:** Missing screen size/color mention; "17.2" flagged since a nearby line says "15.6"; request for full SKU instead of shortened name.
- **Split Type:** Accuracy/Completeness | **Automatable:** Medium

## ACC-MECH — Mechanism / verb precision
- **Definition:** The verb or mechanism described doesn't match what the product actually does — a precision error, not a style one.
- **Example:** "it is not an 'add', it is a swap"; "it's not 100% universal" corrected to "near universal."
- **Split Type:** Accuracy/Completeness | **Automatable:** Low-Medium

## PROC-CONSIST — Cross-format / channel consistency
- **Definition:** Copy doesn't match its counterpart on another channel/banner, or a stakeholder's intended direction was misread across assets.
- **Example:** Request to match banner copy exactly across channels; instance of misreading a stakeholder's intended direction.
- **Split Type:** Process/Consistency | **Automatable:** Medium

## OTHER — Other / uncategorized / subjective
- **Definition:** Positioning, taste, or judgment-call feedback that doesn't fit a pattern above. Expected — not every issue is rule-catchable.
- **Example:** e.g. a reroute on tone/positioning that's stakeholder-preference, not a repeatable rule.
- **Split Type:** Subjective/Other | **Automatable:** Low

## ACC-SCOPE — Claim understates actual product scope/compatibility
- **Definition:** Copy names one narrow device/platform/use-case when the product actually supports a broader range — makes the product look more limited than it is.
- **Example:** Ending on a named console ("and PS5") when any USB-C device works; singling out "Mac setups" when Thunderbolt/USB-C supports any platform.
- **Split Type:** Accuracy/Completeness | **Automatable:** Medium

## ACC-LINEUP — Feature claimed lineup-wide when it's SKU-specific
- **Definition:** Copy describes a feature as true of "the lineup" or implies universality, but the feature is only on select SKUs — creates a claim that doesn't hold for every product it's attached to.
- **Example:** "Here's what you can expect from the lineup" when not all monitors share the listed specs; "up to 99% DCI-P3" implied lineup-wide when it's select-model only.
- **Split Type:** Accuracy/Completeness | **Automatable:** Medium

## ACC-CONTRA — Internal self-contradiction within or across own claims
- **Definition:** Copy contradicts itself — either within the same asset, or against a claim made elsewhere in the ecosystem (e.g. about a different ViewSonic product).
- **Example:** "Any time of day" immediately followed by "in a dimmed room"; claiming a competing feature is absent from Product B when Product B actually has it via a setting.
- **Split Type:** Accuracy/Completeness | **Automatable:** Medium

## TONE-VERTICAL — Copy reads like the wrong vertical/product line
- **Definition:** Tone or framing matches a different vertical's voice (e.g. creator/ColorPro tone showing up in Gaming copy) rather than the vertical it's actually for.
- **Example:** Gaming social copy flagged as reading more like ColorPro/landscape content than gaming.
- **Split Type:** Style/Tone | **Automatable:** Low-Medium

## BRAND-SELFDEPRECATE — Copy inadvertently disparages ViewSonic's own other product lines
- **Definition:** Praising one product's feature in a way that implies ViewSonic's other own products lack it or are worse — the most frequent single pattern found in this audit.
- **Example:** "Shouldn't" implying non-G3 models are worse; "aren't just screens, they're computers" implying CDE/IFP/LED lines (which do have an OS) are a security risk; framing dual-monitor setups negatively when ViewSonic still sells dual-monitor solutions.
- **Split Type:** Accuracy/Completeness | **Automatable:** Medium

## FMT-MISSING — Required asset-format element missing
- **Definition:** A structural element the channel/format requires is absent — not a content accuracy issue, a completeness-of-format issue.
- **Example:** "All emails need a preview line" flagged 3x on one file; missing subject line context.
- **Split Type:** Process/Consistency | **Automatable:** High

## FMT-CHARLIMIT — Platform character-limit violation
- **Definition:** Copy exceeds a hard platform constraint (e.g. Google Ads headline/description limits) and will be rejected or truncated by the platform itself.
- **Example:** "CDEG3 OS-Free Commercial Display" flagged at 32 characters against Google's 30-character headline max.
- **Split Type:** Process/Consistency | **Automatable:** High

## LEGAL-TM — Missing trademark/registered symbol
- **Definition:** A ViewSonic product or brand name is missing its required ®/™ marking.
- **Example:** "Insert (R)" flagged after ViewSonic, ViewBoard, and other brand mentions across nearly every file in this audit.
- **Split Type:** Process/Consistency | **Automatable:** High

## LEGAL-IPCHECK — Unverified use of potentially copyrighted/trademarked phrase
- **Definition:** Copy borrows a phrase, reference, or slogan that may belong to a third party and needs an explicit check before use.
- **Example:** Reviewer confirmed a gaming-culture phrase wasn't copyrighted by Blizzard before approving its use.
- **Split Type:** Process/Consistency | **Automatable:** Low-Medium

## BRAND-CONFUSE — Word choice risks confusion with a competitor's brand name
- **Definition:** An ordinary English word coincides with a competitor's trademarked brand name, creating unintended association.
- **Example:** "Smart" avoided due to association with the brand "SMART"; "smart displays/Smart TVs" flagged twice as a term to avoid across two separate campaigns.
- **Split Type:** Process/Consistency | **Automatable:** Medium

## STRAT-PRIORITY — Copy undercuts a higher-priority sales objective
- **Definition:** Copy is factually fine but works against the actual business priority — e.g. promoting a cheaper alternative over the product the team actually wants to sell more of.
- **Example:** "We are not trying to convince them buying a OPS slot-in PC is better... I actually would prefer the school district to buy new panel."
- **Split Type:** Subjective/Other | **Automatable:** Low

## AUD-SCOPE — Content built for the wrong audience/use-case scope
- **Definition:** Copy targets a different audience, environment, or use-case than what was intended — a scope mismatch distinct from tone (this is about who/what it's for, not how it sounds).
- **Example:** Copy written for "hybrid workspaces" when the brief specified personal workspaces generally; "training rooms" written for higher-ed when the asset was meant for business environments.
- **Split Type:** Subjective/Other | **Automatable:** Low-Medium

## TONE-NEGFRAME — Negative/problem-first framing flagged in favor of positive framing
- **Definition:** Copy or imagery leads with a negative, problem, or mistake framing when house style prefers positive, solution-oriented framing.
- **Example:** "See 5 mistakes" changed to "Avoid 5 mistakes"; an image of an installer looking stressed flagged as "too negative," preferring a problem-solving visual instead.
- **Split Type:** Style/Tone | **Automatable:** Medium

## TIME-STALE — Date or deadline reference likely to go stale before or after publish
- **Definition:** Evergreen or reused content references a specific date, session, or deadline that will have passed by the time the asset actually runs.
- **Example:** A nurture email listing a July training session flagged because the send date would already be past that session.
- **Split Type:** Process/Consistency | **Automatable:** High
