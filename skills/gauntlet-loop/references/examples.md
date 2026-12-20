# Gauntlet Loop — Antigravity Examples

Four complete filled prompts demonstrating how the template adapts to greenfield visual UI, technical writing, code + benchmark, and MVP polish / v1 → v2 with brand constraints.

## 1. Greenfield Visual UI Goal

**User goal:** "Landing page for my running brand, athletic, dark and green, has to feel alive."

**Candidate bars offered:**
- A) Nike's current running campaign page (desktop + mobile screenshots).
- B) On Running's homepage (desktop + mobile screenshots).
- C) Gymshark's main product landing page (desktop + mobile screenshots).

**User picks:** A (default cap: 5 rounds per piece).

**Generated prompt:**

```
Build a dark, green, energetic landing page for a running brand aimed at young runners.

The bar is Nike's current running campaign page. Pre-flight capture desktop and mobile viewports first; if blocked, stop and ask for another bar. Before Round 1, build a reproducible screenshot harness.

Split into small judgeable pieces: hero, typography, color, imagery, motion, interaction, and mobile layout. Run coupled pieces sequentially with one owner; parallelize independent pieces in isolated workspaces (share/branch). For each piece, launch a Builder and fresh-context Harsh Critic via invoke_subagent; keep the Critic at least as capable as the Builder (lighter models for capture only). Stage desktop and mobile pairs with ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py so the Critic sees neutral option_A/option_B bundles. Praise is useless. Require a binary A/B pick (no scores) and the single biggest gap; record reveal --gap --update-report for live progress.

On Round 2+, if the bar wins, stage Candidate(N) vs Best_So_Far with --mode regression --round N and promote only on a blind win. Stop on a blind win, after 5 rounds, or after 2 identical gaps, returning the best candidate for human sign-off. Close with an integration gate.
```

## 2. Non-Visual Writing Goal

**User goal:** "A 2000-word explainer on vector databases for smart non-engineers."

**Candidate bars offered:**
- A) Stripe Engineering blog architecture explainer (~2000 words).
- B) Three published Julia Evans posts on complex technical topics.
- C) Wikipedia's vector database article paired with a 5-question comprehension check.

**User picks:** B (user sets cap: 4 rounds per piece).

**Generated prompt:**

```
Build a 2000-word explainer on vector databases for smart non-engineers.

The bar is three published Julia Evans posts. Pre-flight fetch them before drafting; if blocked, stop and ask for another bar. Before Round 1, set up a reproducible word-count and excerpt check.

Split into judgeable pieces: hook, core concepts, diagrams, analogies, and ending. Run coupled pieces sequentially with one owner. For each piece, launch a Writer and fresh-context Harsh Critic via invoke_subagent; keep the Critic at least as capable as the Writer. Strip bylines and stage excerpts with ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py so the Critic sees neutral option_A/option_B markdown files. Praise is useless. Require a binary A/B pick for clarity (no scores) and the single biggest gap; record reveal --gap --update-report for live progress.

On Round 2+, if the bar wins, stage Candidate(N) vs Best_So_Far with --mode regression --round N and promote only on a blind win. Stop on a blind win, after 4 rounds, or after 2 identical gaps, returning the best draft for human sign-off. Close with an integration gate on length (~2000 words), flow, and clarity.
```

## 3. Code + Benchmark Goal

**User goal:** "A fast CLI tool that parses and pretty-prints structured JSON logs."

**Candidate bars offered:**
- A) `jq` on formatted NDJSON output plus throughput and memory benchmark on a 100 MB log file.
- B) `pino-pretty` formatting quality plus latency benchmark on 100k log lines.
- C) `hl` (high-performance log viewer) formatting behavior plus cold-start and throughput benchmark.

**User picks:** B (default cap: 5 rounds per piece).

**Generated prompt:**

```
Build a fast CLI parsing NDJSON logs from stdin or files into readable, color-coded output that handles malformed lines.

The bar is pino-pretty's output quality and throughput on 100k log lines. Pre-flight fetch pino-pretty and baseline numbers first; if blocked, stop and ask for another bar. Before Round 1, build a reproducible 100k-line benchmark harness.

Split into judgeable pieces: CLI flags, formatting, malformed-line handling, and throughput. Run coupled pieces sequentially with one owner; parallelize independent pieces in isolated workspaces (share/branch). For each piece, launch a Builder and fresh-context Harsh Critic via invoke_subagent; keep the Critic at least as capable as the Builder (lighter models for fixtures only). Stage outputs with ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py so the Critic sees neutral option_A/option_B files. Praise is useless. Require a binary A/B pick (no scores) on readability and speed plus the single biggest gap; record reveal --gap --update-report for live progress.

On Round 2+, if the bar wins, stage Candidate(N) vs Best_So_Far with --mode regression --round N and promote only on a blind win. Stop on a blind win matching baseline speed, after 5 rounds, or after 2 identical gaps, then run tests, types, build, and benchmark gate.
```

## 4. MVP Polish / Overdrive Goal (v1 → v2 with Brand Constraints)

**User goal:** "Polish our existing SaaS pricing page (`src/pages/Pricing.tsx`) to feel tighter and convert better, without breaking our brand palette, logo, font, or billing copy."

**Candidate bars offered:**
- A) Linear's live pricing page (desktop + mobile screenshots).
- B) Stripe's live pricing page (desktop + mobile screenshots).
- C) Vercel's live pricing page (desktop + mobile screenshots).

**User picks:** A (user sets cap: 4 rounds per piece).

**Generated prompt:**

```
Polish and upgrade src/pages/Pricing.tsx while preserving our brand palette, logo, font, tiers, and billing copy.

The bar is Linear's live pricing page. Pre-flight capture desktop and mobile viewports first; if blocked, stop and ask for another bar. Before Round 1, build a reproducible screenshot harness.

Split into judgeable pieces: hero and toggle, tier cards, feature matrix, FAQ, and mobile spacing. Run coupled pieces sequentially with one owner; parallelize independent pieces in isolated workspaces (share/branch). For each piece, launch a Builder and fresh-context Harsh Critic via invoke_subagent; keep the Critic at least as capable as the Builder (lighter models for capture only). Stage desktop and mobile pairs with ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py so the Critic sees neutral option_A/option_B bundles. Praise is useless. Require a binary A/B pick (no scores), automatic fail on brand or copy violations, and the single biggest gap; record reveal --gap --update-report for live progress.

On Round 2+, if the bar wins, stage Candidate(N) vs Best_So_Far with --mode regression --round N and promote only on a blind win. Stop on a blind win, after 4 rounds, or after 2 identical gaps, returning the best candidate for human sign-off. Close with an integration gate.
```
