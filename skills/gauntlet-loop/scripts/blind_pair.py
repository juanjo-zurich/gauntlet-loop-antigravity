#!/usr/bin/env python3
"""Zero-dependency blind A/B staging tool for gauntlet-loop critic evaluations.

Subcommands:
  stage  --bar <file> --candidate <file> --out-dir <dir> [--label <name>] [--seed <int>]
  reveal --manifest <file> --winner <A|B>
  clean  --out-dir <dir>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import secrets
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, NoReturn, TypedDict

SlotKey = Literal["A", "B"]
RoleKey = Literal["bar", "candidate"]

_SAFE_LABEL_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_VALID_SLOTS: tuple[SlotKey, SlotKey] = ("A", "B")
_VALID_ROLES: frozenset[str] = frozenset({"bar", "candidate"})


class SlotEntry(TypedDict):
    role: RoleKey
    source: str
    blind_path: str


class Manifest(TypedDict):
    pair_id: str
    piece: str
    created_at: str
    slots: dict[SlotKey, SlotEntry]


def _fail(message: str, code: int = 2) -> NoReturn:
    print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
    raise SystemExit(code)


def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _sanitize_label(raw_label: str) -> str:
    cleaned = _SAFE_LABEL_RE.sub("-", raw_label.strip()).strip("-_")
    return cleaned or "piece"


def _validate_regular_file(path_str: str, flag_name: str) -> Path:
    path = Path(path_str).expanduser().resolve()
    if not path.exists():
        _fail(f"{flag_name} does not exist: {path}")
    if not path.is_file():
        _fail(f"{flag_name} is not a regular file: {path}")
    return path


def _make_pair_id(label: str, seed: int | None) -> str:
    if seed is None:
        suffix = secrets.token_hex(4)
    else:
        digest = hashlib.sha256(f"{label}:{seed}".encode("utf-8")).hexdigest()
        suffix = digest[:8]
    return f"{label}-{suffix}"


def _cmd_stage(args: argparse.Namespace) -> None:
    bar_path = _validate_regular_file(args.bar, "--bar")
    candidate_path = _validate_regular_file(args.candidate, "--candidate")
    out_dir = Path(args.out_dir).expanduser().resolve()
    piece = _sanitize_label(args.label)
    seed: int | None = args.seed

    pair_id = _make_pair_id(piece, seed)
    rng: random.Random = random.Random(seed) if seed is not None else secrets.SystemRandom()
    candidate_is_a: bool = rng.randrange(2) == 0

    blind_dir = out_dir / "blind" / pair_id
    sealed_dir = out_dir / "sealed"
    try:
        blind_dir.mkdir(parents=True, exist_ok=True)
        sealed_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _fail(f"Failed to create staging directories under {out_dir}: {exc}")

    mapping: dict[SlotKey, tuple[RoleKey, Path]]
    if candidate_is_a:
        mapping = {
            "A": ("candidate", candidate_path),
            "B": ("bar", bar_path),
        }
    else:
        mapping = {
            "A": ("bar", bar_path),
            "B": ("candidate", candidate_path),
        }

    slots: dict[SlotKey, SlotEntry] = {}
    for slot in _VALID_SLOTS:
        role, src = mapping[slot]
        ext = src.suffix.lower()
        dest = blind_dir / f"option_{slot}{ext}"
        try:
            # copyfile transfers raw bytes only, stripping original filename/timestamps/xattrs.
            shutil.copyfile(src, dest)
        except OSError as exc:
            _fail(f"Failed to copy {src} to {dest}: {exc}")
        slots[slot] = {
            "role": role,
            "source": str(src),
            "blind_path": str(dest),
        }

    manifest: Manifest = {
        "pair_id": pair_id,
        "piece": piece,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "slots": slots,
    }
    manifest_path = sealed_dir / f"{pair_id}.json"
    try:
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        _fail(f"Failed to write manifest {manifest_path}: {exc}")

    # Critic-safe payload: intentionally omits role assignment.
    _emit(
        {
            "pair_id": pair_id,
            "piece": piece,
            "option_a": slots["A"]["blind_path"],
            "option_b": slots["B"]["blind_path"],
            "manifest": str(manifest_path),
        }
    )


def _validate_manifest(data: Any, manifest_path: Path) -> Manifest:
    if not isinstance(data, dict):
        _fail(f"Invalid manifest format (expected JSON object): {manifest_path}")

    for key in ("pair_id", "piece", "created_at", "slots"):
        if key not in data:
            _fail(f"Manifest missing required key '{key}': {manifest_path}")

    slots = data["slots"]
    if not isinstance(slots, dict):
        _fail(f"Manifest 'slots' must be an object: {manifest_path}")

    for slot in _VALID_SLOTS:
        entry = slots.get(slot)
        if not isinstance(entry, dict):
            _fail(f"Manifest missing slot '{slot}': {manifest_path}")
        if entry.get("role") not in _VALID_ROLES:
            _fail(f"Manifest slot '{slot}' has invalid role: {manifest_path}")
        if not isinstance(entry.get("source"), str) or not isinstance(entry.get("blind_path"), str):
            _fail(f"Manifest slot '{slot}' missing path fields: {manifest_path}")

    if slots["A"]["role"] == slots["B"]["role"]:
        _fail(f"Manifest slots A and B must have distinct roles: {manifest_path}")

    return data  # type: ignore[return-value]


def _cmd_reveal(args: argparse.Namespace) -> None:
    manifest_path = _validate_regular_file(args.manifest, "--manifest")
    winner_raw = args.winner.strip().upper()
    if winner_raw not in _VALID_SLOTS:
        _fail(f"Invalid --winner '{args.winner}': expected 'A' or 'B'")
    winner_slot: SlotKey = "A" if winner_raw == "A" else "B"
    loser_slot: SlotKey = "B" if winner_slot == "A" else "A"

    try:
        raw_text = manifest_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, json.JSONDecodeError) as exc:
        _fail(f"Failed to read manifest {manifest_path}: {exc}")

    manifest = _validate_manifest(data, manifest_path)
    winner_entry = manifest["slots"][winner_slot]
    loser_entry = manifest["slots"][loser_slot]

    _emit(
        {
            "pair_id": manifest["pair_id"],
            "piece": manifest["piece"],
            "winner_slot": winner_slot,
            "winner_role": winner_entry["role"],
            "candidate_won": winner_entry["role"] == "candidate",
            "winner_source": winner_entry["source"],
            "loser_source": loser_entry["source"],
        }
    )


def _cmd_clean(args: argparse.Namespace) -> None:
    out_dir = Path(args.out_dir).expanduser().resolve()
    cleaned: list[str] = []
    for subdir_name in ("blind", "sealed"):
        target = out_dir / subdir_name
        if target.exists():
            try:
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            except OSError as exc:
                _fail(f"Failed to clean {target}: {exc}")
            cleaned.append(str(target))
    _emit({"cleaned": cleaned})


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="blind_pair.py",
        description="Stage and reveal truly blind A/B pairs for gauntlet-loop critic evaluations.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    stage_parser = subparsers.add_parser(
        "stage",
        help="Randomize and copy bar/candidate files into neutral option_A/option_B paths.",
    )
    stage_parser.add_argument("--bar", required=True, help="Path to the reference bar file.")
    stage_parser.add_argument("--candidate", required=True, help="Path to the candidate output file.")
    stage_parser.add_argument("--out-dir", required=True, help="Directory holding blind/ and sealed/ subdirs.")
    stage_parser.add_argument("--label", default="piece", help="Optional piece label (sanitized).")
    stage_parser.add_argument("--seed", type=int, default=None, help="Optional integer seed for deterministic tests.")
    stage_parser.set_defaults(func=_cmd_stage)

    reveal_parser = subparsers.add_parser(
        "reveal",
        help="Reveal whether winning slot A or B was the candidate or the bar.",
    )
    reveal_parser.add_argument("--manifest", required=True, help="Path to sealed manifest JSON.")
    reveal_parser.add_argument("--winner", required=True, help="Critic's chosen slot: A or B.")
    reveal_parser.set_defaults(func=_cmd_reveal)

    clean_parser = subparsers.add_parser(
        "clean",
        help="Remove blind/ and sealed/ staging directories under --out-dir.",
    )
    clean_parser.add_argument("--out-dir", required=True, help="Staging root directory to clean.")
    clean_parser.set_defaults(func=_cmd_clean)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
