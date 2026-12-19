#!/usr/bin/env python3
"""Zero-dependency blind A/B staging and reporting tool for gauntlet-loop.

Subcommands:
  stage   --bar <file> [--bar <file>...] --candidate <file> [--candidate <file>...]
          --out-dir <dir> [--label <name>] [--mode vs-bar|regression]
          [--round <int>] [--seed <int>]
  reveal  --manifest <file> --winner <A|B> [--gap <text>] [--notes <text>]
  report  --out-dir <dir> [--output <file>] [--title <text>]
  clean   --out-dir <dir> [--keep-report]
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import os
import random
import re
import secrets
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, NoReturn, TypedDict

SlotKey = Literal["A", "B"]
RoleKey = Literal["bar", "candidate"]
ModeKey = Literal["vs-bar", "regression"]

_SAFE_LABEL_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_VALID_SLOTS: tuple[SlotKey, SlotKey] = ("A", "B")
_VALID_ROLES: frozenset[str] = frozenset({"bar", "candidate"})
_VALID_MODES: frozenset[str] = frozenset({"vs-bar", "regression"})
_MAX_NOTE_CHARS = 1000
_MAX_IMAGE_BYTES = 5 * 1024 * 1024
_MAX_TEXT_CHARS = 4000
_MAX_TEXT_READ_BYTES = _MAX_TEXT_CHARS * 4 + 256

_IMAGE_MIME_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}

_TEXT_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".md",
        ".txt",
        ".json",
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".html",
        ".css",
        ".yml",
        ".yaml",
        ".toml",
        ".log",
        ".csv",
        ".sh",
    }
)


class SlotEntry(TypedDict, total=False):
    role: RoleKey
    source: str
    blind_path: str
    sources: list[str]
    blind_paths: list[str]


class RevealRecord(TypedDict):
    winner_slot: SlotKey
    winner_role: RoleKey
    candidate_won: bool
    gap: str
    notes: str
    revealed_at: str


class Manifest(TypedDict, total=False):
    pair_id: str
    piece: str
    created_at: str
    mode: ModeKey
    round: int | None
    artifact_count: int
    slots: dict[SlotKey, SlotEntry]
    reveal: RevealRecord | None


def _fail(message: str, code: int = 2) -> NoReturn:
    print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
    raise SystemExit(code)


def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _sanitize_label(raw_label: str) -> str:
    cleaned = _SAFE_LABEL_RE.sub("-", raw_label.strip()).strip("-_")
    return cleaned or "piece"


def _sanitize_text(raw: str, limit: int = _MAX_NOTE_CHARS) -> str:
    cleaned = raw.strip()
    if len(cleaned) > limit:
        return cleaned[: max(0, limit - 1)].rstrip() + "…"
    return cleaned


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


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.tmp.",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    except OSError as exc:
        _fail(f"Failed to write file {path}: {exc}")
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _cmd_stage(args: argparse.Namespace) -> None:
    bar_raw_list: list[str] = args.bar
    cand_raw_list: list[str] = args.candidate

    if len(bar_raw_list) < 1 or len(cand_raw_list) < 1:
        _fail("At least one --bar and one --candidate file are required.")
    if len(bar_raw_list) != len(cand_raw_list):
        _fail(
            f"Mismatched artifact counts: got {len(bar_raw_list)} --bar file(s) "
            f"and {len(cand_raw_list)} --candidate file(s)."
        )

    bar_files = [_validate_regular_file(p, "--bar") for p in bar_raw_list]
    cand_files = [_validate_regular_file(p, "--candidate") for p in cand_raw_list]
    artifact_count = len(bar_files)

    mode_raw: str = args.mode
    if mode_raw not in _VALID_MODES:
        _fail(f"Invalid --mode '{mode_raw}': expected 'vs-bar' or 'regression'")
    mode: ModeKey = "regression" if mode_raw == "regression" else "vs-bar"

    round_num: int | None = args.round
    if round_num is not None and round_num < 1:
        _fail(f"Invalid --round '{round_num}': must be >= 1")

    out_dir = Path(args.out_dir).expanduser().resolve()
    piece = _sanitize_label(args.label)
    seed: int | None = args.seed

    pair_id = _make_pair_id(piece, seed)
    rng: random.Random = random.Random(seed) if seed is not None else secrets.SystemRandom()
    candidate_is_a: bool = rng.randrange(2) == 0

    blind_dir = out_dir / "blind" / pair_id
    sealed_dir = out_dir / "sealed"
    try:
        # Remove any previous staging dir/symlink for this deterministic pair_id
        # so re-staging with the same label + seed never leaves stale item_XX files.
        if blind_dir.exists() or blind_dir.is_symlink():
            if blind_dir.is_dir() and not blind_dir.is_symlink():
                shutil.rmtree(blind_dir)
            else:
                blind_dir.unlink()
        blind_dir.mkdir(parents=True, exist_ok=True)
        sealed_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _fail(f"Failed to create staging directories under {out_dir}: {exc}")

    mapping: dict[SlotKey, tuple[RoleKey, list[Path]]]
    if candidate_is_a:
        mapping = {
            "A": ("candidate", cand_files),
            "B": ("bar", bar_files),
        }
    else:
        mapping = {
            "A": ("bar", bar_files),
            "B": ("candidate", cand_files),
        }

    pad_width = max(2, len(str(artifact_count)))
    slots: dict[SlotKey, SlotEntry] = {}
    for slot in _VALID_SLOTS:
        role, src_list = mapping[slot]
        if artifact_count == 1:
            src = src_list[0]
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
                "sources": [str(src)],
                "blind_paths": [str(dest)],
            }
        else:
            slot_dir = blind_dir / f"option_{slot}"
            try:
                slot_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                _fail(f"Failed to create slot directory {slot_dir}: {exc}")
            dest_list: list[str] = []
            for idx, src in enumerate(src_list, start=1):
                ext = src.suffix.lower()
                dest = slot_dir / f"item_{idx:0{pad_width}d}{ext}"
                try:
                    shutil.copyfile(src, dest)
                except OSError as exc:
                    _fail(f"Failed to copy {src} to {dest}: {exc}")
                dest_list.append(str(dest))
            slots[slot] = {
                "role": role,
                "source": str(src_list[0]),
                "blind_path": str(slot_dir),
                "sources": [str(s) for s in src_list],
                "blind_paths": dest_list,
            }

    manifest: Manifest = {
        "pair_id": pair_id,
        "piece": piece,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "round": round_num,
        "artifact_count": artifact_count,
        "slots": slots,
        "reveal": None,
    }
    manifest_path = sealed_dir / f"{pair_id}.json"
    _atomic_write_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    # Critic-safe payload: intentionally omits role assignment and mode names.
    _emit(
        {
            "pair_id": pair_id,
            "piece": piece,
            "round": round_num,
            "artifact_count": artifact_count,
            "option_a": slots["A"]["blind_path"],
            "option_b": slots["B"]["blind_path"],
            "option_a_files": slots["A"]["blind_paths"],
            "option_b_files": slots["B"]["blind_paths"],
            "manifest": str(manifest_path),
        }
    )


def _check_manifest_structure(data: Any) -> str | None:
    if not isinstance(data, dict):
        return "Invalid manifest format (expected JSON object)"

    for key in ("pair_id", "piece", "created_at", "slots"):
        if key not in data:
            return f"Manifest missing required key '{key}'"

    slots = data["slots"]
    if not isinstance(slots, dict):
        return "Manifest 'slots' must be an object"

    for slot in _VALID_SLOTS:
        entry = slots.get(slot)
        if not isinstance(entry, dict):
            return f"Manifest missing slot '{slot}'"
        if entry.get("role") not in _VALID_ROLES:
            return f"Manifest slot '{slot}' has invalid role"
        if not isinstance(entry.get("source"), str) or not isinstance(entry.get("blind_path"), str):
            return f"Manifest slot '{slot}' missing path fields"
        if "sources" in entry and not (
            isinstance(entry["sources"], list)
            and all(isinstance(item, str) for item in entry["sources"])
        ):
            return f"Manifest slot '{slot}' has invalid 'sources' list"
        if "blind_paths" in entry and not (
            isinstance(entry["blind_paths"], list)
            and all(isinstance(item, str) for item in entry["blind_paths"])
        ):
            return f"Manifest slot '{slot}' has invalid 'blind_paths' list"

    if slots["A"]["role"] == slots["B"]["role"]:
        return "Manifest slots A and B must have distinct roles"

    mode = data.get("mode")
    if mode is not None and mode not in _VALID_MODES:
        return f"Manifest has invalid mode '{mode}'"

    round_val = data.get("round")
    if round_val is not None and (isinstance(round_val, bool) or not isinstance(round_val, int)):
        return "Manifest 'round' must be an integer or null"

    return None


def _validate_manifest(data: Any, manifest_path: Path) -> Manifest:
    error = _check_manifest_structure(data)
    if error is not None:
        _fail(f"{error}: {manifest_path}")
    return data  # type: ignore[return-value]


def _slot_sources(entry: SlotEntry) -> list[str]:
    sources = entry.get("sources")
    if isinstance(sources, list) and sources:
        return list(sources)
    return [entry["source"]]


def _slot_blind_paths(entry: SlotEntry) -> list[str]:
    blind_paths = entry.get("blind_paths")
    if isinstance(blind_paths, list) and blind_paths:
        return list(blind_paths)
    return [entry["blind_path"]]


def _manifest_mode(manifest: Manifest) -> ModeKey:
    raw = manifest.get("mode")
    return "regression" if raw == "regression" else "vs-bar"


def _cmd_reveal(args: argparse.Namespace) -> None:
    manifest_path = _validate_regular_file(args.manifest, "--manifest")
    winner_raw = args.winner.strip().upper()
    if winner_raw not in _VALID_SLOTS:
        _fail(f"Invalid --winner '{args.winner}': expected 'A' or 'B'")
    winner_slot: SlotKey = "A" if winner_raw == "A" else "B"
    loser_slot: SlotKey = "B" if winner_slot == "A" else "A"

    gap = _sanitize_text(args.gap)
    notes = _sanitize_text(args.notes)

    try:
        raw_text = manifest_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, json.JSONDecodeError) as exc:
        _fail(f"Failed to read manifest {manifest_path}: {exc}")

    manifest = _validate_manifest(data, manifest_path)
    winner_entry = manifest["slots"][winner_slot]
    loser_entry = manifest["slots"][loser_slot]
    candidate_won = winner_entry["role"] == "candidate"
    mode = _manifest_mode(manifest)
    round_num = manifest.get("round")

    reveal_record: RevealRecord = {
        "winner_slot": winner_slot,
        "winner_role": winner_entry["role"],
        "candidate_won": candidate_won,
        "gap": gap,
        "notes": notes,
        "revealed_at": datetime.now(timezone.utc).isoformat(),
    }
    manifest["reveal"] = reveal_record
    _atomic_write_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    winner_sources = _slot_sources(winner_entry)
    loser_sources = _slot_sources(loser_entry)

    _emit(
        {
            "pair_id": manifest["pair_id"],
            "piece": manifest["piece"],
            "winner_slot": winner_slot,
            "winner_role": winner_entry["role"],
            "candidate_won": candidate_won,
            "winner_source": winner_entry["source"],
            "loser_source": loser_entry["source"],
            "mode": mode,
            "round": round_num,
            "winner_sources": winner_sources,
            "loser_sources": loser_sources,
            "gap": gap,
            "notes": notes,
        }
    )


def _is_valid_reveal(manifest: Manifest) -> bool:
    reveal = manifest.get("reveal")
    if not isinstance(reveal, dict):
        return False
    winner_slot = reveal.get("winner_slot")
    winner_role = reveal.get("winner_role")
    candidate_won = reveal.get("candidate_won")
    revealed_at = reveal.get("revealed_at")
    if winner_slot not in _VALID_SLOTS or winner_role not in _VALID_ROLES:
        return False
    if not isinstance(candidate_won, bool) or not isinstance(revealed_at, str):
        return False
    expected_role = manifest["slots"][winner_slot]["role"]
    if winner_role != expected_role:
        return False
    if candidate_won != (winner_role == "candidate"):
        return False
    return True


def _render_artifact_html(path_str: str, label: str, display_name: str | None = None) -> str:
    path = Path(path_str)
    safe_label = html.escape(label, quote=True)
    shown_name = display_name if display_name else (path.name or path_str)
    safe_name = html.escape(shown_name, quote=True)

    if not path.exists() or not path.is_file():
        return (
            f'<div class="artifact-state" role="status">'
            f'<span class="state-title">Unavailable artifact</span>'
            f'<span class="state-detail">{safe_name} could not be found on disk.</span>'
            f"</div>"
        )

    ext = path.suffix.lower()
    if ext in _IMAGE_MIME_TYPES:
        try:
            size = path.stat().st_size
            if size > _MAX_IMAGE_BYTES:
                mb = size / (1024 * 1024)
                return (
                    f'<div class="artifact-state" role="status">'
                    f'<span class="state-title">Image too large to embed</span>'
                    f'<span class="state-detail">{safe_name} ({mb:.1f} MB &gt; 5.0 MB limit).</span>'
                    f"</div>"
                )
            raw_bytes = path.read_bytes()
        except OSError:
            return (
                f'<div class="artifact-state" role="status">'
                f'<span class="state-title">Unreadable image</span>'
                f'<span class="state-detail">{safe_name} could not be read.</span>'
                f"</div>"
            )
        encoded = base64.b64encode(raw_bytes).decode("ascii")
        mime = _IMAGE_MIME_TYPES[ext]
        return (
            f'<figure class="artifact-figure">'
            f'<img loading="lazy" src="data:{mime};base64,{encoded}" alt="{safe_label}: {safe_name}">'
            f"<figcaption>{safe_name}</figcaption>"
            f"</figure>"
        )

    if ext in _TEXT_EXTENSIONS:
        try:
            with path.open("rb") as handle:
                raw_chunk = handle.read(_MAX_TEXT_READ_BYTES)
                has_more_bytes = len(handle.read(1)) > 0
        except OSError:
            return (
                f'<div class="artifact-state" role="status">'
                f'<span class="state-title">Unreadable text file</span>'
                f'<span class="state-detail">{safe_name} could not be read.</span>'
                f"</div>"
            )
        decoded = raw_chunk.decode("utf-8", errors="replace")
        truncated = has_more_bytes or len(decoded) > _MAX_TEXT_CHARS
        snippet = decoded[:_MAX_TEXT_CHARS]
        escaped = html.escape(snippet, quote=True)
        note_html = (
            '<div class="truncate-note">Preview truncated to first 4,000 characters.</div>'
            if truncated
            else ""
        )
        return (
            f'<div class="artifact-text">'
            f'<div class="artifact-meta">{safe_name}</div>'
            f"<pre><code>{escaped}</code></pre>"
            f"{note_html}"
            f"</div>"
        )

    try:
        size = path.stat().st_size
        size_text = f"{size:,} bytes"
    except OSError:
        size_text = "size unknown"
    return (
        f'<div class="artifact-state" role="status">'
        f'<span class="state-title">Binary artifact</span>'
        f'<span class="state-detail">{safe_name} ({html.escape(size_text, quote=True)}).</span>'
        f"</div>"
    )


def _find_role_slot(manifest: Manifest, target_role: RoleKey) -> tuple[SlotKey, SlotEntry]:
    slots = manifest["slots"]
    for slot in _VALID_SLOTS:
        if slots[slot]["role"] == target_role:
            return slot, slots[slot]
    raise RuntimeError(f"Manifest missing role {target_role}")


def _build_report_html(
    title: str,
    revealed_manifests: list[Manifest],
    pending_unrevealed: int,
    pieces: list[str],
) -> str:
    safe_title = html.escape(title, quote=True)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    total_revealed = len(revealed_manifests)
    passed_vs_bar = sum(
        1
        for m in revealed_manifests
        if _manifest_mode(m) == "vs-bar" and bool(m["reveal"]["candidate_won"])  # type: ignore[index]
    )
    regression_checks = sum(1 for m in revealed_manifests if _manifest_mode(m) == "regression")

    cards_html_parts: list[str] = []
    for manifest in revealed_manifests:
        reveal = manifest["reveal"]
        assert reveal is not None
        mode = _manifest_mode(manifest)
        piece_raw = manifest["piece"]
        pair_id_raw = manifest["pair_id"]
        safe_piece = html.escape(piece_raw, quote=True)
        safe_pair_id = html.escape(pair_id_raw, quote=True)
        safe_piece_attr = html.escape(piece_raw.lower(), quote=True)

        round_num = manifest.get("round")
        round_badge = (
            f'<span class="badge badge-neutral">Round {round_num}</span>'
            if isinstance(round_num, int)
            else ""
        )
        mode_badge = (
            '<span class="badge badge-regression">Regression check</span>'
            if mode == "regression"
            else '<span class="badge badge-vsbar">vs Bar</span>'
        )
        candidate_won = bool(reveal["candidate_won"])
        if mode == "regression":
            outcome_label = "Promoted (new round won)" if candidate_won else "Kept previous best"
        else:
            outcome_label = "Candidate won" if candidate_won else "Bar won"
        outcome_class = "badge-win" if candidate_won else "badge-loss"
        outcome_data = "candidate-won" if candidate_won else "bar-won"

        bar_slot, bar_entry = _find_role_slot(manifest, "bar")
        cand_slot, cand_entry = _find_role_slot(manifest, "candidate")

        bar_title = "Previous Best" if mode == "regression" else "Reference Bar"
        cand_title = "New Round" if mode == "regression" else "Candidate"
        bar_won = reveal["winner_slot"] == bar_slot
        cand_won = reveal["winner_slot"] == cand_slot

        bar_sources = _slot_sources(bar_entry)
        bar_blind_paths = _slot_blind_paths(bar_entry)
        cand_sources = _slot_sources(cand_entry)
        cand_blind_paths = _slot_blind_paths(cand_entry)

        def _render_side(sources: list[str], blind_paths: list[str], side_title: str) -> str:
            total = max(len(sources), len(blind_paths))
            parts: list[str] = []
            for idx in range(total):
                src = sources[idx] if idx < len(sources) else ""
                blind_p = blind_paths[idx] if idx < len(blind_paths) else ""
                if blind_p and Path(blind_p).is_file():
                    render_path = blind_p
                    display_name = Path(src).name if src else (Path(render_path).name or render_path)
                else:
                    render_path = src or blind_p
                    base_name = Path(src).name if src else (Path(render_path).name or render_path)
                    display_name = f"{base_name} (live fallback — snapshot missing)" if src and blind_p else base_name
                parts.append(
                    _render_artifact_html(
                        render_path,
                        f"{piece_raw} {side_title} item {idx + 1}",
                        display_name=display_name,
                    )
                )
            return "\n".join(parts)

        bar_items_html = _render_side(bar_sources, bar_blind_paths, bar_title)
        cand_items_html = _render_side(cand_sources, cand_blind_paths, cand_title)

        gap_text = reveal.get("gap", "") if isinstance(reveal.get("gap"), str) else ""
        notes_text = reveal.get("notes", "") if isinstance(reveal.get("notes"), str) else ""
        details_parts: list[str] = []
        if gap_text:
            details_parts.append(
                f'<div class="detail-row"><span class="detail-key">Biggest gap:</span> '
                f'<span class="detail-val">{html.escape(gap_text, quote=True)}</span></div>'
            )
        if notes_text:
            details_parts.append(
                f'<div class="detail-row"><span class="detail-key">Notes:</span> '
                f'<span class="detail-val">{html.escape(notes_text, quote=True)}</span></div>'
            )
        details_html = (
            f'<div class="card-details">{"".join(details_parts)}</div>' if details_parts else ""
        )

        safe_revealed_at = html.escape(reveal["revealed_at"], quote=True)
        winner_slot_safe = html.escape(reveal["winner_slot"], quote=True)

        cards_html_parts.append(
            f'<article class="pair-card" data-mode="{mode}" data-outcome="{outcome_data}" '
            f'data-piece="{safe_piece_attr}" aria-label="{safe_piece} {safe_pair_id}">'
            f'<header class="card-header">'
            f'<div class="card-title-group">'
            f"<h2>{safe_piece}</h2>"
            f'<span class="pair-id">{safe_pair_id}</span>'
            f"</div>"
            f'<div class="badge-row">'
            f"{round_badge}{mode_badge}"
            f'<span class="badge {outcome_class}">{outcome_label} (slot {winner_slot_safe})</span>'
            f"</div>"
            f"</header>"
            f'<div class="comparison-grid">'
            f'<section class="side-panel{" side-winner" if bar_won else ""}">'
            f'<div class="side-header">'
            f"<span>{bar_title} · Slot {bar_slot}</span>"
            f'{"<span class=\"winner-tag\">Winner</span>" if bar_won else ""}'
            f"</div>"
            f'<div class="artifact-stack">{bar_items_html}</div>'
            f"</section>"
            f'<section class="side-panel{" side-winner" if cand_won else ""}">'
            f'<div class="side-header">'
            f"<span>{cand_title} · Slot {cand_slot}</span>"
            f'{"<span class=\"winner-tag\">Winner</span>" if cand_won else ""}'
            f"</div>"
            f'<div class="artifact-stack">{cand_items_html}</div>'
            f"</section>"
            f"</div>"
            f"{details_html}"
            f'<footer class="card-footer">Revealed {safe_revealed_at}</footer>'
            f"</article>"
        )

    if cards_html_parts:
        main_content = "\n".join(cards_html_parts)
        empty_filter_html = (
            '<div id="no-matches" class="empty-state" hidden role="status">'
            "<h3>No comparisons match this filter</h3>"
            "<p>Try clearing the search query or selecting All rounds.</p>"
            "</div>"
        )
    else:
        pending_note = (
            f" There are {pending_unrevealed} pending unrevealed evaluation(s) kept hidden to preserve blind integrity."
            if pending_unrevealed > 0
            else ""
        )
        main_content = (
            '<div class="empty-state" role="status">'
            "<h3>No revealed comparisons yet</h3>"
            f"<p>Run <code>blind_pair.py reveal</code> after each critic verdict to populate this report.{pending_note}</p>"
            "</div>"
        )
        empty_filter_html = ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_title}</title>
  <style>
    :root {{
      --bg: #0c0e12;
      --surface: #141820;
      --surface-alt: #1b202b;
      --border: #2a3140;
      --text: #edf1f7;
      --muted: #98a2b3;
      --accent: #3b82f6;
      --win-bg: #0d2b22;
      --win-fg: #4ade80;
      --win-border: #1e5c45;
      --loss-bg: #2f1519;
      --loss-fg: #fb7185;
      --loss-border: #632833;
      --reg-bg: #2b210e;
      --reg-fg: #fbbf24;
      --reg-border: #5e4419;
      --focus: #60a5fa;
      color-scheme: dark;
    }}
    @media (prefers-color-scheme: light) {{
      :root:not([data-theme="dark"]) {{
        --bg: #f4f6f9;
        --surface: #ffffff;
        --surface-alt: #f8fafc;
        --border: #d9e0ea;
        --text: #111827;
        --muted: #4b5563;
        --accent: #2563eb;
        --win-bg: #ecfdf3;
        --win-fg: #027a48;
        --win-border: #a6f4c5;
        --loss-bg: #fef3f2;
        --loss-fg: #b42318;
        --loss-border: #fecdca;
        --reg-bg: #fffaeb;
        --reg-fg: #b54708;
        --reg-border: #fedf89;
        --focus: #2563eb;
        color-scheme: light;
      }}
    }}
    :root[data-theme="light"] {{
      --bg: #f4f6f9;
      --surface: #ffffff;
      --surface-alt: #f8fafc;
      --border: #d9e0ea;
      --text: #111827;
      --muted: #4b5563;
      --accent: #2563eb;
      --win-bg: #ecfdf3;
      --win-fg: #027a48;
      --win-border: #a6f4c5;
      --loss-bg: #fef3f2;
      --loss-fg: #b42318;
      --loss-border: #fecdca;
      --reg-bg: #fffaeb;
      --reg-fg: #b54708;
      --reg-border: #fedf89;
      --focus: #2563eb;
      color-scheme: light;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }}
    .wrap {{
      max-width: 1320px;
      margin: 0 auto;
      padding: 24px 20px 48px;
    }}
    .topbar {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      margin-bottom: 20px;
    }}
    h1 {{
      margin: 0;
      font-size: 1.5rem;
      letter-spacing: -0.02em;
    }}
    .subtitle {{
      margin: 4px 0 0;
      color: var(--muted);
      font-size: 0.9rem;
    }}
    button, input {{
      font: inherit;
    }}
    button:focus-visible, input:focus-visible {{
      outline: 2px solid var(--focus);
      outline-offset: 2px;
    }}
    .theme-btn {{
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 14px;
      cursor: pointer;
      transition: background 140ms ease, border-color 140ms ease;
    }}
    .theme-btn:hover {{
      background: var(--surface-alt);
      border-color: var(--accent);
    }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 12px;
      margin-bottom: 20px;
    }}
    .kpi-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 16px;
    }}
    .kpi-label {{
      color: var(--muted);
      font-size: 0.78rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }}
    .kpi-value {{
      font-size: 1.65rem;
      font-weight: 700;
      margin-top: 4px;
      font-variant-numeric: tabular-nums;
    }}
    .controls {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 18px;
    }}
    .filter-group {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }}
    .filter-btn {{
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 6px 14px;
      font-size: 0.875rem;
      cursor: pointer;
      transition: background 140ms ease, border-color 140ms ease, color 140ms ease;
    }}
    .filter-btn[aria-pressed="true"] {{
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
    }}
    .search-wrap {{
      display: flex;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
    }}
    .search-input {{
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 7px 12px;
      min-width: 220px;
    }}
    .result-count {{
      color: var(--muted);
      font-size: 0.85rem;
    }}
    .pair-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      margin-bottom: 20px;
      overflow: hidden;
    }}
    .card-header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      padding: 14px 18px;
      border-bottom: 1px solid var(--border);
      background: var(--surface-alt);
    }}
    .card-title-group {{
      display: flex;
      align-items: baseline;
      gap: 10px;
      flex-wrap: wrap;
    }}
    .card-title-group h2 {{
      margin: 0;
      font-size: 1.1rem;
    }}
    .pair-id {{
      color: var(--muted);
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.8rem;
    }}
    .badge-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .badge {{
      display: inline-block;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
      border: 1px solid transparent;
    }}
    .badge-neutral, .badge-vsbar {{
      background: var(--surface);
      color: var(--muted);
      border-color: var(--border);
    }}
    .badge-regression {{
      background: var(--reg-bg);
      color: var(--reg-fg);
      border-color: var(--reg-border);
    }}
    .badge-win {{
      background: var(--win-bg);
      color: var(--win-fg);
      border-color: var(--win-border);
    }}
    .badge-loss {{
      background: var(--loss-bg);
      color: var(--loss-fg);
      border-color: var(--loss-border);
    }}
    .comparison-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 14px;
      padding: 16px 18px;
    }}
    @media (max-width: 820px) {{
      .comparison-grid {{
        grid-template-columns: 1fr;
      }}
    }}
    .side-panel {{
      border: 1px solid var(--border);
      border-radius: 10px;
      overflow: hidden;
      background: var(--bg);
    }}
    .side-panel.side-winner {{
      border-color: var(--win-border);
    }}
    .side-header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 8px 12px;
      font-size: 0.84rem;
      font-weight: 600;
      background: var(--surface-alt);
      border-bottom: 1px solid var(--border);
    }}
    .winner-tag {{
      color: var(--win-fg);
      font-size: 0.76rem;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }}
    .artifact-stack {{
      display: flex;
      flex-direction: column;
      gap: 10px;
      padding: 12px;
    }}
    .artifact-figure {{
      margin: 0;
    }}
    .artifact-figure img {{
      display: block;
      width: 100%;
      height: auto;
      border-radius: 6px;
      border: 1px solid var(--border);
    }}
    .artifact-figure figcaption, .artifact-meta {{
      color: var(--muted);
      font-size: 0.78rem;
      margin-top: 6px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      word-break: break-word;
    }}
    .artifact-text pre {{
      margin: 6px 0 0;
      padding: 10px 12px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface);
      overflow-x: auto;
      max-height: 360px;
      font-size: 0.8rem;
      line-height: 1.45;
    }}
    .truncate-note {{
      margin-top: 4px;
      color: var(--muted);
      font-size: 0.76rem;
    }}
    .artifact-state {{
      display: flex;
      flex-direction: column;
      gap: 2px;
      padding: 14px;
      border-radius: 6px;
      border: 1px dashed var(--border);
      background: var(--surface);
    }}
    .state-title {{
      font-weight: 600;
      font-size: 0.88rem;
    }}
    .state-detail {{
      color: var(--muted);
      font-size: 0.8rem;
      word-break: break-word;
    }}
    .card-details {{
      padding: 12px 18px;
      border-top: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      gap: 6px;
      font-size: 0.9rem;
    }}
    .detail-key {{
      color: var(--muted);
      font-weight: 600;
    }}
    .card-footer {{
      padding: 8px 18px 12px;
      color: var(--muted);
      font-size: 0.78rem;
    }}
    .empty-state {{
      text-align: center;
      padding: 40px 24px;
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: 12px;
    }}
    .empty-state h3 {{
      margin: 0 0 8px;
    }}
    .empty-state p {{
      margin: 0;
      color: var(--muted);
    }}
    @media (prefers-reduced-motion: reduce) {{
      * {{
        transition: none !important;
        animation: none !important;
      }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="topbar">
      <div>
        <h1>{safe_title}</h1>
        <p class="subtitle">Post-reveal report generated {generated_at}. Pending unrevealed pairs remain strictly hidden.</p>
      </div>
      <button type="button" id="theme-toggle" class="theme-btn" aria-pressed="false">Toggle theme</button>
    </header>

    <section class="kpi-grid" aria-label="Summary metrics">
      <div class="kpi-card"><div class="kpi-label">Revealed Rounds</div><div class="kpi-value">{total_revealed}</div></div>
      <div class="kpi-card"><div class="kpi-label">Passed vs Bar</div><div class="kpi-value">{passed_vs_bar}</div></div>
      <div class="kpi-card"><div class="kpi-label">Regression Checks</div><div class="kpi-value">{regression_checks}</div></div>
      <div class="kpi-card"><div class="kpi-label">Pieces</div><div class="kpi-value">{len(pieces)}</div></div>
      <div class="kpi-card"><div class="kpi-label">Pending Unrevealed</div><div class="kpi-value">{pending_unrevealed}</div></div>
    </section>

    <section class="controls" aria-label="Report filters">
      <div class="filter-group" role="group" aria-label="Filter by outcome">
        <button type="button" class="filter-btn" data-filter="all" aria-pressed="true">All</button>
        <button type="button" class="filter-btn" data-filter="passed-vs-bar" aria-pressed="false">Passed vs Bar</button>
        <button type="button" class="filter-btn" data-filter="bar-won" aria-pressed="false">Bar Won</button>
        <button type="button" class="filter-btn" data-filter="regression" aria-pressed="false">Regression Check</button>
      </div>
      <div class="search-wrap">
        <input type="search" id="piece-search" class="search-input" placeholder="Search by piece…" aria-label="Search by piece">
        <span id="result-count" class="result-count" aria-live="polite">{total_revealed} shown</span>
      </div>
    </section>

    <main id="cards-container">
      {main_content}
      {empty_filter_html}
    </main>
  </div>
  <script>
    (function () {{
      var root = document.documentElement;
      var toggleBtn = document.getElementById("theme-toggle");
      var filters = Array.prototype.slice.call(document.querySelectorAll(".filter-btn"));
      var searchInput = document.getElementById("piece-search");
      var cards = Array.prototype.slice.call(document.querySelectorAll(".pair-card"));
      var countEl = document.getElementById("result-count");
      var noMatches = document.getElementById("no-matches");
      var activeFilter = "all";

      function currentIsLight() {{
        var attr = root.getAttribute("data-theme");
        if (attr === "light") return true;
        if (attr === "dark") return false;
        return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
      }}

      function syncThemeLabel() {{
        var isLight = currentIsLight();
        toggleBtn.setAttribute("aria-pressed", String(isLight));
        toggleBtn.textContent = isLight ? "Dark mode" : "Light mode";
      }}

      toggleBtn.addEventListener("click", function () {{
        root.setAttribute("data-theme", currentIsLight() ? "dark" : "light");
        syncThemeLabel();
      }});
      syncThemeLabel();

      function applyFilters() {{
        var query = (searchInput.value || "").trim().toLowerCase();
        var shown = 0;
        cards.forEach(function (card) {{
          var mode = card.getAttribute("data-mode");
          var outcome = card.getAttribute("data-outcome");
          var piece = card.getAttribute("data-piece") || "";
          var matchFilter =
            activeFilter === "all" ||
            (activeFilter === "passed-vs-bar" && mode === "vs-bar" && outcome === "candidate-won") ||
            (activeFilter === "bar-won" && mode === "vs-bar" && outcome === "bar-won") ||
            (activeFilter === "regression" && mode === "regression");
          var matchQuery = !query || piece.indexOf(query) !== -1;
          var visible = matchFilter && matchQuery;
          card.hidden = !visible;
          if (visible) shown += 1;
        }});
        countEl.textContent = shown + " shown";
        if (noMatches) {{
          noMatches.hidden = shown > 0 || cards.length === 0;
        }}
      }}

      filters.forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          activeFilter = btn.getAttribute("data-filter") || "all";
          filters.forEach(function (other) {{
            other.setAttribute("aria-pressed", String(other === btn));
          }});
          applyFilters();
        }});
      }});

      searchInput.addEventListener("input", applyFilters);
      applyFilters();
    }})();
  </script>
</body>
</html>
"""


def _cmd_report(args: argparse.Namespace) -> None:
    out_dir = Path(args.out_dir).expanduser().resolve()
    output_path = (
        Path(args.output).expanduser().resolve() if args.output else (out_dir / "report.html")
    )
    title = _sanitize_text(args.title, limit=200) or "Gauntlet Loop — Blind Evaluation Report"
    sealed_dir = out_dir / "sealed"

    revealed_manifests: list[Manifest] = []
    pending_unrevealed = 0
    skipped_invalid = 0

    if sealed_dir.exists() and sealed_dir.is_dir():
        for manifest_file in sorted(sealed_dir.glob("*.json")):
            if not manifest_file.is_file():
                continue
            try:
                raw = json.loads(manifest_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                skipped_invalid += 1
                continue
            if _check_manifest_structure(raw) is not None:
                skipped_invalid += 1
                continue
            if _is_valid_reveal(raw):  # type: ignore[arg-type]
                revealed_manifests.append(raw)  # type: ignore[arg-type]
            elif raw.get("reveal") is None:
                pending_unrevealed += 1
            else:
                skipped_invalid += 1

    revealed_manifests.sort(key=lambda m: (str(m.get("created_at", "")), str(m.get("pair_id", ""))))
    pieces = sorted({str(m["piece"]) for m in revealed_manifests})

    html_content = _build_report_html(title, revealed_manifests, pending_unrevealed, pieces)
    _atomic_write_text(output_path, html_content)

    _emit(
        {
            "report_path": str(output_path),
            "revealed_count": len(revealed_manifests),
            "pending_unrevealed": pending_unrevealed,
            "skipped_invalid": skipped_invalid,
            "pieces": pieces,
        }
    )


def _cmd_clean(args: argparse.Namespace) -> None:
    out_dir = Path(args.out_dir).expanduser().resolve()
    cleaned: list[str] = []
    for subdir_name in ("blind", "sealed"):
        target = out_dir / subdir_name
        if target.exists() or target.is_symlink():
            try:
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            except OSError as exc:
                _fail(f"Failed to clean {target}: {exc}")
            cleaned.append(str(target))

    if not args.keep_report:
        report_file = out_dir / "report.html"
        if report_file.exists() or report_file.is_symlink():
            try:
                report_file.unlink()
            except OSError as exc:
                _fail(f"Failed to clean {report_file}: {exc}")
            cleaned.append(str(report_file))

    _emit({"cleaned": cleaned})


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="blind_pair.py",
        description="Stage, reveal, and report truly blind A/B pairs for gauntlet-loop evaluations.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    stage_parser = subparsers.add_parser(
        "stage",
        help="Randomize and copy bar/candidate file(s) into neutral option_A/option_B paths.",
    )
    stage_parser.add_argument(
        "--bar",
        action="append",
        required=True,
        help="Path to reference bar file (or previous best in regression mode). Repeat for multi-view bundles.",
    )
    stage_parser.add_argument(
        "--candidate",
        action="append",
        required=True,
        help="Path to candidate output file. Repeat to match --bar count for multi-view bundles.",
    )
    stage_parser.add_argument(
        "--out-dir",
        required=True,
        help="Directory holding blind/ and sealed/ subdirs.",
    )
    stage_parser.add_argument("--label", default="piece", help="Optional piece label (sanitized).")
    stage_parser.add_argument(
        "--mode",
        choices=("vs-bar", "regression"),
        default="vs-bar",
        help="Evaluation mode stored inside the sealed manifest (never echoed in stage stdout).",
    )
    stage_parser.add_argument(
        "--round",
        type=int,
        default=None,
        help="Optional 1-based round number for tracking progress.",
    )
    stage_parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional integer seed for deterministic tests.",
    )
    stage_parser.set_defaults(func=_cmd_stage)

    reveal_parser = subparsers.add_parser(
        "reveal",
        help="Reveal whether winning slot A or B was the candidate or the bar and persist outcome.",
    )
    reveal_parser.add_argument("--manifest", required=True, help="Path to sealed manifest JSON.")
    reveal_parser.add_argument("--winner", required=True, help="Critic's chosen slot: A or B.")
    reveal_parser.add_argument(
        "--gap",
        default="",
        help="Single biggest remaining gap named by the critic (persisted for report).",
    )
    reveal_parser.add_argument(
        "--notes",
        default="",
        help="Optional extra review note (persisted for report).",
    )
    reveal_parser.set_defaults(func=_cmd_reveal)

    report_parser = subparsers.add_parser(
        "report",
        help="Generate a self-contained side-by-side HTML report from revealed manifests only.",
    )
    report_parser.add_argument("--out-dir", required=True, help="Staging root directory.")
    report_parser.add_argument(
        "--output",
        default=None,
        help="Output HTML file path (default: <out-dir>/report.html).",
    )
    report_parser.add_argument(
        "--title",
        default="Gauntlet Loop — Blind Evaluation Report",
        help="Optional report heading.",
    )
    report_parser.set_defaults(func=_cmd_report)

    clean_parser = subparsers.add_parser(
        "clean",
        help="Remove blind/ and sealed/ staging directories (and report.html unless --keep-report).",
    )
    clean_parser.add_argument("--out-dir", required=True, help="Staging root directory to clean.")
    clean_parser.add_argument(
        "--keep-report",
        action="store_true",
        help="Keep <out-dir>/report.html while removing blind/ and sealed/.",
    )
    clean_parser.set_defaults(func=_cmd_clean)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
