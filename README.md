# Gauntlet Loop for Google Antigravity

🇬🇧 **English** | [🇪🇸 Leer en Español](README.es.md)

A reformed, Antigravity-native edition of the **Gauntlet Loop** skill. It turns any goal into a short, paste-ready prompt that anchors quality to a real fetchable bar, runs Builder and fresh-context Harsh Critic subagents, enforces **truly blind A/B comparisons** via a zero-dependency staging script, caps rounds automatically, and closes with a full integration gate.

> **Credits:** The Gauntlet Loop technique is by [Matt Shumer](https://github.com/mshumer) ([Claude of Duty](https://github.com/mshumer/Claude-of-Duty)). The original Claude Code skill packaging is by Jay E at [RoboNuggets](https://robonuggets.com) ([`robonuggets/gauntlet-loop`](https://github.com/robonuggets/gauntlet-loop)). Licensed under **CC BY 4.0**.

## What changed for Antigravity

| Feature | Upstream (`robonuggets/gauntlet-loop`) | Antigravity Edition (this repo) |
|---|---|---|
| Orchestration | Claude Code `/loop` + `ultracode` | Native `invoke_subagent` / `run_workflow` (pairs smoothly with `/goal`) |
| Blind A/B judging | Prompt instruction only | [`scripts/blind_pair.py`](skills/gauntlet-loop/scripts/blind_pair.py) copies raw bytes into neutral `option_A` / `option_B` paths with a sealed manifest |
| Reference bar check | Assumed obtainable | Mandatory **pre-flight fetch**; stops if blocked by login/anti-bot/network |
| Loop safety | No round cap by default | Default **5-round cap per piece** + **stall detection** (2 identical gaps in a row) |
| Integration quality | Piece-by-piece only | Mandatory **final integration gate** (types, tests, build, a11y, full visual check) |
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
| `--ref <git-ref>` | Choose branch or tag for remote GitHub install (default: `main`) |
| `--dry-run` | Print planned actions without writing files |
| `--uninstall` | Remove `gauntlet-loop` safely (refuses to delete directories without `SKILL.md`) |

## Usage

In any Antigravity chat:

```text
/gauntlet-loop redesign the pricing page for my SaaS; max 4 rounds per piece
```

1. The agent offers **2–3 concrete, fetchable candidate bars** and waits for your choice.
2. You pick one (e.g., `"B"`).
3. It returns a single compact prompt (120–190 words) ready for a fresh session — or run it in place by saying `"run it here"`.
4. For long unattended loops in a fresh session, combine the generated prompt with `/goal`.

More filled examples live in [`skills/gauntlet-loop/references/examples.md`](skills/gauntlet-loop/references/examples.md).

## `blind_pair.py` CLI

Zero-dependency Python 3.9+ utility that strips original filenames, timestamps, and metadata before the critic inspects either artifact:

```bash
# 1. Stage neutral option_A and option_B files (stdout never leaks roles)
python3 skills/gauntlet-loop/scripts/blind_pair.py stage \
  --bar ref/stripe-pricing.png \
  --candidate out/our-pricing.png \
  --out-dir .blind-staging \
  --label pricing-hero

# 2. After the fresh critic picks A or B, reveal the real winner
python3 skills/gauntlet-loop/scripts/blind_pair.py reveal \
  --manifest .blind-staging/sealed/<pair_id>.json \
  --winner B

# 3. Clean staging artifacts when finished
python3 skills/gauntlet-loop/scripts/blind_pair.py clean \
  --out-dir .blind-staging
```

## Development & Tests

```bash
python3 -m unittest discover -s tests -v
bash -n install.sh && bash -n tests/test_installer.sh && bash tests/test_installer.sh
```

## License & Attribution

Licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE).

- **Original technique:** [Matt Shumer](https://github.com/mshumer) — Gauntlet Loop / [`Claude-of-Duty`](https://github.com/mshumer/Claude-of-Duty).
- **Original skill packaging:** Jay E at [RoboNuggets](https://robonuggets.com) — [`robonuggets/gauntlet-loop`](https://github.com/robonuggets/gauntlet-loop).
- **Modifications in this edition:** Adapted for Google Antigravity (`invoke_subagent`, `run_workflow`, `/goal`), added `scripts/blind_pair.py` for truly blind A/B staging, added mandatory pre-flight bar fetching, default 5-round cap with stall detection, final integration gate, bilingual READMEs, automated tests, and cross-platform `install.sh`.
