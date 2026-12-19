#!/usr/bin/env python3
"""Deterministic agentskills.io 2026 & evals validator for gauntlet-loop."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "gauntlet-loop"
SKILL_MD = SKILL_DIR / "SKILL.md"
BLIND_PAIR = SKILL_DIR / "scripts" / "blind_pair.py"
EXAMPLES_MD = SKILL_DIR / "references" / "examples.md"
EVALS_DIR = Path(__file__).resolve().parent
EVALS_JSON = EVALS_DIR / "evals.json"
TRIGGER_EVALS_JSON = EVALS_DIR / "trigger_evals.json"

_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
_TEMPLATE_BLOCK_RE = re.compile(r"## Antigravity Prompt Template.*?```\n(.*?)\n```", re.DOTALL)


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---\n"):
        raise ValueError("SKILL.md must start with YAML frontmatter '---'")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise ValueError("SKILL.md frontmatter closing '---' not found")
    raw_fm = text[4:end]
    body = text[end + 5 :]

    data: dict[str, Any] = {}
    lines = raw_fm.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if ":" not in line:
            raise ValueError(f"Invalid frontmatter line: {line!r}")
        key, rest = line.split(":", 1)
        key = key.strip()
        val = rest.strip()
        if val in (">-", "|", ">", "|-"):
            folded: list[str] = []
            i += 1
            while i < len(lines) and (lines[i].startswith("  ") or not lines[i].strip()):
                folded.append(lines[i].strip())
                i += 1
            data[key] = " ".join(part for part in folded if part)
            continue
        if val == "":
            nested: dict[str, str] = {}
            i += 1
            while i < len(lines) and lines[i].startswith("  "):
                nline = lines[i].strip()
                if ":" not in nline:
                    raise ValueError(f"Invalid nested frontmatter line: {nline!r}")
                nk, nv = nline.split(":", 1)
                nested[nk.strip()] = nv.strip().strip('"').strip("'")
                i += 1
            data[key] = nested
            continue
        data[key] = val.strip('"').strip("'")
        i += 1
    return data, body


def _check_skill() -> list[str]:
    errors: list[str] = []
    if not SKILL_MD.is_file():
        return [f"Missing {SKILL_MD}"]

    text = SKILL_MD.read_text(encoding="utf-8")
    try:
        fm, body = _parse_frontmatter(text)
    except ValueError as exc:
        return [str(exc)]

    name = fm.get("name")
    if not isinstance(name, str) or not name:
        errors.append("Frontmatter 'name' must be a non-empty string")
    else:
        if len(name) > 64:
            errors.append(f"Frontmatter 'name' exceeds 64 chars ({len(name)})")
        if not _NAME_RE.match(name):
            errors.append(f"Frontmatter 'name' violates agentskills.io pattern: {name!r}")
        if name != SKILL_DIR.name:
            errors.append(f"Frontmatter 'name' ({name!r}) must match dir ({SKILL_DIR.name!r})")

    desc = fm.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errors.append("Frontmatter 'description' must be a non-empty string")
    elif len(desc) > 1024:
        errors.append(f"Frontmatter 'description' exceeds 1024 chars ({len(desc)})")

    license_val = fm.get("license")
    if not isinstance(license_val, str) or not license_val.strip():
        errors.append("Frontmatter 'license' must be present and non-empty")

    compat = fm.get("compatibility")
    if not isinstance(compat, str) or not compat.strip():
        errors.append("Frontmatter 'compatibility' must be present and non-empty")
    elif len(compat) > 500:
        errors.append(f"Frontmatter 'compatibility' exceeds 500 chars ({len(compat)})")

    meta = fm.get("metadata")
    if not isinstance(meta, dict) or not meta:
        errors.append("Frontmatter 'metadata' must be a non-empty mapping")
    else:
        for mk, mv in meta.items():
            if not isinstance(mk, str) or not isinstance(mv, str):
                errors.append(f"Frontmatter metadata[{mk!r}] must map str -> str")

    body_lines = body.splitlines()
    if len(body_lines) >= 500:
        errors.append(f"SKILL.md body should be < 500 lines (got {len(body_lines)})")

    match = _TEMPLATE_BLOCK_RE.search(body)
    if not match:
        errors.append("Could not locate Antigravity Prompt Template code block in SKILL.md")
    else:
        words = match.group(1).split()
        if not (140 <= len(words) <= 220):
            errors.append(f"Prompt template word count out of range 140-220 (got {len(words)})")

    if not BLIND_PAIR.is_file():
        errors.append(f"Missing helper script: {BLIND_PAIR}")
    elif not os.access(BLIND_PAIR, os.X_OK):
        errors.append(f"Helper script is not executable: {BLIND_PAIR}")

    if not EXAMPLES_MD.is_file():
        errors.append(f"Missing references file: {EXAMPLES_MD}")

    return errors


def _check_evals_json() -> list[str]:
    errors: list[str] = []
    if not EVALS_JSON.is_file():
        return [f"Missing {EVALS_JSON}"]
    try:
        payload = json.loads(EVALS_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"Invalid JSON in {EVALS_JSON}: {exc}"]

    if not isinstance(payload, dict) or payload.get("skill") != "gauntlet-loop":
        errors.append("evals.json must be an object with skill == 'gauntlet-loop'")
    evals = payload.get("evals")
    if not isinstance(evals, list) or len(evals) < 3:
        errors.append("evals.json must define at least 3 eval scenarios")
        return errors

    seen_ids: set[int] = set()
    for item in evals:
        if not isinstance(item, dict):
            errors.append("Each eval entry must be an object")
            continue
        eid = item.get("eval_id")
        if not isinstance(eid, int) or eid in seen_ids:
            errors.append(f"Invalid or duplicate eval_id: {eid!r}")
        else:
            seen_ids.add(eid)
        if not isinstance(item.get("eval_name"), str) or not item["eval_name"].strip():
            errors.append(f"eval_id={eid} missing non-empty eval_name")
        if not isinstance(item.get("prompt"), str) or not item["prompt"].strip():
            errors.append(f"eval_id={eid} missing non-empty prompt")
        assertions = item.get("assertions")
        if not isinstance(assertions, list) or not assertions:
            errors.append(f"eval_id={eid} must define non-empty assertions list")
        else:
            for a in assertions:
                if not isinstance(a, dict) or not isinstance(a.get("text"), str) or not a["text"].strip():
                    errors.append(f"eval_id={eid} has invalid assertion entry")
    return errors


def _check_trigger_evals_json() -> list[str]:
    errors: list[str] = []
    if not TRIGGER_EVALS_JSON.is_file():
        return [f"Missing {TRIGGER_EVALS_JSON}"]
    try:
        payload = json.loads(TRIGGER_EVALS_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"Invalid JSON in {TRIGGER_EVALS_JSON}: {exc}"]

    if not isinstance(payload, dict) or payload.get("skill") != "gauntlet-loop":
        errors.append("trigger_evals.json must be an object with skill == 'gauntlet-loop'")
    cases = payload.get("cases")
    if not isinstance(cases, list) or len(cases) < 6:
        errors.append("trigger_evals.json must define at least 6 trigger cases")
        return errors

    pos = 0
    neg = 0
    for c in cases:
        if not isinstance(c, dict):
            errors.append("Each trigger case must be an object")
            continue
        if not isinstance(c.get("id"), str) or not isinstance(c.get("prompt"), str):
            errors.append("Each trigger case requires string 'id' and 'prompt'")
        st = c.get("should_trigger")
        if not isinstance(st, bool):
            errors.append(f"Trigger case {c.get('id')!r} requires boolean 'should_trigger'")
        elif st:
            pos += 1
        else:
            neg += 1
    if pos == 0 or neg == 0:
        errors.append("trigger_evals.json must include both positive and negative trigger cases")
    return errors


def main() -> int:
    errors = _check_skill() + _check_evals_json() + _check_trigger_evals_json()
    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print("PASS: agentskills.io compliance & evals checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
