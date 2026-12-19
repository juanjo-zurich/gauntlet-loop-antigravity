# Gauntlet Loop — Antigravity Examples

Three complete filled prompts demonstrating how the template adapts to visual UI, technical writing, and code + benchmark goals.

## 1. Visual UI Goal

**User goal:** "Landing page for my running brand, athletic, dark and green, has to feel alive."

**Candidate bars offered:**
- A) Nike's current running campaign page (desktop + mobile screenshots).
- B) On Running's homepage (desktop + mobile screenshots).
- C) Gymshark's main product landing page (desktop + mobile screenshots).

**User picks:** A (default cap: 5 rounds per piece).

**Generated prompt:**

```
Build a landing page for a running brand. Athletic, peak performance, dark and green, energetic, aimed at young active runners. It needs to feel alive, responsive, and unmistakable.

The bar is Nike's current running campaign page. Pre-flight capture the real live page at identical desktop and mobile viewports before writing any code. If anti-bot gates, login walls, or network errors block capture, stop and ask for a different bar instead of guessing.

Split this into the smallest pieces that can be built and judged independently: hero, motion, typography, color system, imagery, interaction, and mobile layout. For each piece, launch a Builder and a separate Harsh Critic subagent with fresh context via invoke_subagent (or run_workflow in parallel). Capture our screenshot and stage both images through scripts/blind_pair.py so the critic only sees neutral option_A and option_B PNGs without URLs, paths, or builder history. The critic picks A or B binary (no 1-10 scores), names the single biggest remaining gap, and reveal checks who won.

Loop each piece until ours wins blind, stopping at 5 rounds per piece or if the same biggest gap repeats 2 consecutive rounds. After all pieces pass, run a full integration gate covering build, types, accessibility, responsive layout, and full-page visual review, keeping a live progress summary updated after every round.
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
Write a 2000-word explainer on vector databases for curious readers who are smart but not software engineers.

The bar is Julia Evans' published technical writing. Pre-flight fetch three of her actual published posts before drafting a line, and compare directly against them rather than a summary of her tone. If fetching fails, stop and ask for an accessible substitute bar.

Split this into the smallest independently judgeable pieces: opening hook, core concept explanations, diagrams, analogies, and ending. For each piece, launch a Writer and a separate Harsh Critic subagent with fresh context via invoke_subagent. Strip bylines and stage both excerpts through scripts/blind_pair.py so the critic only inspects neutral option_A and option_B markdown files. The critic picks which excerpt a non-engineer would understand faster (binary A or B, no scores), names the single biggest remaining gap, and reveal tracks whether ours won.

Loop each piece until ours wins blind, capping at 4 rounds per piece or stopping if the exact same gap repeats 2 consecutive rounds. After all pieces pass, run a full integration gate verifying word count (~2000 words), flow, terminology consistency, and overall clarity, updating a live progress summary after every round.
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
Build a fast CLI tool that reads NDJSON structured logs from stdin or files and renders readable, color-coded output with graceful handling of malformed lines.

The bar is pino-pretty's actual output quality and its throughput benchmark on 100k log lines. Pre-flight fetch the real pino-pretty repository and capture sample rendered outputs plus baseline benchmark numbers before writing code. If it cannot be obtained directly, stop and ask for another fetchable bar.

Split this into independently judgeable pieces: CLI ergonomics and flags, line formatting and timestamp/level alignment, malformed-line resilience, and streaming throughput. For each piece, launch a Builder and a separate Harsh Critic subagent with fresh context via invoke_subagent. Capture comparable sample outputs into plain files and stage them through scripts/blind_pair.py so the critic only sees neutral option_A and option_B files. The critic picks A or B binary (no scores) using both readability and the measured benchmark numbers, names the single biggest remaining gap, and reveal tracks the outcome.

Loop each piece until ours wins blind and matches or beats the baseline throughput, stopping at 5 rounds per piece or if the same biggest gap repeats 2 consecutive rounds. After all pieces pass, run a full integration gate covering unit tests, edge cases, type checks, build, and end-to-end CLI benchmark, keeping a live progress summary updated after every round.
```
