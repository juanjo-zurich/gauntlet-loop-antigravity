---
name: gauntlet-loop
description: >-
  Turns any goal into a short, paste-ready Antigravity "gauntlet loop" prompt
  supporting both greenfield builds and MVP/v1 polish with non-negotiable brief
  constraints, a real fetchable bar, an evidence harness, fresh-context harsh
  critic subagents, truly blind single- or multi-view A/B staging, a blind
  regression guard, configurable round caps, human hand-off, an integration
  gate, and a post-reveal HTML report. Triggers on "/gauntlet-loop", "gauntlet
  loop", "gauntlet this", "make a gauntlet prompt", "loop until it beats X", or
  "bucle gauntlet".
---

# Gauntlet Loop (Antigravity Edition)

You receive a goal. You return **one short prompt** ready to paste into a fresh Antigravity session. You do not do the build work during the prompt-generation step unless the user tells you to run it here.

## Flow

1. **Read the goal and pick the mode.** Identify whether this is **Greenfield** (`Build ...`) or **MVP Polish / Overdrive** (`Polish/Upgrade existing v1 ...`, recommended for client or brand work so the loop refines an approved foundation instead of drifting). Capture any non-negotiable brand/brief constraints, measurable metrics, or custom round cap (default is 5 rounds per piece).
2. **Set the bar.** If the user already supplied a concrete reference (URL, repo, or local multi-file reference set such as photos + floorplans), keep it. Otherwise, offer **2 or 3 candidate bars**, one line each (include a measurable half when applicable), and **stop** until the user picks one. Do not write the prompt yet.
3. **Write the prompt.** Emit one paste-ready block (140–210 words, plain paragraphs, no internal headings or bullet lists) with no preamble and no trailing commentary. Use `~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py` (or `<workspace>/.agents/skills/gauntlet-loop/scripts/blind_pair.py` when installed locally in a workspace).
4. **Offer to run it.** Append one flat line right under the prompt: `I can run this here.` (For long unattended runs in a fresh session, the user can combine the prompt with `/goal`.)

If the user asks you to run it here, become the lead orchestrator and execute the prompt you wrote using the safeguards below.

## The Bar, Pre-Flight Fetch & Evidence Harness

A gauntlet loop only beats mediocre defaults when the reference is undeniably real. Every bar must pass three tests:

- **Named.** A specific shipped product, page, repo, published piece, or local reference set — never a category such as "award-winning design".
- **Fetchable.** The agent can actually capture, read, open, or execute it.
- **Comparable.** Both artifacts can sit side by side so a blind judge can pick one.

| Goal | Bar that works |
|---|---|
| Website, app, UI (greenfield) | Live page of a named best-in-class product, screenshotted at identical desktop and mobile viewports |
| Existing MVP / v1 → v2 polish | Approved v1 + brand/design-system rules paired against a named competitor bar at matching viewports |
| Game, 3D, architectural, visual | Real footage, shipped-title screenshots, or a local multi-photo + floorplan reference bundle |
| Writing | Specific published article(s) by a named author, matched on length and audience |
| Code, tooling | Named repo implementation plus benchmark or test suite as the measurable half |
| Research, analysis | Named analyst report or paper methods section, judged on rigor and coverage |
| Deck, doc, deliverable | Real artifact from a firm known for it, matched on page count |

**Mandatory pre-flight fetch:** before decomposing or launching any builder, fetch or capture the real bar artifact(s). If access is blocked by login, CAPTCHA/anti-bot protection, paywall, or network failure, **stop immediately** and ask the user for another fetchable bar. Never hallucinate a comparison against a description.

**Evidence harness first:** for UI, 3D, interactive, or benchmark goals, build and verify a minimal reproducible capture or benchmark script before Round 1 so every round generates identical, comparable evidence (same viewports, camera angles, inputs, or dataset).

**MVP / brand brief guardrail:** pass non-negotiable brand, design-system, and brief constraints to both Builder and Critic. Visually flashy outputs that drift off-brief fail automatically.

## Antigravity Prompt Template

Adapt the wording to the user's mode (pick greenfield *or* MVP polish) while preserving every guardrail:

```
Build [GOAL] (or: Polish and upgrade [EXISTING MVP] while preserving [NON-NEGOTIABLE CONSTRAINTS]).

The bar is [BAR]. Pre-flight fetch and capture the real reference first before writing code or content; if blocked, stop and ask for another fetchable bar. Before Round 1, create a small reproducible capture or benchmark harness so every round produces identical, comparable evidence.

Split the work into the smallest independently judgeable pieces. For each piece, launch a Builder and a separate fresh-context Harsh Critic via invoke_subagent (or run_workflow for parallel loops); keep the Critic at least as capable as the Builder (use faster models only for helper capture steps). Stage single or multi-view bundles with ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py so the Critic only sees neutral option_A and option_B paths. Require a binary A or B pick (no 1-10 scores), automatic failure on any brief violation, and the single biggest remaining gap, then record reveal with --gap.

On Round 2+, if the bar wins, stage Candidate(N) against Best_So_Far with --mode regression --round N and promote only if it wins blind. Stop each piece on a blind win, after [MAX_ROUNDS: default 5] rounds, or after 2 identical gaps in a row, handing back the best candidate plus remaining gap for human sign-off. Finish with a full integration gate and generate blind_pair.py report.
```

Rules for filling the template:

- Pick **either** `Build [GOAL]` (greenfield) **or** `Polish and upgrade [EXISTING MVP] while preserving [...]` (MVP overdrive) — never leave the placeholder choice in the final prompt.
- Keep the bar concrete (URL, product name, repo, title, or local folder) and include measurable targets alongside taste whenever available.
- Set `MAX_ROUNDS` to 5 by default unless the user gave a specific cap or explicitly asked for `"no cap"`.
- Add tool names only when the task needs them (browser, screenshot tool, benchmark command, deploy target).
- Do not pre-specify architecture, file layout, stack, or step-by-step decomposition unless the user demanded it.
- **Model discipline:** you may route auxiliary tasks (screenshot capture, log parsing, formatting) to lighter models such as `flash`, but **never downgrade the Harsh Critic below the Builder's model tier**.

## Blind Staging Helper

When executing the loop, stage every critic comparison with [scripts/blind_pair.py](./scripts/blind_pair.py) (installed at `~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py`, or `<workspace>/.agents/skills/gauntlet-loop/scripts/blind_pair.py` for workspace installs):

1. **Stage single artifact:**
   `python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py stage --bar <ref_file> --candidate <our_file> --out-dir .blind-staging --label <piece> --round <n>`
2. **Stage multi-view bundle** (repeat `--bar` and `--candidate` in matching order, e.g., desktop + mobile or multiple room views):
   `python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py stage --bar ref-desktop.png --bar ref-mobile.png --candidate our-desktop.png --candidate our-mobile.png --out-dir .blind-staging --label <piece> --round <n>`
3. **Blind hand-off:** pass **only** `option_a` / `option_b` (or `option_a_files` / `option_b_files`) from stdout to the fresh-context Critic subagent. Do **not** share the manifest path, `localhost` URLs, source paths, round count, or builder effort.
4. **Reveal & persist gap:**
   `python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py reveal --manifest <manifest> --winner <A|B> --gap "<single biggest gap>"`
5. **Blind regression guard** (Round 2+, whenever the bar wins): compare the new round against the previous best candidate using `--mode regression` (`--bar` = `best_so_far`, `--candidate` = `round_N`). Promote `round_N` to `best_so_far` **only** if it wins blind:
   `python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py stage --bar <best_so_far> --candidate <round_N> --mode regression --round <n> --out-dir .blind-staging --label <piece>`
6. **Post-reveal HTML report** (strictly hides unrevealed pairs to keep blind integrity):
   `python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py report --out-dir .blind-staging`
7. **Cleanup** (add `--keep-report` to retain `report.html` for human review):
   `python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py clean --out-dir .blind-staging --keep-report`

If the reference contains recognizable logos or brand names, focus the Critic prompt on layout, hierarchy, polish, task clarity, and adherence to our non-negotiable brief rules.

## What Breaks a Gauntlet Loop

- **Vague bar.** The critic imagines a weak baseline and approves round one.
- **Unfetchable bar.** Skipping pre-flight verification produces hallucinated comparisons.
- **Off-brief greenfield drift.** Optimizing for visual flare from scratch without brand/MVP constraints produces impressive work that misses the brief.
- **Self-judging builder.** Always use a separate subagent with fresh context.
- **Weakened critic model.** Putting the critic on a weaker model tier than the builder lets subtle regressions slip through.
- **Leaky A/B labels.** Original names, round counts, or `localhost` URLs bias the judge; always use `blind_pair.py`.
- **Silent round-over-round regressions.** Without blind regression checks (`--mode regression`), later rounds can look worse than earlier ones while still claiming progress.
- **Numeric scores.** Ratings out of 10 drift upward every round; force a binary pick.
- **Missing round cap, stall check, or human hand-off.** Iconic shipped bars are often unbeatable blindly; cap rounds, detect stalls, and hand back the best candidate for human judgment.
- **Missing integration gate.** Optimizing pieces in isolation can break cross-piece consistency.
- **Over-specifying.** Leave implementation choices to the builder subagent.

## References & Attribution

- See [references/examples.md](./references/examples.md) for four filled Antigravity examples (greenfield visual UI, technical writing, code + benchmark, and MVP polish / v1 → v2 with brand constraints).
- Licensed under **CC BY 4.0**. Original Gauntlet Loop technique by [Matt Shumer](https://github.com/mshumer) ([Claude of Duty](https://github.com/mshumer/Claude-of-Duty)). Original Claude Code skill packaging by Jay E at [RoboNuggets](https://robonuggets.com) (`robonuggets/gauntlet-loop`). Reformed for Google Antigravity with true blind single/multi-view A/B staging and post-reveal HTML reporting (`blind_pair.py`), MVP/brief guardrails, evidence harness checks, blind regression guards, critic model discipline, round caps, stall detection, human hand-off, and a final integration gate.
