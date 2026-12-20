# Gauntlet Loop for Google Antigravity

🇬🇧 **English** | [🇪🇸 Leer en Español](README.es.md)

A reformed, Antigravity-native edition of the **Gauntlet Loop** skill. It turns any goal into a short, paste-ready prompt that anchors quality to a real fetchable bar, builds an evidence harness before Round 1, coordinates Builder and fresh-context Harsh Critic subagents, enforces **truly blind single- or multi-view A/B comparisons**, guards against silent regressions, caps rounds with clean human hand-off, and closes with a full integration gate plus a self-contained HTML report.

> **Credits:** The Gauntlet Loop technique is by [Matt Shumer](https://github.com/mshumer) ([Claude of Duty](https://github.com/mshumer/Claude-of-Duty)). The original Claude Code skill packaging is by Jay E at [RoboNuggets](https://robonuggets.com) ([`robonuggets/gauntlet-loop`](https://github.com/robonuggets/gauntlet-loop)). Licensed under **CC BY 4.0**.

## What changed for Antigravity

| Feature | Upstream (`robonuggets/gauntlet-loop`) | Antigravity Edition (this repo) |
|---|---|---|
| Orchestration | Claude Code `/loop` + `ultracode` | Native `invoke_subagent` with **sequential single-owner** or **isolated-workspace** rules (pairs with `/goal`) |
| Build modes | Greenfield only | **Greenfield** and **MVP Polish / Overdrive (v1 → v2)** with non-negotiable brand/brief rules |
| Reference bar & harness | Assumed obtainable | Mandatory **pre-flight fetch** + **evidence harness first** for reproducible captures/benchmarks |
| Blind A/B judging | Prompt instruction only | [`scripts/blind_pair.py`](skills/gauntlet-loop/scripts/blind_pair.py) copies raw bytes into neutral single-file or multi-view `option_A` / `option_B` bundles with a sealed manifest |
| Regression protection | None | **Blind Regression Guard** (`--mode regression`) compares `Candidate(N)` vs `Best_So_Far` when the bar wins Round 2+ |
| Critic discipline | Unspecified model tier | Lighter models (`flash`) allowed for capture helpers only; **Critic stays at least as capable as Builder** |
| Loop safety & hand-off | No round cap by default | Default **5-round cap per piece**, **stall detection** (2 identical gaps in a row), and best-so-far human hand-off |
| Visual review & quality | Piece-by-piece only | **Final integration gate** + live-updating post-reveal HTML **`report`** (`reveal --update-report`, `skipped_invalid` tracked, unrevealed hidden) |
| Spec & evals | Manual markdown | **`agentskills.io` 2026** frontmatter + `evals/gauntlet-loop/` (`evals.json`, `trigger_evals.json`, `checks.py`) |
| Packaging & setup | Manual folder copy | Cross-platform idempotent [`install.sh`](install.sh) (macOS Bash 3.2+ & Linux) |

## Installation

### Global install (recommended — available in every project)

```bash
curl -fsSL https://raw.githubusercontent.com/juanjo-zurich/gauntlet-loop-antigravity/main/install.sh | bash
```

Installs to `~/.gemini/config/skills/gauntlet-loop` (override with `ANTIGRAVITY_SKILLS_DIR`).

### Workspace install (single project)

```bash
curl -fsSL https://raw.githubusercontent.com/juanjo-zurich/gauntlet-loop-antigravity/main/install.sh | bash -s -- --workspace .
```

Installs to `<project>/.agents/skills/gauntlet-loop`.

### Clone & install locally

```bash
git clone https://github.com/juanjo-zurich/gauntlet-loop-antigravity.git
cd gauntlet-loop-antigravity
./install.sh
```

### Installer options

| Flag | Description |
|---|---|
| `--global` | Install globally into `~/.gemini/config/skills/gauntlet-loop` (default) |
| `--workspace <path>` | Install into `<path>/.agents/skills/gauntlet-loop` |
| `--dest <path>` | Install into `<path>/gauntlet-loop` |
| `--ref <git-ref>` | Choose branch or tag for remote GitHub install (default: `main`, validated allowlist) |
| `--dry-run` | Print planned actions without writing files |
| `--force` | Allow overwriting an existing non-skill directory or symlink at the target path |
| `--uninstall` | Remove `gauntlet-loop` safely (refuses to delete directories without `SKILL.md`) |

## Usage

In any Antigravity chat:

```text
/gauntlet-loop polish src/pages/Pricing.tsx preserving brand palette and copy; max 4 rounds per piece
```

1. The agent identifies Greenfield vs MVP Polish mode, offers **2–3 concrete, fetchable candidate bars**, and waits for your choice.
2. You pick one (e.g., `"B"`).
3. It returns a single compact prompt (140–210 words) pointing to the installed `blind_pair.py` path — or run it in place by saying `"run it here"`.
4. For long unattended loops in a fresh session, combine the generated prompt with `/goal` (and pass `"no cap"` if you want no round ceiling).

Four filled examples (including MVP Polish v1 → v2) live in [`skills/gauntlet-loop/references/examples.md`](skills/gauntlet-loop/references/examples.md).

## `blind_pair.py` CLI

Zero-dependency Python 3.9+ utility that strips **filesystem** metadata (original filenames, timestamps, and extended attributes — note that embedded file metadata such as EXIF or PDF properties is not stripped) before the critic inspects either artifact, records revealed verdicts (protected against silent overwrite without `--force`), and builds a self-contained side-by-side HTML report reading only frozen snapshots inside `blind/` by default (pass `--allow-live-fallback` to opt in to live sources):

```bash
# 1a. Stage a single artifact pair (stdout never leaks roles or mode)
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py stage \
  --bar ref/stripe-pricing.png \
  --candidate out/our-pricing.png \
  --out-dir .blind-staging \
  --label pricing-hero \
  --round 1

# 1b. Stage a multi-view bundle (repeat --bar and --candidate in matching order)
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py stage \
  --bar ref/desktop.png --bar ref/mobile.png \
  --candidate out/desktop.png --candidate out/mobile.png \
  --out-dir .blind-staging \
  --label pricing-hero \
  --round 1

# 2. After the fresh critic picks A or B, reveal, persist the gap, and refresh report.html live
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py reveal \
  --manifest .blind-staging/sealed/<pair_id>.json \
  --winner B \
  --gap "Primary CTA contrast and card padding rhythm" \
  --update-report

# 3. Blind regression guard (Round 2+ if the bar wins): compare round N vs best so far
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py stage \
  --bar out/best-so-far.png \
  --candidate out/round-2.png \
  --mode regression \
  --round 2 \
  --out-dir .blind-staging \
  --label pricing-hero

# 4. Generate a post-reveal HTML side-by-side report (hides unrevealed pairs)
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py report \
  --out-dir .blind-staging

# 5. Clean staging artifacts (add --keep-report to retain report.html; --force if marker missing)
python3 ~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py clean \
  --out-dir .blind-staging \
  --keep-report
```

## Development & Tests

```bash
python3 -m unittest discover -s tests -v
python3 evals/gauntlet-loop/checks.py
bash -n install.sh && bash -n tests/test_installer.sh && bash tests/test_installer.sh
```

## License & Attribution

Licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE).

- **Original technique:** [Matt Shumer](https://github.com/mshumer) — Gauntlet Loop / [`Claude-of-Duty`](https://github.com/mshumer/Claude-of-Duty).
- **Original skill packaging:** Jay E at [RoboNuggets](https://robonuggets.com) — [`robonuggets/gauntlet-loop`](https://github.com/robonuggets/gauntlet-loop).
- **Modifications in this edition:** Adapted for Google Antigravity (`invoke_subagent`, `/goal`), added greenfield vs MVP polish/brief guardrails, evidence harness checks, critic model discipline, `scripts/blind_pair.py` single/multi-view blind staging with blind regression guard (`--mode regression`) and post-reveal HTML reporting (`report`), round caps with stall detection and human hand-off, final integration gate, bilingual READMEs, automated tests, and cross-platform `install.sh`.
