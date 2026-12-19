---
name: gauntlet-loop
description: >-
  Turns any goal into a short, paste-ready Antigravity "gauntlet loop" prompt
  that sets a real fetchable quality bar, splits work into judgeable pieces,
  runs builder and fresh-context harsh critic subagents with truly blind A/B
  staging, enforces a configurable round cap and stall detection, and finishes
  with an integration gate. Triggers on "/gauntlet-loop", "gauntlet loop",
  "gauntlet this", "make a gauntlet prompt", "loop until it beats X", or
  "bucle gauntlet".
---

# Gauntlet Loop (Antigravity Edition)

You receive a goal. You return **one short prompt** ready to paste into a fresh Antigravity session. You do not do the build work during the prompt-generation step unless the user tells you to run it here.

## Flow

1. **Read the goal.** Note any explicit constraints, measurable metrics, or custom round/budget cap (default cap is 5 rounds per piece).
2. **Set the bar.** If the user already supplied a concrete reference, keep it. Otherwise, offer **2 or 3 candidate bars**, one line each (include a measurable half when applicable), and **stop** until the user picks one. Do not write the prompt yet.
3. **Write the prompt.** Emit one paste-ready block (120–190 words, plain paragraphs, no internal headings or bullet lists) with no preamble and no trailing commentary.
4. **Offer to run it.** Append one flat line right under the prompt: `I can run this here.` (For long unattended runs in a fresh session, the user can combine the prompt with `/goal`.)

If the user asks you to run it here, become the lead orchestrator and execute the prompt you wrote using the safeguards below.

## The Bar & Pre-Flight Fetch Rule

A gauntlet loop only beats mediocre defaults when the reference is undeniably real. Every bar must pass three tests:

- **Named.** A specific shipped product, page, repo, or published piece — never a category such as "award-winning design".
- **Fetchable.** The agent can actually capture, read, open, or execute it.
- **Comparable.** Both artifacts can sit side by side so a blind judge can pick one.

| Goal | Bar that works |
|---|---|
| Website, app, UI | Live page of a named best-in-class product, screenshotted at identical desktop and mobile viewports |
| Game, 3D, visual | Real footage or screenshots from a named shipped title |
| Writing | Specific published article(s) by a named author, matched on length and audience |
| Code, tooling | Named repo implementation plus benchmark or test suite as the measurable half |
| Research, analysis | Named analyst report or paper methods section, judged on rigor and coverage |
| Deck, doc, deliverable | Real artifact from a firm known for it, matched on page count |

**Mandatory pre-flight fetch:** before decomposing or launching any builder, fetch or capture the real bar artifact(s). If access is blocked by login, CAPTCHA/anti-bot protection, paywall, or network failure, **stop immediately** and ask the user for another fetchable bar. Never hallucinate a comparison against a description.

## Antigravity Prompt Template

Adapt the wording to the user's goal while preserving every guardrail:

```
Build [GOAL].

The bar is [BAR]. Pre-flight fetch and capture the real thing first before writing any code or content. If it cannot be obtained directly, stop and ask for a different bar instead of comparing against a description.

Split this into the smallest pieces that can be built and judged on their own. For each piece, launch a Builder and a separate Harsh Critic subagent with fresh context using invoke_subagent (or run_workflow for parallel multi-piece loops). Stage each comparison with scripts/blind_pair.py so the critic only sees neutral option_A and option_B files without original filenames, URLs, or builder effort. The critic picks A or B binary (no 1-10 scores), names the single biggest remaining gap, and then reveal identifies whether ours won.

Loop each piece until ours wins blind, stopping after [MAX_ROUNDS: default 5] rounds per piece or if the exact same biggest gap repeats for 2 consecutive rounds. After all pieces pass, run a full integration gate covering types, tests, build, accessibility, and cohesive review, and keep a live progress summary updated after every round.
```

Rules for filling the template:

- Keep the bar concrete (URL, product name, repo, title) and include measurable targets alongside taste whenever available.
- Set `MAX_ROUNDS` to 5 by default unless the user gave a specific cap or explicitly asked for `"no cap"`.
- Add tool names only when the task needs them (browser, screenshot tool, benchmark command, deploy target).
- Do not pre-specify architecture, file layout, stack, or step-by-step decomposition unless the user demanded it.

## Blind Staging Helper

When executing the loop, stage every critic comparison with [scripts/blind_pair.py](./scripts/blind_pair.py):

1. Stage: `python3 <skill_dir>/scripts/blind_pair.py stage --bar <ref_file> --candidate <our_file> --out-dir .blind-staging --label <piece>`
2. Pass **only** `option_a` and `option_b` from stdout to the fresh-context critic subagent. Do **not** share the manifest path, `localhost` URLs, source paths, or how many rounds the builder ran.
3. Require a strict binary pick (`A` or `B`) plus the **single biggest remaining gap**.
4. Reveal: `python3 <skill_dir>/scripts/blind_pair.py reveal --manifest <manifest> --winner <A|B>`
5. Cleanup when done: `python3 <skill_dir>/scripts/blind_pair.py clean --out-dir .blind-staging`

If the artifact is live HTML/UI, capture screenshots of both sides at identical viewport sizes (desktop and mobile) before staging the PNGs with `blind_pair.py`. If the reference contains recognizable logos or brand names, focus the critic prompt on layout, hierarchy, polish, and task clarity.

## What Breaks a Gauntlet Loop

- **Vague bar.** The critic imagines a weak baseline and approves round one.
- **Unfetchable bar.** Skipping pre-flight verification produces hallucinated comparisons.
- **Self-judging builder.** Always use a separate subagent with fresh context.
- **Leaky A/B labels.** Original names or `localhost` URLs bias the judge; always use `blind_pair.py`.
- **Numeric scores.** Ratings out of 10 drift upward every round; force a binary pick.
- **Missing round cap or stall check.** Open loops burn tokens without converging.
- **Missing integration gate.** Optimizing pieces in isolation can break cross-piece consistency.
- **Over-specifying.** Leave implementation choices to the builder subagent.

## References & Attribution

- See [references/examples.md](./references/examples.md) for three filled Antigravity examples (visual UI, writing, and code + benchmark).
- Licensed under **CC BY 4.0**. Original Gauntlet Loop technique by [Matt Shumer](https://github.com/mshumer) ([Claude of Duty](https://github.com/mshumer/Claude-of-Duty)). Original Claude Code skill packaging by Jay E at [RoboNuggets](https://robonuggets.com) (`robonuggets/gauntlet-loop`). Reformed for Google Antigravity with true blind A/B staging (`blind_pair.py`), native subagent orchestration, pre-flight fetch checks, round caps, stall detection, and a final integration gate.
