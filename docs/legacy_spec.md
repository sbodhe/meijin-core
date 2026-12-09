# Meijin — Legacy Domain Logic Specification

> **Source Corpus Inspected (Read-Only):** All 11 files currently present in `_legacy_ref/` were inspected: `ampli-build-spec.md`, `anthropic.js`, `CLAUDE.md`, `CURRENT_PRODUCT_FEATURES_AND_DESIGN.md`, `DEPLOYMENT.md`, `IDEATE_MODE.md`, `index.ts`, `meijin-current-features-summary.md`, `meijin-product-spec.md`, `README.md`, and `memory/feedback_generation_versions.md`. (`DEPLOYMENT.md` and `README.md` contain infrastructure/template setup only and no domain rules.)
>
> **Architecture Note:** `_legacy_ref/anthropic.js` is a thin client wrapper routing all 6 AI actions (`generate`, `voice_check`, `analyze_format`, `ideate_sharpen`, `ideate_threads`, `ideate_followup`) to the Supabase Edge Function `_legacy_ref/index.ts` (`ANTHROPIC_MODEL = 'claude-sonnet-4-6'`, `FREE_LIMIT = 3`) (`_legacy_ref/anthropic.js` L1–L13, L92–L159; `_legacy_ref/index.ts` L9–L10, L782–L810). Frontend `VoiceDNA` radar-scoring code is not present in `_legacy_ref/` (noted in Section 4.1).

---

## 1. Voice Profiling Heuristics

### 1.1 Voice Profile Schema & Collected Inputs
- **Per-user voice profile storage:** One `voice_profiles` row per user with a `UNIQUE` constraint on `user_id`, updated via upsert with `onConflict: 'user_id'` (`_legacy_ref/meijin-product-spec.md` L210, L280–L291; `_legacy_ref/CLAUDE.md` L44, L161).
- **Author identity fields:**
  - `role`: free-text job title (e.g., `"AI Product Lead"`); prompt fallback is `'senior professional'` (`_legacy_ref/meijin-product-spec.md` L66, L149, L284; `_legacy_ref/ampli-build-spec.md` L130, L429, L690; `_legacy_ref/index.ts` L318).
  - `industry`: sector select (`Tech / Finance / Healthcare / Consulting / Marketing / Education / Other` in Meijin spec; `Tech, Finance, Healthcare, Consulting, Other` in Ampli spec); prompt fallback is `'tech'` (`_legacy_ref/meijin-product-spec.md` L66, L150, L285; `_legacy_ref/ampli-build-spec.md` L129, L430, L690; `_legacy_ref/index.ts` L318).
  - `seniority`: enum `emerging | mid | senior | executive` (UI labels: `Emerging / Mid-level / Senior / Executive`); database and prompt default is `'senior'` (`_legacy_ref/meijin-product-spec.md` L66, L151, L286; `_legacy_ref/ampli-build-spec.md` L125, L434, L694; `_legacy_ref/index.ts` L322).
- **Writing sample fields:**
  - `sample_sentence_1`, `sample_sentence_2`, `sample_sentence_3`: up to 3 optional real writing samples stored per user (`_legacy_ref/meijin-product-spec.md` L67, L153, L210, L288–L290; `_legacy_ref/ampli-build-spec.md` L126–L128; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L71; `_legacy_ref/CLAUDE.md` L161).
  - Onboarding sample prompt copy: `"Paste a sentence or two you've written that sounds like you"` (`_legacy_ref/ampli-build-spec.md` L435). Onboarding collects 1 writing sample in `_legacy_ref/ampli-build-spec.md` L435 and `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L52, or 3 optional writing sample sentences in `_legacy_ref/meijin-product-spec.md` L67; Settings exposes all 3 sample fields (`_legacy_ref/meijin-product-spec.md` L210; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L71).

### 1.2 Writing Sample Injection & VoiceDNA Diagnostic Dimensions
- **Production multi-sample injection (`index.ts`):** All non-empty samples (`sample_sentence_1`, `sample_sentence_2`, `sample_sentence_3`) are filtered and joined with `\n`, falling back to `'Clear, insight-driven, no fluff'` if all three are empty (`_legacy_ref/index.ts` L312–L316). They are injected directly into the system prompt under `Writing samples (emulate this voice and style):` (`_legacy_ref/index.ts` L323–L324; `_legacy_ref/meijin-product-spec.md` L155, L223). *(The earlier Ampli spec template only injected `sample_sentence_1`; `_legacy_ref/ampli-build-spec.md` L695.)*
- **VoiceDNA diagnostic traits (5 radar axes):** Settings and the Workroom voice-check panel render a radar-style `"VoiceDNA"` visualization (Recharts) displaying five named voice traits (`_legacy_ref/meijin-current-features-summary.md` L94–L100; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L72, L150, L548, L563–L569):
  1. `technical density` (`_legacy_ref/meijin-current-features-summary.md` L96)
  2. `directness` (`_legacy_ref/meijin-current-features-summary.md` L97)
  3. `jargon` (`_legacy_ref/meijin-current-features-summary.md` L98)
  4. `tempo` (`_legacy_ref/meijin-current-features-summary.md` L99)
  5. `stance` (`_legacy_ref/meijin-current-features-summary.md` L100)
- **No statistical sample-parsing equations in legacy backend:** Neither `_legacy_ref/index.ts` nor `_legacy_ref/anthropic.js` computes sentence-length statistics, syntax metrics, or numeric `VoiceDNA` axis scores—voice emulation relies on direct prompt injection of raw sample sentences plus a second-pass LLM voice-check call (`_legacy_ref/index.ts` L312–L324, L527–L542).

### 1.3 Tone Taxonomy & Layering Rules
- **Onboarding / Ampli DB schema tone set (4 options):** `analytical` (default), `conversational`, `direct`, `inspirational` (`_legacy_ref/ampli-build-spec.md` L124, L433, L693; `_legacy_ref/meijin-product-spec.md` L67).
- **Production 7-tone prompt table (`TONE_INSTRUCTIONS` in `_legacy_ref/index.ts` L12–L20; summarized in `_legacy_ref/meijin-product-spec.md` L82, L152, L210, L231–L238):**
  - `professional`: `'Write in a polished, authoritative tone. Credible, well-structured, no slang.'` (`_legacy_ref/index.ts` L13; `_legacy_ref/meijin-product-spec.md` L232)
  - `contrarian`: `'Take a bold, counterintuitive stance. Challenge conventional wisdom. Be provocative but grounded in the source material.'` (`_legacy_ref/index.ts` L14; `_legacy_ref/meijin-product-spec.md` L233)
  - `humorous`: `'Use wit, light sarcasm, and playful language. Make it entertaining while keeping the insight intact.'` (`_legacy_ref/index.ts` L15; `_legacy_ref/meijin-product-spec.md` L234)
  - `conversational`: `"Write like you're talking to a smart friend. Casual, warm, direct. Use \"you\" and \"I\" freely."` (`_legacy_ref/index.ts` L16; `_legacy_ref/meijin-product-spec.md` L235)
  - `inspirational`: `'Be energetic and motivating. Use strong verbs, forward-looking language, and leave the reader feeling empowered.'` (`_legacy_ref/index.ts` L17; `_legacy_ref/meijin-product-spec.md` L236)
  - `analytical`: `'Lead with data and logic. Be precise, structured, and evidence-driven. Use clear cause-and-effect reasoning.'` (`_legacy_ref/index.ts` L18; `_legacy_ref/meijin-product-spec.md` L237)
  - `storytelling`: `'Open with a scene or moment. Build narrative arc. Make the insight land through story rather than statement.'` (`_legacy_ref/index.ts` L19; `_legacy_ref/meijin-product-spec.md` L238)
- **Voice Profile + Tone Override layering:**
  - Active generation tone resolves as `tone || voiceProfile?.tone || 'professional'`, while the profile block simultaneously prints `Base tone: ${voiceProfile?.tone || 'analytical'}` (`_legacy_ref/index.ts` L278, L321).
  - System prompt appends `TONE FOR THIS GENERATION: ${activeTone.toUpperCase()}` with the matching `TONE_INSTRUCTIONS` string and enforces `"Apply the TONE FOR THIS GENERATION consistently across all output formats"` (`_legacy_ref/index.ts` L326–L327, L332; `_legacy_ref/meijin-product-spec.md` L82; `_legacy_ref/IDEATE_MODE.md` L232–L245).

### 1.4 Persona, Posture & Post-Generation Voice Quality Check
- **First-person expert persona:** Write in first person as the professional, not as an AI; be specific, opinionated, and human; match the voice profile precisely (`_legacy_ref/index.ts` L330–L331; `_legacy_ref/ampli-build-spec.md` L698–L699, L701; `_legacy_ref/meijin-product-spec.md` L223; `_legacy_ref/IDEATE_MODE.md` L271).
- **Async non-blocking Voice Quality Check (`runVoiceQualityCheck` → `voice_check` / `handleVoiceCheck`):**
  - Invoked post-generation with `{ generatedContent, voiceProfile }` (`_legacy_ref/anthropic.js` L11, L128–L133; `_legacy_ref/index.ts` L527–L542, L789–L791).
  - System instruction: `"You are a voice consistency editor for expert professionals. Rewrite like a domain expert wrote it directly, not an AI assistant. Be specific, direct, and severe about generic AI writing patterns. Do not change meaning, technical accuracy, structure, or tone. Do not summarize or add new content. Return only valid JSON."` (`_legacy_ref/index.ts` L529; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L551–L554).
  - Detection target: `"Identify exactly 2-3 places where the content sounds generic, templated, AI-assisted, or inconsistent with this author's voice"`, or return `{"issues": []}` if no meaningful issues exist (`_legacy_ref/index.ts` L530).
  - Per-revision preservation rules (`_legacy_ref/index.ts` L530):
    - Keep the same meaning, technical accuracy, and overall tone.
    - Keep the same structure unless a local sentence rewrite is required.
    - Do not summarize; do not add new ideas.
    - Make the line read like the author wrote it directly.
    - `"If a sentence is only setup with no payload, cut it entirely"`.
  - Output schema & normalization (`normalizeVoiceCheckIssues`, `maxTokens: 500`): returns `{ issues: [{ outputRef, original, revised, reason }] }`, mapping `outputRef` aliases (`shortPost`, `shortPostDraft`, `longPost`, `hook`, `hookVariations`, `hook_variations`) into `"short_post" | "long_post" | "carousel" | "hooks"` and dropping entries without both `original` and `revised` (`_legacy_ref/index.ts` L183–L209, L530–L537; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L145–L149).
  - UI application: refinements are reflected automatically with a `Refined` badge, revision count, overall match percentage, before-vs.-after radar, and metric shift cards (`_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L141–L154, L545–L549).

### 1.5 Structural, Sentence-Length & Word-Count Heuristics by Format
- **Title rule:** Short descriptive title, `max 8 words` (`_legacy_ref/index.ts` L387, L444; `_legacy_ref/ampli-build-spec.md` L715).
- **Active production platform routing (`index.ts`):** `activePlatform = platform === 'substack_notes' ? 'substack_notes' : 'linkedin'` (`_legacy_ref/index.ts` L279).
- **LinkedIn:**
  - *Short post (Standard):* `150–250 words`, no hashtags, paragraph format, strong opening hook, end with a question or insight (`_legacy_ref/index.ts` L287; `_legacy_ref/meijin-product-spec.md` L170; `_legacy_ref/ampli-build-spec.md` L669). *(Note: UI spec in `_legacy_ref/ampli-build-spec.md` L501 conflicts with `300 chars optimal`—flagged in Section 4.4.)*
  - *Short post (Punchy):* `40–60 words max`; one punchy opening line; `2–3 short sentences` of insight; end with a mic-drop statement or sharp question; no fluff whatsoever (`_legacy_ref/index.ts` L288; `_legacy_ref/meijin-product-spec.md` L83, L170).
  - *Long post:* `400–600 words`; use line breaks generously; `1–2 emojis max`; end with CTA (`_legacy_ref/index.ts` L299; `_legacy_ref/meijin-product-spec.md` L171; `_legacy_ref/ampli-build-spec.md` L506, L670).
  - *Carousel:* default `6` slides (`4–10` in `_legacy_ref/meijin-product-spec.md` L81; `4–8` in `_legacy_ref/ampli-build-spec.md` L513, L665; `slideCount = 6` in `_legacy_ref/index.ts` L269). Slide 1 = bold hook headline (`max 8 words`) + `1 line` subtext; Slides 2 to `N-1` = insight with heading (`max 6 words`) + `2–3 sentence` explanation; Last slide = key takeaway + call to action (`_legacy_ref/index.ts` L300; `_legacy_ref/meijin-product-spec.md` L172; `_legacy_ref/ampli-build-spec.md` L671).
  - *Hooks:* `1–2 punchy sentences` that stop a scroll (UI spec notes `1–3 sentences`); `3 variations` (`_legacy_ref/index.ts` L301, L391–L395, L448–L452; `_legacy_ref/meijin-product-spec.md` L90, L173; `_legacy_ref/ampli-build-spec.md` L520–L521, L672).
  - *Infographic (optional, LinkedIn Source mode only; disabled for Substack Notes and Ideate mode):* JSON `{ title (max 8 words), subtitle (1 sentence), layout, sections[], conclusion (1 sentence) }` (`_legacy_ref/index.ts` L280, L351–L361, L483; `_legacy_ref/CLAUDE.md` L121–L123). Layout selection rules (`_legacy_ref/index.ts` L363–L372; `_legacy_ref/meijin-product-spec.md` L135–L144):
    - `stats`: when source has `3–4` compelling metrics/numbers — always include `2–4 stat sections + 3–5 point sections` (`_legacy_ref/index.ts` L365).
    - `timeline`: historical progression, evolution, or sequential events (`5–7 items with dates`) (`_legacy_ref/index.ts` L366).
    - `process`: how-to, step-by-step, or frameworks (`4–6 numbered steps`) (`_legacy_ref/index.ts` L367).
    - `list`: tips, lessons, or unordered insights (`4–7 points`) (`_legacy_ref/index.ts` L368).
    - `comparison`: before/after, old vs. new, or contrasting approaches (`4–6 pairs`) (`_legacy_ref/index.ts` L369).
    - Section schemas: `stat` = `{type, value, label, description}`; `point` = `{type, number, heading, body}` (`1 sentence` in template L358 vs. `2–3 sentence explanation` in guide L371).
- **Substack Notes (`_legacy_ref/index.ts` L280, L290–L293, L303–L308, L345–L346; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L94, L131, L444, L483, L511, L534):**
  - *Short post (Standard):* `150–300 words`, conversational and thinking-out-loud, no hashtags, no corporate signaling language, no LinkedIn-style CTA, end with a reflective observation or open question (`_legacy_ref/index.ts` L291).
  - *Short post (Punchy):* `80–140 words`, conversational and direct, thinking-out-loud register, no hashtags, no corporate signaling language, one clear observation and a light closing question or implication (`_legacy_ref/index.ts` L292).
  - *Long post:* `500–800 words`, editorial and essay-like, thoughtful but plainspoken, thinking through the point in public, no corporate signaling language, no LinkedIn-style CTA, paragraphs feeling like a strong Substack note expanding into an essay (`_legacy_ref/index.ts` L305).
  - *Carousel:* disabled; prompt enforces `"carousel": []` (`_legacy_ref/index.ts` L306, L345–L346).
  - *Hooks:* `1–2 conversational lines` that feel like a thought worth replying to; `3 variations` (`_legacy_ref/index.ts` L307).
  - *Infographic:* disabled (`_legacy_ref/index.ts` L280).
- **Legacy-Spec-Only Platforms (Instagram & TikTok — present in specs, absent from `_legacy_ref/index.ts`):**
  - *Instagram:* Short post `100–150 words` (Standard) or `30–50 words` (Punchy), `3–5 relevant hashtags` at end, conversational, visual language; Long post `200–300 words`, storytelling, line breaks after `1–2 sentences`; Carousel visual-first, headings `max 5 words`, body `1–2 sentences`, Slide 1 bold question/statement, last slide save/share CTA; Hooks `1 line` opener to tap `"more"`, `3 variations` (`_legacy_ref/meijin-product-spec.md` L175–L179; `_legacy_ref/ampli-build-spec.md` L674–L679).
  - *TikTok:* Short post `80–100 words` (Standard) or `20–35 words` (Punchy), `3–5 hashtags`, energetic, starts with a hook; Long post video script outline `Hook (0–3 sec) → Problem (3–10 sec) → Insight (10–40 sec) → CTA (40–60 sec)`; Carousel photo mode ultra short (`max 4 words` heading, `1 sentence` body, bold statements only); Hooks `"Stop scrolling if..."` / `"Nobody talks about..."`, `3 variations` (`_legacy_ref/meijin-product-spec.md` L181–L185; `_legacy_ref/ampli-build-spec.md` L680–L685).
- **Format Recommendation Heuristic (`analyze_format` / `handleAnalyzeFormat`):**
  - Evaluates source text and picks single best LinkedIn format from `[short-post, long-post, carousel, hook-variations]` (`maxTokens: 150`, returning `{ recommended, reason, confidence: "high" | "medium" }`) using four cues (`_legacy_ref/index.ts` L544–L554; `_legacy_ref/anthropic.js` L12, L135–L139):
    - clear list or steps → `carousel` (L547)
    - strong singular insight → `short-post` (L547)
    - nuanced argument → `long-post` (L547)
    - testable claim → `hook-variations` (L547)
- **Ideate Mode Structural Heuristics (`ideate_threads`, `ideate_sharpen`, `ideate_followup`, `generate` with `mode: 'ideate'`):**
  - *Format selection:* Valid subset of `['short_post', 'long_post', 'carousel', 'hooks']`; defaults to `['short_post', 'hooks']` if none valid (`_legacy_ref/index.ts` L22–L30, L281–L282; `_legacy_ref/IDEATE_MODE.md` L205–L216, L282–L289).
  - *Thread detection (`ideate_threads`):* Returns `null` if brain dump has 1 core idea, or `2–4` `{ label, excerpt }` threads (hard-capped at `.slice(0, 4)`, `max_tokens: 200`); if user selects a thread (`selectedThread`), generation focuses exclusively on that thread (`_legacy_ref/index.ts` L410–L413, L629–L685; `_legacy_ref/anthropic.js` L147–L151).
  - *Sharpening questions (`ideate_sharpen`):* Returns `2–3` brief clarifying questions (hard-capped at `.slice(0, 3)`, `max_tokens: 300`) pulling out concrete publishable detail: (1) specific moment/incident/turning point, (2) named consequence/cost, (3) concrete number/timeline/measurable outcome, (4) recognizable real company/product example, or (5) strongest objection to the take (`_legacy_ref/index.ts` L556–L627; `_legacy_ref/IDEATE_MODE.md` L127–L135, L150–L155).
  - *Follow-up question (`ideate_followup`):* Uses up to 3 first-round Q&A pairs (`.slice(0, 3)`) + optional `selectedThread` to generate **exactly 1** concrete follow-up question (`max_tokens: 150`, plain string) (`_legacy_ref/index.ts` L687–L740; `_legacy_ref/anthropic.js` L153–L159).
  - *Alternate angle exploration:* If `angleExploration.previousAngleFocus` is present, forces a distinct angle or contrasting perspective from the same brain dump without repeating previous framing (`_legacy_ref/index.ts` L399–L403).
  - *Core Ideate posture:* Treat input as raw thinking, isolate the **single strongest publishable idea**, and shape only that idea (`_legacy_ref/index.ts` L335–L338, L415–L418; `_legacy_ref/IDEATE_MODE.md` L54–L60, L264–L271).
- **Token budgets (`_legacy_ref/index.ts`):** `generate` = `4000` (or `5000` with infographic) (L510; `_legacy_ref/meijin-product-spec.md` L227–L229); `repairJsonWithAnthropic` = `3000` (L137); `voice_check` = `500` (L531); `ideate_sharpen` = `300` (L571); `ideate_threads` = `200` (L644); `analyze_format` = `150` (L548); `ideate_followup` = `150` (L717).

---

## 2. Banned Tropes & Phrases

### 2.1 Explicitly Banned Words (Lexicon from `handleVoiceCheck`, `_legacy_ref/index.ts` L530)
- **Bloated verbs:** `"leverage"`, `"utilize"`, `"harness"`, `"facilitate"` (`_legacy_ref/index.ts` L530; category also named in `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L152).
- **Filler nouns:** `"landscape"`, `"ecosystem"`, `"synergy"`, `"underpinnings"` (`_legacy_ref/index.ts` L530).
- **Inflated adjectives:** `"robust"`, `"comprehensive"`, `"innovative"`, `"dynamic"` (`_legacy_ref/index.ts` L530).
- **Empty adverbs:** `"effectively"`, `"efficiently"`, `"seamlessly"` (`_legacy_ref/index.ts` L530).

### 2.2 Punctuation Rules & Post-Processing Sanitizer
- **Zero em dashes in generation prompt:** `"Do not use em dashes anywhere in the writing. Use a period or comma instead."` (`_legacy_ref/index.ts` L333).
- **Em-dash targeting in Voice Check:** Remove `"em dashes in short and long posts, replacing them with a cleaner period or comma"` (`_legacy_ref/index.ts` L530; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L130, L152).
- **Deterministic server-side regex sanitizer (`stripEmDashesFromText` / `sanitizeGeneratedResult`):**
  - Applied to `result.short_post` and `result.long_post` after generation (`_legacy_ref/index.ts` L100–L120, L513).
  - Replaces both em dash (`—`, U+2014) and en dash (`–`, U+2013) plus surrounding whitespace (`/\s*[—–]\s*/g`) with `', '` (`_legacy_ref/index.ts` L104).
  - Runs cleanup passes: `/,\s*,+/g → ', '` (L105), `/\s+,/g → ','` (L106), `/,([.!?])/g → '$1'` (L107), `/\s{2,}/g → ' '` (L108), and `.trim()` (L109).

### 2.3 Banned Structural & Rhetorical Patterns
- **Filler openers and meta-commentary** (`_legacy_ref/index.ts` L334, L530; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L152).
- **Hollow throat-clearing** (`_legacy_ref/index.ts` L530).
- **Filler transitions and signposting** (`_legacy_ref/index.ts` L530; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L152).
- **Contrastive constructions that delay the point** (tagged `"contrastive setup"`) (`_legacy_ref/index.ts` L530).
- **Rule-of-three padding** (`_legacy_ref/index.ts` L530).
- **Synonym cycling that avoids repeating the same technical term consistently** (`_legacy_ref/index.ts` L530; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L152).
- **Setup-only sentences with no payload:** `"If a sentence is only setup with no payload, cut it entirely"` (`_legacy_ref/index.ts` L530).
- **Generic, templated, AI-assistant phrasing:** `"Never sound like generic AI content"`, `"no AI-sounding language"`, `"not like an AI cleaned up their notes"`, `"generic phrasing"` (`_legacy_ref/index.ts` L331, L338, L529–L530; `_legacy_ref/ampli-build-spec.md` L699; `_legacy_ref/meijin-product-spec.md` L223; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L554; `_legacy_ref/IDEATE_MODE.md` L46, L278).

### 2.4 Meta-Text, Persona & Output Wrapper Prohibitions
- **No AI persona:** Must write in first person as the professional, `"not as an AI"` (`_legacy_ref/index.ts` L330, L529; `_legacy_ref/ampli-build-spec.md` L698; `_legacy_ref/meijin-product-spec.md` L223).
- **No disclaimers or meta-commentary:** `"Do NOT add disclaimers or meta-commentary"` (`_legacy_ref/index.ts` L334; `_legacy_ref/ampli-build-spec.md` L702; `_legacy_ref/meijin-product-spec.md` L223).
- **JSON-only output / no preamble or markdown fences:** `"Return ONLY the JSON object, no other text"` (`_legacy_ref/index.ts` L340, L420, L441, L529; `_legacy_ref/ampli-build-spec.md` L703, L712); parser strips ` ```json ` and ` ``` ` fences and extracts the first `{...}` object (`_legacy_ref/index.ts` L32–L98; `_legacy_ref/ampli-build-spec.md` L751–L752).
- **No preamble, markdown, or numbering in Ideate helper actions:** Explicitly forbidden in `ideate_sharpen` (`_legacy_ref/index.ts` L589, L592; `_legacy_ref/IDEATE_MODE.md` L153–L155), `ideate_threads` (`_legacy_ref/index.ts` L645), and `ideate_followup` (`_legacy_ref/index.ts` L718).

### 2.5 Tone-, Platform- & Mode-Specific Prohibitions
- **No slang (Professional tone):** (`_legacy_ref/index.ts` L13; `_legacy_ref/meijin-product-spec.md` L232).
- **No fluff:** Default sample fallback (`_legacy_ref/index.ts` L316; `_legacy_ref/ampli-build-spec.md` L695) and LinkedIn punchy short post (`"No fluff whatsoever"`, `_legacy_ref/index.ts` L288).
- **LinkedIn short post:** `no hashtags` (`_legacy_ref/index.ts` L287; `_legacy_ref/meijin-product-spec.md` L170; `_legacy_ref/ampli-build-spec.md` L669).
- **LinkedIn long post:** `1–2 emojis max` (`_legacy_ref/index.ts` L299; `_legacy_ref/meijin-product-spec.md` L171; `_legacy_ref/ampli-build-spec.md` L670).
- **Substack Notes:**
  - `no hashtags` (short post standard & punchy, `_legacy_ref/index.ts` L291–L292).
  - `no corporate signaling language` (short post standard & punchy, long post, `_legacy_ref/index.ts` L291–L292, L305).
  - `no LinkedIn-style CTA` (short post standard, long post, `_legacy_ref/index.ts` L291, L305).
- **Ideate sharpening question bans (`_legacy_ref/index.ts` L581–L587):**
  - Do NOT ask generic audience questions (`"Who is this for?"`, L582).
  - Do NOT ask framing questions (`"What's the main takeaway?"`, L583).
  - Do NOT ask questions answerable with a single word (L584).
  - Do NOT ask questions that sound like a coaching exercise (L585; `_legacy_ref/IDEATE_MODE.md` L153).
  - Do NOT ask generic questions interchangeable across any brain dump (L587).
- **Ideate generation bans:**
  - Do not summarize the whole brain dump or try to cover every thread (`_legacy_ref/index.ts` L336–L337, L416–L417; `_legacy_ref/IDEATE_MODE.md` L58–L59, L267, L275–L276).
  - Do not repeat `previousAngleFocus` framing during alternate-angle exploration (`_legacy_ref/index.ts` L401).
  - Do not include source grounding or citations (`_legacy_ref/index.ts` L339; `_legacy_ref/IDEATE_MODE.md` L270, L362).

---

## 3. Source Grounding Rules

### 3.1 Core Anti-Hallucination & Factuality Constraints
- **Source-only facts (Source mode):** `"- Use the actual insights from the source material - do not invent facts"` (`_legacy_ref/index.ts` L335; `_legacy_ref/ampli-build-spec.md` L700; `_legacy_ref/meijin-product-spec.md` L223).
- **Mandatory Key Takeaway spine (Source mode):**
  - `"- The key takeaway is mandatory: every format must clearly reinforce the stated takeaway, not drift into adjacent ideas"` (`_legacy_ref/index.ts` L336).
  - `"The key takeaway is the spine of the piece. Build every output around it. Do not bury it, weaken it, or replace it with a broader generic summary."` (`_legacy_ref/index.ts` L439).
  - Fallback when `keyTakeaway` is omitted: `'Use the strongest central takeaway from the source material'` (`_legacy_ref/index.ts` L434).
- **Source-truth positioning:** Product enforces `"zero-hallucination input"` and `"respects source truth"` by starting from real source material rather than blank-page prompting (`_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L18, L322, L346).
- **Grounded contrarianism:** `Contrarian` tone explicitly mandates `"Be provocative but grounded in the source material."` (`_legacy_ref/index.ts` L14; `_legacy_ref/meijin-product-spec.md` L233).
- **Factual preservation during Voice Check:** Voice-check rewriting must not change meaning, technical accuracy, structure, or tone, and must not summarize or add new ideas (`_legacy_ref/index.ts` L529–L530; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L554).
- **Verbatim preservation during Revision Mode:** When `revisionNotes` and `previousOutput` are passed, the prompt appends a `"REVISION MODE - do NOT start from scratch"` block instructing the model to `"Apply ONLY the changes described in the revision instructions. Keep everything else exactly as-is"` and `"keep unchanged parts verbatim"`, including the serialized `previousOutput` JSON (`_legacy_ref/index.ts` L374–L384; `_legacy_ref/meijin-product-spec.md` L98–L101; `_legacy_ref/CLAUDE.md` L107–L110).

### 3.2 Exact Grounding Reference Schema & Enforcement
- **Verbatim source-quote rule (max 40 words):**
  - `"- For each piece of generated content, identify the single most important source passage that grounded it. Quote it exactly as it appears in the source (max 40 words). Return this in the groundings array."` (`_legacy_ref/index.ts` L337).
- **Prompt JSON schema (`groundings[]`, `_legacy_ref/index.ts` L453–L474; UI description in `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L156–L175, L573–L575):**
  - Array of objects with three exact keys:
    1. `outputRef`: `"shortPost"` | `"longPost"` | `"carousel"` | `"hookVariations"` (template includes these 4 entries at L453–L474; `normalizeGroundings` also accepts `"infographic"` at L171 and `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L162–L168 lists all 5 formats).
    2. `sourcePassage`: `"exact quote from source, max 40 words"` (`_legacy_ref/index.ts` L456, L461, L466, L471).
    3. `connection`: `"one sentence explaining how this passage drove the output"` (`_legacy_ref/index.ts` L457, L462, L467, L472).
- **Server-side normalization (`normalizeGroundings`, `_legacy_ref/index.ts` L160–L181, L515–L518):**
  - Normalizes `outputRef` aliases (`shortPost`/`short_post` → `'shortPost'`, `longPost`/`long_post` → `'longPost'`, `carousel` → `'carousel'`, `hookVariations`/`hooks` → `'hookVariations'`, `infographic` → `'infographic'`) (`_legacy_ref/index.ts` L163–L172).
  - Trims `sourcePassage` and `connection` and drops entries missing `outputRef` or `sourcePassage` (`_legacy_ref/index.ts` L175–L180).
- **Mode-conditional grounding rule:**
  - *Source mode:* Grounding references are generated, normalized, and returned in `groundings[]` (`_legacy_ref/index.ts` L337, L453–L474, L517; `_legacy_ref/IDEATE_MODE.md` L348, L352–L356).
  - *Ideate mode:* Prompt forbids grounding/citations (`"- Do not include source grounding or citations in the response."`, `_legacy_ref/index.ts` L339; `_legacy_ref/IDEATE_MODE.md` L270, L362) AND server hard-overrides `groundings: []` (`_legacy_ref/index.ts` L517).

### 3.3 Source Ingestion, Extraction & Persistence Constraints (PDFs, URLs, Notes)
- **Supported source types:** Direct pasted text/notes (PRDs, research docs, tool evaluations, meeting notes, memos), fetched URLs, uploaded PDFs, or combined text + PDF / multiple fetched pages (`_legacy_ref/meijin-product-spec.md` L11, L19, L75; `_legacy_ref/ampli-build-spec.md` L10, L140, L450–L466; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L107–L119, L409–L414).
- **URL ingestion constraints:**
  - *Detection rule:* Only URLs placed **alone on their own line** (`URL_LINE_RE`) are detected for fetching (`_legacy_ref/meijin-product-spec.md` L193; `_legacy_ref/CLAUDE.md` L129; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L115).
  - *Primary extraction (Meijin):* Jina AI reader (`https://r.jina.ai/{url}`), optionally authenticated with `VITE_JINA_API_KEY` (`_legacy_ref/meijin-product-spec.md` L191; `_legacy_ref/CLAUDE.md` L127).
  - *Fallback extraction (Meijin):* AllOrigins CORS proxy + HTML stripping (`_legacy_ref/meijin-product-spec.md` L192; `_legacy_ref/CLAUDE.md` L128; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L116).
  - *Edge Function scraper (Ampli spec):* `scrape-url` using Cheerio removes `nav, footer, script, style, header, aside, .ad, #ad`, extracts `title`/`h1` and first match of `article, main, .content, .post-content, body`, collapses whitespace (`replace(/\s+/g, ' ').trim()`), and truncates at `8,000` characters (`_legacy_ref/ampli-build-spec.md` L948–L974).
  - *Per-URL cap:* `8,000` characters (`_legacy_ref/meijin-product-spec.md` L194; `_legacy_ref/CLAUDE.md` L130; `_legacy_ref/ampli-build-spec.md` L970).
  - *Multi-URL assembly:* Extracted content from fetched pages is assembled into combined source text (`_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L117).
- **PDF ingestion constraints:**
  - Client-side text extraction via `pdfjs-dist` (Meijin) or `pdf-parse` (Ampli spec); text is extracted page by page and concatenated (`_legacy_ref/meijin-product-spec.md` L200–L201; `_legacy_ref/ampli-build-spec.md` L34, L465; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L118–L119).
- **Global source length cap:**
  - Total combined source material (text, URLs, PDFs) is capped at `40,000` characters client-side (`_legacy_ref/meijin-product-spec.md` L75, L194, L202; `_legacy_ref/CLAUDE.md` L130).
- **Ideate note/clarification stitching:**
  - Optional author answers to sharpening questions are appended to the original brain dump as `The author clarified: Q: ... A: ...` (`_legacy_ref/IDEATE_MODE.md` L169–L177, L251); `handleIdeateFollowup` formats up to 3 Q&A pairs as `Q: ...\nA: ...` (`_legacy_ref/index.ts` L693–L702, L721).
  - Persisted in history with `mode`, `source_content` (original ideate input), `selected_formats`, and `sharpening_context` (`_legacy_ref/IDEATE_MODE.md` L318–L324).
- **Non-lossy version & history persistence:**
  - Every generation must auto-save to history and retain previous versions (`v1, v2, v3...`) in local/session state so regeneration never overwrites earlier source-derived versions (`_legacy_ref/memory/feedback_generation_versions.md` L7–L14; `_legacy_ref/meijin-product-spec.md` L93–L96; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L460–L469).

---

## 4. Prompt Gaps & Ambiguities

### 4.1 Remaining Uncopied Frontend Scoring Code
- **`VoiceDNA` radar & match-percentage calculations absent from `_legacy_ref/`:** `_legacy_ref/index.ts` and `_legacy_ref/anthropic.js` contain all 6 backend LLM prompts, but neither computes the 5 `VoiceDNA` radar axis scores (`technical density`, `directness`, `jargon`, `tempo`, `stance`) or the voice-check `"overall match percentage"` / `"metric shift cards"` (`_legacy_ref/meijin-current-features-summary.md` L95–L100; `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L141, L150–L151; `_legacy_ref/index.ts` L527–L542 returns only `{ issues: [...] }`). Those formulas live in uncopied frontend UI code and must be explicitly defined in Python.

### 4.2 Voice Profiling & Voice-Check Gaps
- **Zero deterministic writing-sample analysis:** `index.ts` injects raw `sample_sentence_1/2/3` verbatim into the system prompt (`_legacy_ref/index.ts` L312–L324) with no quantitative extraction of sentence-length mean/variance, paragraph cadence, punctuation rate, contraction/pronoun ratios, or lexical density.
  - *Recommended conversion:* Deterministic Python stylistic feature extractor on writing samples + explicit rubric comparing generated prose against baseline statistical ranges.
- **Contradictory default tone fallbacks inside `index.ts`:** When a user has no `tone` override and no `voiceProfile.tone`, `activeTone` defaults to `'professional'` (`_legacy_ref/index.ts` L278) while `Base tone:` in the same system prompt defaults to `'analytical'` (`_legacy_ref/index.ts` L321)—feeding conflicting tones in one prompt.
  - *Recommended conversion:* Single deterministic default tone resolution in Python prior to prompt assembly.
- **Conflicting tone enums across specs vs. backend:** Onboarding and Ampli SQL `CHECK` define 4 tones (`analytical`, `conversational`, `direct`, `inspirational`) (`_legacy_ref/ampli-build-spec.md` L124, L433; `_legacy_ref/meijin-product-spec.md` L67), whereas `TONE_INSTRUCTIONS` in `_legacy_ref/index.ts` L12–L20 defines 7 tones (`professional`, `contrarian`, `humorous`, `conversational`, `inspirational`, `analytical`, `storytelling`)—dropping `direct` (so a profile saved with `tone = 'direct'` silently falls through `TONE_INSTRUCTIONS[activeTone] || ''` at L327 to an empty instruction string!).
  - *Recommended conversion:* Canonical validated tone enum in Python with a hard error on unknown keys, plus measurable rubric anchors per tone.
- **Unspecified conflict precedence between writing samples and tone override:** `index.ts` passes both `Writing samples (emulate this voice and style)` and `TONE FOR THIS GENERATION` (`_legacy_ref/index.ts` L323–L327, L332) without defining which wins if samples are formal/academic while tone override is `humorous` or `conversational`.
  - *Recommended conversion:* Explicit precedence rubric separating author-locked VoiceDNA traits from tone-modulated register traits.
- **`handleVoiceCheck` hardcodes LinkedIn, excludes `infographic`, and creates a forced-count conflict:**
  - User prompt hardcodes `"Here is the generated LinkedIn content:"` even for `substack_notes` (`_legacy_ref/index.ts` L530).
  - `outputRef` enum omits `"infographic"` (`_legacy_ref/index.ts` L186–L197, L530).
  - Prompt instructs `"Identify exactly 2-3 places"` and later says `"If you find no meaningful issues, return { issues: [] }"` (`_legacy_ref/index.ts` L530), creating ambiguity when 1 genuine issue or >3 issues exist, while `maxTokens: 500` (L531) risks truncating multi-sentence rewrites.
  - *Recommended conversion:* Platform-aware voice-check prompt covering all generated formats (including `infographic`), deterministic Python pre-checks for objective violations before LLM review, and an explicit severity threshold rubric instead of a forced `2-3` issue count.
- **Subjective voice/tone directives:** `"be specific, opinionated, and human"`, `"no fluff"`, `"credible"`, `"energetic"`, `"thoughtful but plainspoken"`, `"thinking-out-loud"`, `"no corporate signaling language"`, and `"no LinkedIn-style CTA"` (`_legacy_ref/index.ts` L13–L19, L288, L291–L292, L305, L331) have no objective pass/fail rules.
  - *Recommended conversion:* Explicit rubric items with concrete examples/anti-examples, plus deterministic Python checks where measurable (e.g., first-person pronoun presence for `"Write in first person"`, `_legacy_ref/index.ts` L330; `"you"`/`"I"` check for `conversational`, L16).

### 4.3 Banned Tropes, Punctuation & Sanitizer Bugs
- **Banned-word list is absent from generation pass, open-ended, and unenforced deterministically:**
  - The 15 explicitly banned words (`leverage`, `utilize`, `harness`, `facilitate`, `landscape`, `ecosystem`, `synergy`, `underpinnings`, `robust`, `comprehensive`, `innovative`, `dynamic`, `effectively`, `efficiently`, `seamlessly`) and structural bans (`contrastive constructions`, `rule-of-three padding`, `hollow throat-clearing`, `signposting`, `synonym cycling`) appear **only** in the async second-pass `handleVoiceCheck` (`_legacy_ref/index.ts` L530; `_legacy_ref/anthropic.js` L11)—never in `buildGenerationPrompts` (`_legacy_ref/index.ts` L318–L340).
  - Using `"such as"` leaves the lexicon open-ended, and capping `handleVoiceCheck` at `2-3 places` allows additional occurrences to pass through unflagged.
  - *Recommended conversion:* Deterministic Python lexicon/regex scanner run across **all** output formats immediately after generation (with closed banned-word/phrase lists and exact counts) + explicit rubric items for structural tropes (`contrastive setups`, `signposting`, `rule-of-three padding`, `synonym cycling`, `hollow throat-clearing`).
- **Incomplete and destructive em-dash sanitizer (`stripEmDashesFromText`, `_legacy_ref/index.ts` L100–L120):**
  - Prompt bans em dashes `"anywhere in the writing"` (`_legacy_ref/index.ts` L333), yet `sanitizeGeneratedResult` (L112–L120) only sanitizes `short_post` and `long_post`—leaving `carousel`, `hooks`, `title`, `infographic`, and `handleVoiceCheck` revisions (`L534–L537`) unsanitized.
  - Replacing `/\s*[—–]\s*/g` blindly with `', '` (`_legacy_ref/index.ts` L104) corrupts numeric/date en-dash ranges (e.g., `2024–2026` → `2024, 2026`, `40–60%` → `40, 60%`) and introduces comma splices instead of choosing period vs. comma grammatically.
  - *Recommended conversion:* Deterministic Python validator that distinguishes em dashes (`—` / `--`) from numeric en-dash ranges (`–`), enforces zero em dashes across **all** output fields (triggering targeted rewrite/failure rather than blind comma substitution), and checks voice-check revisions as well.
- **Unverified invariance during Voice-Check rewrites:** `"Keep the same meaning / technical accuracy / structure / overall tone"` and `"Do not summarize / Do not add new ideas"` (`_legacy_ref/index.ts` L529–L530) have no programmatic guard verifying that numbers, entities, or format bounds survive a rewrite.
  - *Recommended conversion:* Deterministic Python before/after diff guard (verifying numeric/entity preservation and word-count bounds) + semantic-fidelity rubric check.

### 4.4 Platform, Format, Parsing & Ideate Prompt Contradictions
- **Corrupted smart-quote normalization regex (`normalizeJsonString`, `_legacy_ref/index.ts` L79–L80):**
  - Lines 79–80 contain corrupted replacement characters inside the smart-quote regex character classes (`normalizeJsonString`) instead of `\u201C\u201D` / `\u2018\u2019`, failing to normalize curly quotes and forcing fallback to a second LLM call (`repairJsonWithAnthropic`, `_legacy_ref/index.ts` L122–L158, L251–L255).
  - *Recommended conversion:* Deterministic Python Unicode normalization + strict Pydantic/JSON Schema validation (using structured outputs/tool schemas where available).
- **Direct contradiction in `handleIdeateSharpen` system vs. user prompt (`_legacy_ref/index.ts` L582 vs. L592):**
  - System prompt forbids audience questions: `Do NOT ask: Generic audience questions ("Who is this for?")` (L582).
  - User prompt simultaneously instructs: `Generate 2-3 brief clarifying questions that would help sharpen the angle, narrow the audience, or surface the strongest hook.` (L592).
  - *Recommended conversion:* Reconcile into a single non-contradictory prompt + deterministic Python filter rejecting generic/single-word/banned question templates (`"Who is this for?"`, `"What's the main takeaway?"`) and verifying `2 <= len(questions) <= 3` with no markdown/numbering (`_legacy_ref/index.ts` L581–L589, L616–L622).
- **LinkedIn Short Post length contradiction:** Prompt specifies `150–250 words` (Standard) or `40–60 words max` (Punchy) (`_legacy_ref/index.ts` L287–L288; `_legacy_ref/meijin-product-spec.md` L170), conflicting with the Ampli UI note `"Character count (LinkedIn: 300 chars optimal)"` (`_legacy_ref/ampli-build-spec.md` L501).
  - *Recommended conversion:* Single canonical length contract enforced by a deterministic Python word-count validator per platform and length mode.
- **Platform roster drift & inconsistent format IDs across actions:**
  - `index.ts` L279 silently maps every non-`substack_notes` platform to `'linkedin'`, dropping `instagram` and `tiktok` despite their presence in `_legacy_ref/meijin-product-spec.md` L76, L167–L186 and `_legacy_ref/ampli-build-spec.md` L143, L667–L686.
  - `handleAnalyzeFormat` (`_legacy_ref/index.ts` L546–L547) is hardcoded to LinkedIn only and uses hyphenated IDs (`short-post`, `long-post`, `carousel`, `hook-variations`), while `generate` uses snake_case (`short_post`, `long_post`, `carousel`, `hooks`, L22) and `groundings` uses camelCase (`shortPost`, `longPost`, `carousel`, `hookVariations`, L163–L171).
  - *Recommended conversion:* Single canonical platform & format enum in Python shared across all actions.
- **Unenforced quantitative format bounds & internal inconsistencies:**
  - Infographic `point` body is `"Supporting detail sentence"` (1 sentence) in the JSON template (`_legacy_ref/index.ts` L358) vs. `"2-3 sentence explanation"` in `infographicGuide` (`_legacy_ref/index.ts` L371).
  - Carousel slide count range is `4–10` in `_legacy_ref/meijin-product-spec.md` L81 vs. `4–8` in `_legacy_ref/ampli-build-spec.md` L513, with no server-side range check on `slideCount` (`_legacy_ref/index.ts` L269).
  - Hook length is `1–2 sentences` (`_legacy_ref/index.ts` L301) vs. `1–3 sentences` (`_legacy_ref/ampli-build-spec.md` L520).
  - Every numeric constraint in `_legacy_ref/index.ts` L287–L308, L353–L371, L387, L444 (word counts, heading word caps, sentence counts, slide counts, 3 hook variations, `no hashtags`, `1–2 emojis max`, infographic section counts) is prompt-only with zero post-generation enforcement.
  - *Recommended conversion:* Deterministic Python post-generation validator asserting every numeric count, hashtag count, emoji count, and array length.
- **Vague formatting & Revision-mode preservation checks:**
  - `"use line breaks generously"` (`_legacy_ref/index.ts` L299), `"strong opening hook"` (L287), `"mic-drop statement"` (L288), and `"keep unchanged parts verbatim"` in Revision mode (`_legacy_ref/index.ts` L378, L383) have no deterministic verification.
  - *Recommended conversion:* Deterministic Python paragraph-length/line-break-density validator, deterministic diff check confirming unedited fields remain identical in Revision mode, and explicit hook-quality rubric.
- **Weak validation on `ideate_followup` plain-string output:** `handleIdeateFollowup` requires `"exactly 1 follow-up question ... Return only the question as a plain string. No preamble."` (`_legacy_ref/index.ts` L718), but only strips markdown fences (`L734`) without checking for multiple questions, preamble, or empty output.
  - *Recommended conversion:* Deterministic Python validator asserting single-question output with no preamble.

### 4.5 Source Grounding & Ingestion Gaps
- **No programmatic verification of verbatim quotes, 40-word limit, or `connection` presence:**
  - Prompt mandates `"Quote it exactly as it appears in the source (max 40 words)"` (`_legacy_ref/index.ts` L337, L456), yet `normalizeGroundings` (`_legacy_ref/index.ts` L160–L181) never checks whether `sourcePassage` actually exists as a substring in `sourceContent`, never enforces `word_count(sourcePassage) <= 40`, and does not even filter out entries with an empty `connection` (L180 checks only `entry.outputRef && entry.sourcePassage`).
  - *Recommended conversion:* Deterministic Python grounding verifier checking exact/normalized substring match against `sourceContent`, enforcing `<= 40 words`, requiring non-empty 1-sentence `connection`, and cross-checking generated numbers/statistics against the source text.
- **Groundings JSON template mismatches (`substack_notes` and `infographic`):**
  - When `activePlatform === 'substack_notes'`, the prompt JSON template still requests a `"carousel"` grounding entry (`_legacy_ref/index.ts` L464–L468) even though `carousel` is forced to `[]` (`L306, L345–L346`).
  - When `includeInfographicOutput === true`, the prompt JSON template omits an `"infographic"` grounding entry (`_legacy_ref/index.ts` L453–L474), even though `normalizeGroundings` explicitly maps `infographic: 'infographic'` (`L171`) and `_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L168 promises infographic grounding.
  - Grounding maps only 1 quote per whole format (`outputRef`) rather than per factual claim or carousel slide.
  - *Recommended conversion:* Dynamically build required `groundings` targets in Python from active generated formats (omitting `carousel` on Substack Notes, adding `infographic` when enabled) and define per-claim/per-slide addressing syntax.
- **No server-side source length cap, provenance tagging, or inline-URL handling:**
  - The `8,000` chars/URL and `40,000` chars total limits exist only client-side (`_legacy_ref/meijin-product-spec.md` L75, L194, L202; `_legacy_ref/CLAUDE.md` L130); `handleGenerate` (`_legacy_ref/index.ts` L488–L525) performs no source-size validation or truncation telemetry.
  - Concatenating PDF pages (`_legacy_ref/meijin-product-spec.md` L201) and multiple URLs (`_legacy_ref/CURRENT_PRODUCT_FEATURES_AND_DESIGN.md` L117) strips page numbers and source URLs, and `URL_LINE_RE` silently ignores inline URLs (`_legacy_ref/CLAUDE.md` L129).
  - *Recommended conversion:* Deterministic Python source manifest tagging each ingested chunk with `source_id`, `source_type` (`pdf` + page, `url`, `note`), character offsets, truncation flags, and explicit inline-URL handling.
- **Ambiguous fact-invention boundary & `"meaningful content"` threshold in Ideate mode:**
  - Ideate mode strips `"do not invent facts"` from the system prompt (replacing it at `_legacy_ref/index.ts` L335 with the brain-dump instruction) and disables `groundings` (L339, L517), leaving unclear whether the model may fabricate statistics, company names, or customer anecdotes absent from the brain dump + Q&A.
  - `"Once there is meaningful content in the brain dump"` (`_legacy_ref/IDEATE_MODE.md` L120) has no minimum length check in `handleIdeateSharpen`, `handleIdeateThreads`, or `handleIdeateFollowup` (`_legacy_ref/index.ts` L556–L740).
  - *Recommended conversion:* Retain an explicit `"do not invent statistics, named examples, or outcomes not provided by the author"` rule in Ideate mode + deterministic Python numeric/entity hallucination check and minimum brain-dump word-count gate.
