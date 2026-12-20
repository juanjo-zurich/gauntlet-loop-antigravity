#!/usr/bin/env python3
"""Zero-dependency blind A/B staging and reporting tool for gauntlet-loop.

Subcommands:
  stage   --bar <file> [--bar <file>...] --candidate <file> [--candidate <file>...]
          --out-dir <dir> [--label <name>] [--mode vs-bar|regression]
          [--round <int>] [--seed <int>]
  reveal  --manifest <file> --winner <A|B> [--gap <text>] [--notes <text>] [--force] [--update-report]
  report  --out-dir <dir> [--output <file>] [--title <text>] [--allow-live-fallback]
  clean   --out-dir <dir> [--keep-report] [--force]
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
from typing import Any, Literal, NoReturn, TypedDict, cast

SlotKey = Literal["A", "B"]
RoleKey = Literal["bar", "candidate"]
ModeKey = Literal["vs-bar", "regression"]

_SAFE_LABEL_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_VALID_SLOTS: tuple[SlotKey, SlotKey] = ("A", "B")
_VALID_ROLES: frozenset[str] = frozenset({"bar", "candidate"})
_VALID_MODES: frozenset[str] = frozenset({"vs-bar", "regression"})
_MAX_LABEL_CHARS = 64
_MAX_NOTE_CHARS = 1000
_MAX_IMAGE_BYTES = 5 * 1024 * 1024
_MAX_TEXT_CHARS = 4000
_MAX_TEXT_READ_BYTES = _MAX_TEXT_CHARS * 4 + 256
_STAGING_MARKER = ".gauntlet-blind-staging"
_STAGING_MARKER_CONTENT = "gauntlet-loop blind staging directory\n"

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
        ".scss",
        ".sass",
        ".less",
        ".vue",
        ".svelte",
        ".go",
        ".rs",
        ".swift",
        ".kt",
        ".java",
        ".c",
        ".h",
        ".cpp",
        ".hpp",
        ".rb",
        ".php",
        ".sql",
        ".xml",
        ".yml",
        ".yaml",
        ".toml",
        ".ini",
        ".cfg",
        ".graphql",
        ".proto",
        ".diff",
        ".patch",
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


def _warn(message: str) -> None:
    print(json.dumps({"warning": message}, ensure_ascii=False), file=sys.stderr)


def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _sanitize_label(raw_label: str) -> str:
    cleaned = _SAFE_LABEL_RE.sub("-", raw_label.strip()).strip("-_")
    if len(cleaned) > _MAX_LABEL_CHARS:
        cleaned = cleaned[:_MAX_LABEL_CHARS].rstrip("-_")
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


def _make_pair_id(
    label: str,
    seed: int | None,
    mode: ModeKey = "vs-bar",
    round_num: int | None = None,
) -> str:
    if seed is None:
        suffix = secrets.token_hex(4)
    else:
        round_part = "" if round_num is None else str(round_num)
        payload = f"{label}:{mode}:{round_part}:{seed}"
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        suffix = digest[:8]
    return f"{label}-{suffix}"


def _is_within_directory(candidate: Path, root: Path) -> bool:
    try:
        candidate.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def _remove_path(target: Path) -> None:
    if target.is_dir() and not target.is_symlink():
        shutil.rmtree(target)
    elif target.exists() or target.is_symlink():
        target.unlink()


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

    mode: ModeKey = "regression" if args.mode == "regression" else "vs-bar"

    round_num: int | None = args.round
    if round_num is not None and round_num < 1:
        _fail(f"Invalid --round '{round_num}': must be >= 1")

    if any(b.suffix.lower() != c.suffix.lower() for b, c in zip(bar_files, cand_files)):
        _warn(
            "Paired artifacts have different file extensions; blind filenames preserve extensions and may hint at origin."
        )

    out_dir = Path(args.out_dir).expanduser().resolve()
    piece = _sanitize_label(args.label)
    seed: int | None = args.seed

    pair_id = _make_pair_id(piece, seed, mode=mode, round_num=round_num)
    rng: random.Random = random.Random(seed) if seed is not None else secrets.SystemRandom()
    candidate_is_a: bool = rng.randrange(2) == 0

    blind_parent = out_dir / "blind"
    blind_dir = blind_parent / pair_id
    sealed_dir = out_dir / "sealed"
    try:
        blind_parent.mkdir(parents=True, exist_ok=True)
        sealed_dir.mkdir(parents=True, exist_ok=True)
        tmp_blind_dir = Path(tempfile.mkdtemp(prefix=f".{pair_id}.tmp.", dir=blind_parent))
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
    swapped = False
    try:
        for slot in _VALID_SLOTS:
            role, src_list = mapping[slot]
            if artifact_count == 1:
                src = src_list[0]
                ext = src.suffix.lower()
                tmp_dest = tmp_blind_dir / f"option_{slot}{ext}"
                final_dest = blind_dir / f"option_{slot}{ext}"
                try:
                    # copyfile transfers raw bytes only, stripping filesystem filename/timestamps/xattrs.
                    shutil.copyfile(src, tmp_dest)
                except OSError as exc:
                    _fail(f"Failed to copy {src} to {final_dest}: {exc}")
                slots[slot] = {
                    "role": role,
                    "source": str(src),
                    "blind_path": str(final_dest),
                    "sources": [str(src)],
                    "blind_paths": [str(final_dest)],
                }
            else:
                tmp_slot_dir = tmp_blind_dir / f"option_{slot}"
                final_slot_dir = blind_dir / f"option_{slot}"
                try:
                    tmp_slot_dir.mkdir(parents=True, exist_ok=True)
                except OSError as exc:
                    _fail(f"Failed to create slot directory {final_slot_dir}: {exc}")
                dest_list: list[str] = []
                for idx, src in enumerate(src_list, start=1):
                    ext = src.suffix.lower()
                    tmp_dest = tmp_slot_dir / f"item_{idx:0{pad_width}d}{ext}"
                    final_dest = final_slot_dir / f"item_{idx:0{pad_width}d}{ext}"
                    try:
                        shutil.copyfile(src, tmp_dest)
                    except OSError as exc:
                        _fail(f"Failed to copy {src} to {final_dest}: {exc}")
                    dest_list.append(str(final_dest))
                slots[slot] = {
                    "role": role,
                    "source": str(src_list[0]),
                    "blind_path": str(final_slot_dir),
                    "sources": [str(s) for s in src_list],
                    "blind_paths": dest_list,
                }

        # Swap staged snapshot into place only after every copy succeeds so restaging
        # never destroys existing inputs or leaves partial multi-view bundles behind.
        try:
            if blind_dir.exists() or blind_dir.is_symlink():
                _remove_path(blind_dir)
            try:
                os.replace(tmp_blind_dir, blind_dir)
            except OSError:
                shutil.move(str(tmp_blind_dir), str(blind_dir))
            swapped = True
        except OSError as exc:
            _fail(f"Failed to finalize staging directory {blind_dir}: {exc}")
    finally:
        if not swapped and (tmp_blind_dir.exists() or tmp_blind_dir.is_symlink()):
            try:
                _remove_path(tmp_blind_dir)
            except OSError:
                pass

    marker_path = out_dir / _STAGING_MARKER
    if not marker_path.exists():
        _atomic_write_text(marker_path, _STAGING_MARKER_CONTENT)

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

    for key in ("pair_id", "piece", "created_at"):
        val = data[key]
        if not isinstance(val, str) or not val.strip():
            return f"Manifest '{key}' must be a non-empty string"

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
    return cast(Manifest, data)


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
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        _fail(f"Failed to read manifest {manifest_path}: {exc}")

    manifest = _validate_manifest(data, manifest_path)
    if manifest.get("reveal") is not None and not args.force:
        _fail(
            f"Manifest {manifest_path} is already revealed; pass --force to overwrite the recorded verdict."
        )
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

    payload: dict[str, Any] = {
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
    if args.update_report:
        out_dir = (
            manifest_path.parent.parent
            if manifest_path.parent.name == "sealed"
            else manifest_path.parent
        )
        report_info = _generate_report(
            out_dir,
            out_dir / "report.html",
            "Gauntlet Loop — Blind Evaluation Report",
            allow_live_fallback=False,
        )
        payload["report_path"] = report_info["report_path"]

    _emit(payload)


def _extract_valid_reveal(manifest: Manifest) -> RevealRecord | None:
    reveal = manifest.get("reveal")
    if not isinstance(reveal, dict):
        return None
    winner_slot = reveal.get("winner_slot")
    winner_role = reveal.get("winner_role")
    candidate_won = reveal.get("candidate_won")
    revealed_at = reveal.get("revealed_at")
    if winner_slot not in _VALID_SLOTS or winner_role not in _VALID_ROLES:
        return None
    if not isinstance(candidate_won, bool) or not isinstance(revealed_at, str):
        return None
    expected_role = manifest["slots"][winner_slot]["role"]
    if winner_role != expected_role:
        return None
    if candidate_won != (winner_role == "candidate"):
        return None
    gap_raw = reveal.get("gap", "")
    notes_raw = reveal.get("notes", "")
    return {
        "winner_slot": cast(SlotKey, winner_slot),
        "winner_role": cast(RoleKey, winner_role),
        "candidate_won": candidate_won,
        "gap": gap_raw if isinstance(gap_raw, str) else "",
        "notes": notes_raw if isinstance(notes_raw, str) else "",
        "revealed_at": revealed_at,
    }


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


_REPORT_LIGHT_THEME_VARS = """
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
"""

_REPORT_CSS = """
    :root {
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
    }
    @media (prefers-color-scheme: light) {
      :root:not([data-theme="dark"]) {__LIGHT_THEME_VARS__}
    }
    :root[data-theme="light"] {__LIGHT_THEME_VARS__}
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    .wrap {
      max-width: 1320px;
      margin: 0 auto;
      padding: 24px 20px 48px;
    }
    .topbar {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      margin-bottom: 20px;
    }
    h1 {
      margin: 0;
      font-size: 1.5rem;
      letter-spacing: -0.02em;
    }
    .subtitle {
      margin: 4px 0 0;
      color: var(--muted);
      font-size: 0.9rem;
    }
    button, input {
      font: inherit;
    }
    button:focus-visible, input:focus-visible {
      outline: 2px solid var(--focus);
      outline-offset: 2px;
    }
    .theme-btn {
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 14px;
      cursor: pointer;
      transition: background 140ms ease, border-color 140ms ease;
    }
    .theme-btn:hover {
      background: var(--surface-alt);
      border-color: var(--accent);
    }
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 12px;
      margin-bottom: 20px;
    }
    .kpi-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 16px;
    }
    .kpi-label {
      color: var(--muted);
      font-size: 0.78rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }
    .kpi-value {
      font-size: 1.65rem;
      font-weight: 700;
      margin-top: 4px;
      font-variant-numeric: tabular-nums;
    }
    .controls {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 18px;
    }
    .filter-group {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }
    .filter-btn {
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 6px 14px;
      font-size: 0.875rem;
      cursor: pointer;
      transition: background 140ms ease, border-color 140ms ease, color 140ms ease;
    }
    .filter-btn[aria-pressed="true"] {
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
    }
    .search-wrap {
      display: flex;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
    }
    .search-input {
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 7px 12px;
      min-width: 220px;
    }
    .result-count {
      color: var(--muted);
      font-size: 0.85rem;
    }
    .pair-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      margin-bottom: 20px;
      overflow: hidden;
    }
    .card-header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      padding: 14px 18px;
      border-bottom: 1px solid var(--border);
      background: var(--surface-alt);
    }
    .card-title-group {
      display: flex;
      align-items: baseline;
      gap: 10px;
      flex-wrap: wrap;
    }
    .card-title-group h2 {
      margin: 0;
      font-size: 1.1rem;
    }
    .pair-id {
      color: var(--muted);
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.8rem;
    }
    .badge-row {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }
    .badge {
      display: inline-block;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
      border: 1px solid transparent;
    }
    .badge-neutral, .badge-vsbar {
      background: var(--surface);
      color: var(--muted);
      border-color: var(--border);
    }
    .badge-regression {
      background: var(--reg-bg);
      color: var(--reg-fg);
      border-color: var(--reg-border);
    }
    .badge-win {
      background: var(--win-bg);
      color: var(--win-fg);
      border-color: var(--win-border);
    }
    .badge-loss {
      background: var(--loss-bg);
      color: var(--loss-fg);
      border-color: var(--loss-border);
    }
    .comparison-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 14px;
      padding: 16px 18px;
    }
    @media (max-width: 820px) {
      .comparison-grid {
        grid-template-columns: 1fr;
      }
    }
    .side-panel {
      border: 1px solid var(--border);
      border-radius: 10px;
      overflow: hidden;
      background: var(--bg);
    }
    .side-panel.side-winner {
      border-color: var(--win-border);
    }
    .side-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 8px 12px;
      font-size: 0.84rem;
      font-weight: 600;
      background: var(--surface-alt);
      border-bottom: 1px solid var(--border);
    }
    .winner-tag {
      color: var(--win-fg);
      font-size: 0.76rem;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }
    .artifact-stack {
      display: flex;
      flex-direction: column;
      gap: 10px;
      padding: 12px;
    }
    .artifact-figure {
      margin: 0;
    }
    .artifact-figure img {
      display: block;
      width: 100%;
      height: auto;
      border-radius: 6px;
      border: 1px solid var(--border);
    }
    .artifact-figure figcaption, .artifact-meta {
      color: var(--muted);
      font-size: 0.78rem;
      margin-top: 6px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      word-break: break-word;
    }
    .artifact-text pre {
      margin: 6px 0 0;
      padding: 10px 12px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface);
      overflow-x: auto;
      max-height: 360px;
      font-size: 0.8rem;
      line-height: 1.45;
    }
    .truncate-note {
      margin-top: 4px;
      color: var(--muted);
      font-size: 0.76rem;
    }
    .artifact-state {
      display: flex;
      flex-direction: column;
      gap: 2px;
      padding: 14px;
      border-radius: 6px;
      border: 1px dashed var(--border);
      background: var(--surface);
    }
    .state-title {
      font-weight: 600;
      font-size: 0.88rem;
    }
    .state-detail {
      color: var(--muted);
      font-size: 0.8rem;
      word-break: break-word;
    }
    .card-details {
      padding: 12px 18px;
      border-top: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      gap: 6px;
      font-size: 0.9rem;
    }
    .detail-key {
      color: var(--muted);
      font-weight: 600;
    }
    .card-footer {
      padding: 8px 18px 12px;
      color: var(--muted);
      font-size: 0.78rem;
    }
    .empty-state {
      text-align: center;
      padding: 40px 24px;
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: 12px;
    }
    .empty-state h3 {
      margin: 0 0 8px;
    }
    .empty-state p {
      margin: 0;
      color: var(--muted);
    }
    @media (prefers-reduced-motion: reduce) {
      * {
        transition: none !important;
        animation: none !important;
      }
    }
""".replace("__LIGHT_THEME_VARS__", _REPORT_LIGHT_THEME_VARS)

_REPORT_JS = """
    (function () {
      var root = document.documentElement;
      var toggleBtn = document.getElementById("theme-toggle");
      var filters = Array.prototype.slice.call(document.querySelectorAll(".filter-btn"));
      var searchInput = document.getElementById("piece-search");
      var cards = Array.prototype.slice.call(document.querySelectorAll(".pair-card"));
      var countEl = document.getElementById("result-count");
      var noMatches = document.getElementById("no-matches");
      var activeFilter = "all";

      function currentIsLight() {
        var attr = root.getAttribute("data-theme");
        if (attr === "light") return true;
        if (attr === "dark") return false;
        return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
      }

      function syncThemeLabel() {
        var isLight = currentIsLight();
        toggleBtn.setAttribute("aria-pressed", String(isLight));
        toggleBtn.textContent = isLight ? "Dark mode" : "Light mode";
      }

      toggleBtn.addEventListener("click", function () {
        root.setAttribute("data-theme", currentIsLight() ? "dark" : "light");
        syncThemeLabel();
      });
      syncThemeLabel();

      function applyFilters() {
        var query = (searchInput.value || "").trim().toLowerCase();
        var shown = 0;
        cards.forEach(function (card) {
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
        });
        countEl.textContent = shown + " shown";
        if (noMatches) {
          noMatches.hidden = shown > 0 || cards.length === 0;
        }
      }

      filters.forEach(function (btn) {
        btn.addEventListener("click", function () {
          activeFilter = btn.getAttribute("data-filter") || "all";
          filters.forEach(function (other) {
            other.setAttribute("aria-pressed", String(other === btn));
          });
          applyFilters();
        });
      });

      searchInput.addEventListener("input", applyFilters);
      applyFilters();
    })();
"""


def _render_unavailable_html(title: str, detail: str) -> str:
    safe_title = html.escape(title, quote=True)
    safe_detail = html.escape(detail, quote=True)
    return (
        '<div class="artifact-state" role="status">'
        f'<span class="state-title">{safe_title}</span>'
        f'<span class="state-detail">{safe_detail}</span>'
        "</div>"
    )


def _render_side_artifacts(
    sources: list[str],
    blind_paths: list[str],
    piece_raw: str,
    side_title: str,
    blind_root: Path | None,
    allow_live_fallback: bool,
) -> str:
    total = max(len(sources), len(blind_paths))
    parts: list[str] = []
    for idx in range(total):
        src = sources[idx] if idx < len(sources) else ""
        blind_p = blind_paths[idx] if idx < len(blind_paths) else ""
        base_name = Path(src).name if src else (Path(blind_p).name if blind_p else "artifact")
        if blind_p:
            blind_path = Path(blind_p)
            if blind_root is None or not _is_within_directory(blind_path, blind_root):
                parts.append(
                    _render_unavailable_html(
                        "Unavailable artifact",
                        "Snapshot path outside staging blind/ directory was blocked.",
                    )
                )
                continue
            if blind_path.is_file():
                parts.append(
                    _render_artifact_html(
                        str(blind_path),
                        f"{piece_raw} {side_title} item {idx + 1}",
                        display_name=base_name,
                    )
                )
                continue
            if allow_live_fallback and src:
                parts.append(
                    _render_artifact_html(
                        src,
                        f"{piece_raw} {side_title} item {idx + 1}",
                        display_name=f"{base_name} (live fallback — snapshot missing)",
                    )
                )
                continue
            parts.append(
                _render_unavailable_html(
                    "Unavailable artifact",
                    f"{base_name} staged snapshot is missing (pass --allow-live-fallback to read live source).",
                )
            )
            continue

        if allow_live_fallback and src:
            parts.append(
                _render_artifact_html(
                    src,
                    f"{piece_raw} {side_title} item {idx + 1}",
                    display_name=base_name,
                )
            )
        else:
            parts.append(
                _render_unavailable_html(
                    "Unavailable artifact",
                    f"{base_name} staged snapshot is missing (pass --allow-live-fallback to read live source).",
                )
            )
    return "\n".join(parts)


def _render_pair_card(
    manifest: Manifest,
    reveal: RevealRecord,
    blind_root: Path | None,
    allow_live_fallback: bool,
) -> str:
    mode = _manifest_mode(manifest)
    piece_raw = manifest["piece"]
    pair_id_raw = manifest["pair_id"]
    safe_piece = html.escape(piece_raw, quote=True)
    safe_pair_id = html.escape(pair_id_raw, quote=True)
    safe_piece_attr = html.escape(piece_raw.lower(), quote=True)

    round_num = manifest.get("round")
    round_badge = (
        f'<span class="badge badge-neutral">Round {round_num}</span>'
        if isinstance(round_num, int) and not isinstance(round_num, bool)
        else ""
    )
    mode_badge = (
        '<span class="badge badge-regression">Regression check</span>'
        if mode == "regression"
        else '<span class="badge badge-vsbar">vs Bar</span>'
    )
    candidate_won = reveal["candidate_won"]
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

    bar_items_html = _render_side_artifacts(
        _slot_sources(bar_entry),
        _slot_blind_paths(bar_entry),
        piece_raw,
        bar_title,
        blind_root,
        allow_live_fallback,
    )
    cand_items_html = _render_side_artifacts(
        _slot_sources(cand_entry),
        _slot_blind_paths(cand_entry),
        piece_raw,
        cand_title,
        blind_root,
        allow_live_fallback,
    )

    gap_text = reveal["gap"]
    notes_text = reveal["notes"]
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
    bar_winner_tag = '<span class="winner-tag">Winner</span>' if bar_won else ""
    cand_winner_tag = '<span class="winner-tag">Winner</span>' if cand_won else ""

    return (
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
        f"{bar_winner_tag}"
        f"</div>"
        f'<div class="artifact-stack">{bar_items_html}</div>'
        f"</section>"
        f'<section class="side-panel{" side-winner" if cand_won else ""}">'
        f'<div class="side-header">'
        f"<span>{cand_title} · Slot {cand_slot}</span>"
        f"{cand_winner_tag}"
        f"</div>"
        f'<div class="artifact-stack">{cand_items_html}</div>'
        f"</section>"
        f"</div>"
        f"{details_html}"
        f'<footer class="card-footer">Revealed {safe_revealed_at}</footer>'
        f"</article>"
    )


def _build_report_html(
    title: str,
    revealed_entries: list[tuple[Manifest, RevealRecord]],
    pending_unrevealed: int,
    pieces: list[str],
    blind_root: Path | None,
    allow_live_fallback: bool,
) -> str:
    safe_title = html.escape(title, quote=True)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    total_revealed = len(revealed_entries)
    passed_vs_bar = sum(
        1
        for manifest, reveal in revealed_entries
        if _manifest_mode(manifest) == "vs-bar" and reveal["candidate_won"]
    )
    regression_checks = sum(
        1 for manifest, _ in revealed_entries if _manifest_mode(manifest) == "regression"
    )

    cards_html_parts = [
        _render_pair_card(manifest, reveal, blind_root, allow_live_fallback)
        for manifest, reveal in revealed_entries
    ]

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
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline';">
  <title>{safe_title}</title>
  <style>{_REPORT_CSS}  </style>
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
  <script>{_REPORT_JS}  </script>
</body>
</html>
"""


def _looks_like_gauntlet_staging_dir(out_dir: Path) -> bool:
    if (out_dir / _STAGING_MARKER).is_file():
        return True
    sealed_dir = out_dir / "sealed"
    if sealed_dir.is_dir() and not sealed_dir.is_symlink():
        for manifest_file in sealed_dir.glob("*.json"):
            if not manifest_file.is_file():
                continue
            try:
                raw = json.loads(manifest_file.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            if _check_manifest_structure(raw) is None:
                return True
    blind_dir = out_dir / "blind"
    if blind_dir.is_dir() and not blind_dir.is_symlink():
        try:
            entries = list(blind_dir.iterdir())
        except OSError:
            entries = []
        for child in entries:
            if child.is_dir() and not child.is_symlink():
                try:
                    if any(p.name.startswith(("option_A", "option_B")) for p in child.iterdir()):
                        return True
                except OSError:
                    continue
    return False


def _generate_report(
    out_dir: Path,
    output_path: Path,
    title: str,
    allow_live_fallback: bool,
) -> dict[str, Any]:
    sealed_dir = out_dir / "sealed"
    blind_dir_entry = out_dir / "blind"
    if blind_dir_entry.is_symlink():
        blind_root: Path | None = None
    else:
        resolved_blind = blind_dir_entry.resolve()
        blind_root = resolved_blind if _is_within_directory(resolved_blind, out_dir) else None

    revealed_entries: list[tuple[Manifest, RevealRecord]] = []
    pending_unrevealed = 0
    skipped_invalid = 0

    if sealed_dir.exists() and sealed_dir.is_dir():
        for manifest_file in sorted(sealed_dir.glob("*.json")):
            if not manifest_file.is_file():
                continue
            try:
                raw = json.loads(manifest_file.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                skipped_invalid += 1
                continue
            if _check_manifest_structure(raw) is not None:
                skipped_invalid += 1
                continue
            manifest = cast(Manifest, raw)
            reveal = _extract_valid_reveal(manifest)
            if reveal is not None:
                revealed_entries.append((manifest, reveal))
            elif manifest.get("reveal") is None:
                pending_unrevealed += 1
            else:
                skipped_invalid += 1

    revealed_entries.sort(key=lambda item: (item[0]["created_at"], item[0]["pair_id"]))
    pieces = sorted({item[0]["piece"] for item in revealed_entries})

    html_content = _build_report_html(
        title,
        revealed_entries,
        pending_unrevealed,
        pieces,
        blind_root,
        allow_live_fallback,
    )
    _atomic_write_text(output_path, html_content)

    return {
        "report_path": str(output_path),
        "revealed_count": len(revealed_entries),
        "pending_unrevealed": pending_unrevealed,
        "skipped_invalid": skipped_invalid,
        "pieces": pieces,
    }


def _cmd_report(args: argparse.Namespace) -> None:
    out_dir = Path(args.out_dir).expanduser().resolve()
    output_path = (
        Path(args.output).expanduser().resolve() if args.output else (out_dir / "report.html")
    )
    title = _sanitize_text(args.title, limit=200) or "Gauntlet Loop — Blind Evaluation Report"
    _emit(_generate_report(out_dir, output_path, title, bool(args.allow_live_fallback)))


def _cmd_clean(args: argparse.Namespace) -> None:
    out_dir = Path(args.out_dir).expanduser().resolve()
    report_file = out_dir / "report.html"
    if not args.keep_report and report_file.is_dir() and not report_file.is_symlink():
        _fail(f"Refusing to remove directory at {report_file}")

    needs_staging_guard = False
    for subdir_name in ("blind", "sealed"):
        target = out_dir / subdir_name
        if target.is_dir() and not target.is_symlink():
            try:
                if any(target.iterdir()):
                    needs_staging_guard = True
                    break
            except OSError:
                needs_staging_guard = True
                break

    if (
        not needs_staging_guard
        and not args.keep_report
        and report_file.is_file()
        and not report_file.is_symlink()
    ):
        needs_staging_guard = True

    if needs_staging_guard and not args.force and not _looks_like_gauntlet_staging_dir(out_dir):
        _fail(
            f"Refusing to clean unrecognized directory {out_dir}: staging marker not found (pass --force to override)."
        )

    cleaned: list[str] = []
    for subdir_name in ("blind", "sealed"):
        target = out_dir / subdir_name
        if target.exists() or target.is_symlink():
            try:
                _remove_path(target)
            except OSError as exc:
                _fail(f"Failed to clean {target}: {exc}")
            cleaned.append(str(target))

    if not args.keep_report:
        report_file = out_dir / "report.html"
        if report_file.exists() or report_file.is_symlink():
            if report_file.is_dir() and not report_file.is_symlink():
                _fail(f"Refusing to remove directory at {report_file}")
            try:
                report_file.unlink()
            except OSError as exc:
                _fail(f"Failed to clean {report_file}: {exc}")
            cleaned.append(str(report_file))

        marker_path = out_dir / _STAGING_MARKER
        if marker_path.is_file() or marker_path.is_symlink():
            try:
                marker_path.unlink()
            except OSError:
                pass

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
    reveal_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing reveal verdict on this manifest.",
    )
    reveal_parser.add_argument(
        "--update-report",
        action="store_true",
        help="Regenerate <out-dir>/report.html after recording the reveal for live post-reveal progress tracking.",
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
    report_parser.add_argument(
        "--allow-live-fallback",
        action="store_true",
        help="Read live source paths if a staged blind snapshot is missing.",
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
    clean_parser.add_argument(
        "--force",
        action="store_true",
        help="Clean non-empty blind/ or sealed/ directories even without a staging marker.",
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
