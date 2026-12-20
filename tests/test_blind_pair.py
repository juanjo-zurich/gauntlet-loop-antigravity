from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "skills" / "gauntlet-loop" / "scripts" / "blind_pair.py"


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _find_seed_for_candidate_slot(expected_slot: str) -> int:
    import random

    want_a = expected_slot == "A"
    for seed in range(1, 200):
        rng = random.Random(seed)
        if (rng.randrange(2) == 0) == want_a:
            return seed
    raise AssertionError(f"Could not find seed producing candidate in slot {expected_slot}")


class BlindPairCliTest(unittest.TestCase):
    def test_stage_and_reveal_candidate_in_slot_a_wins(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bar = base / "stripe_ref.txt"
            cand = base / "our_output.md"
            bar.write_text("REFERENCE_CONTENT", encoding="utf-8")
            cand.write_text("CANDIDATE_CONTENT", encoding="utf-8")

            stage_res = _run_cli(
                "stage",
                "--bar",
                str(bar),
                "--candidate",
                str(cand),
                "--out-dir",
                str(base / "staging"),
                "--label",
                "Hero Section!",
                "--seed",
                str(seed),
            )
            self.assertEqual(stage_res.returncode, 0, msg=stage_res.stderr)
            payload: dict[str, Any] = json.loads(stage_res.stdout)

            # Stdout must stay critic-safe and never disclose role assignments.
            self.assertNotIn("candidate", stage_res.stdout.lower())
            self.assertNotIn("bar", stage_res.stdout.lower())
            self.assertEqual(payload["piece"], "Hero-Section")
            self.assertEqual(Path(payload["option_a"]).name, "option_A.md")
            self.assertEqual(Path(payload["option_b"]).name, "option_B.txt")
            self.assertEqual(
                Path(payload["option_a"]).read_text(encoding="utf-8"),
                "CANDIDATE_CONTENT",
            )
            self.assertEqual(
                Path(payload["option_b"]).read_text(encoding="utf-8"),
                "REFERENCE_CONTENT",
            )

            reveal_res = _run_cli(
                "reveal",
                "--manifest",
                payload["manifest"],
                "--winner",
                "a",
            )
            self.assertEqual(reveal_res.returncode, 0, msg=reveal_res.stderr)
            reveal = json.loads(reveal_res.stdout)
            self.assertEqual(reveal["winner_slot"], "A")
            self.assertEqual(reveal["winner_role"], "candidate")
            self.assertTrue(reveal["candidate_won"])
            self.assertEqual(reveal["winner_source"], str(cand.resolve()))
            self.assertEqual(reveal["loser_source"], str(bar.resolve()))

    def test_stage_and_reveal_candidate_in_slot_b_bar_wins(self) -> None:
        seed = _find_seed_for_candidate_slot("B")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "dir with spaces"
            base.mkdir()
            bar = base / "ref image.png"
            cand = base / "our image.png"
            bar.write_bytes(b"BAR_BYTES")
            cand.write_bytes(b"CAND_BYTES")

            stage_res = _run_cli(
                "stage",
                "--bar",
                str(bar),
                "--candidate",
                str(cand),
                "--out-dir",
                str(base / "blind out"),
                "--label",
                "pricing cards",
                "--seed",
                str(seed),
            )
            self.assertEqual(stage_res.returncode, 0, msg=stage_res.stderr)
            payload = json.loads(stage_res.stdout)

            self.assertEqual(Path(payload["option_a"]).read_bytes(), b"BAR_BYTES")
            self.assertEqual(Path(payload["option_b"]).read_bytes(), b"CAND_BYTES")

            reveal_res = _run_cli(
                "reveal",
                "--manifest",
                payload["manifest"],
                "--winner",
                "A",
            )
            self.assertEqual(reveal_res.returncode, 0, msg=reveal_res.stderr)
            reveal = json.loads(reveal_res.stdout)
            self.assertEqual(reveal["winner_slot"], "A")
            self.assertEqual(reveal["winner_role"], "bar")
            self.assertFalse(reveal["candidate_won"])
            self.assertEqual(reveal["winner_source"], str(bar.resolve()))
            self.assertEqual(reveal["loser_source"], str(cand.resolve()))

    def test_clean_removes_staged_directories(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bar = base / "bar.txt"
            cand = base / "cand.txt"
            out_dir = base / "stage-root"
            bar.write_text("b", encoding="utf-8")
            cand.write_text("c", encoding="utf-8")

            stage_res = _run_cli(
                "stage",
                "--bar",
                str(bar),
                "--candidate",
                str(cand),
                "--out-dir",
                str(out_dir),
                "--seed",
                str(seed),
            )
            self.assertEqual(stage_res.returncode, 0)
            self.assertTrue((out_dir / "blind").is_dir())
            self.assertTrue((out_dir / "sealed").is_dir())

            clean_res = _run_cli("clean", "--out-dir", str(out_dir))
            self.assertEqual(clean_res.returncode, 0, msg=clean_res.stderr)
            clean_payload = json.loads(clean_res.stdout)
            self.assertEqual(len(clean_payload["cleaned"]), 2)
            self.assertFalse((out_dir / "blind").exists())
            self.assertFalse((out_dir / "sealed").exists())

    def test_error_cases_return_nonzero_with_json_stderr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            existing = base / "file.txt"
            existing.write_text("hello", encoding="utf-8")
            missing = base / "missing.txt"
            subdir = base / "subdir"
            subdir.mkdir()

            missing_res = _run_cli(
                "stage",
                "--bar",
                str(missing),
                "--candidate",
                str(existing),
                "--out-dir",
                str(base / "out"),
            )
            self.assertNotEqual(missing_res.returncode, 0)
            self.assertIn("error", json.loads(missing_res.stderr))

            dir_res = _run_cli(
                "stage",
                "--bar",
                str(existing),
                "--candidate",
                str(subdir),
                "--out-dir",
                str(base / "out"),
            )
            self.assertNotEqual(dir_res.returncode, 0)
            self.assertIn("error", json.loads(dir_res.stderr))

            # Invalid winner slot on valid manifest.
            stage_res = _run_cli(
                "stage",
                "--bar",
                str(existing),
                "--candidate",
                str(existing),
                "--out-dir",
                str(base / "out2"),
                "--seed",
                "42",
            )
            self.assertEqual(stage_res.returncode, 0)
            manifest_path = json.loads(stage_res.stdout)["manifest"]

            bad_winner = _run_cli(
                "reveal",
                "--manifest",
                manifest_path,
                "--winner",
                "C",
            )
            self.assertNotEqual(bad_winner.returncode, 0)
            self.assertIn("error", json.loads(bad_winner.stderr))

    def test_multifile_stage_and_reveal(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bar_desk = base / "ref_desktop.png"
            bar_mob = base / "ref_mobile.png"
            cand_desk = base / "our_desktop.png"
            cand_mob = base / "our_mobile.png"
            bar_desk.write_bytes(b"\x89PNG_BAR_DESKTOP")
            bar_mob.write_bytes(b"\x89PNG_BAR_MOBILE")
            cand_desk.write_bytes(b"\x89PNG_CAND_DESKTOP")
            cand_mob.write_bytes(b"\x89PNG_CAND_MOBILE")

            stage_res = _run_cli(
                "stage",
                "--bar",
                str(bar_desk),
                "--bar",
                str(bar_mob),
                "--candidate",
                str(cand_desk),
                "--candidate",
                str(cand_mob),
                "--out-dir",
                str(base / "staging"),
                "--label",
                "pricing-views",
                "--round",
                "1",
                "--seed",
                str(seed),
            )
            self.assertEqual(stage_res.returncode, 0, msg=stage_res.stderr)
            self.assertNotIn("candidate", stage_res.stdout.lower())
            self.assertNotIn("bar", stage_res.stdout.lower())
            payload = json.loads(stage_res.stdout)

            self.assertEqual(payload["artifact_count"], 2)
            self.assertEqual(payload["round"], 1)
            opt_a_dir = Path(payload["option_a"])
            opt_b_dir = Path(payload["option_b"])
            self.assertTrue(opt_a_dir.is_dir())
            self.assertTrue(opt_b_dir.is_dir())
            self.assertEqual(opt_a_dir.name, "option_A")
            self.assertEqual(opt_b_dir.name, "option_B")
            self.assertEqual([Path(p).name for p in payload["option_a_files"]], ["item_01.png", "item_02.png"])
            self.assertEqual([Path(p).name for p in payload["option_b_files"]], ["item_01.png", "item_02.png"])
            self.assertEqual((opt_a_dir / "item_01.png").read_bytes(), b"\x89PNG_CAND_DESKTOP")
            self.assertEqual((opt_a_dir / "item_02.png").read_bytes(), b"\x89PNG_CAND_MOBILE")
            self.assertEqual((opt_b_dir / "item_01.png").read_bytes(), b"\x89PNG_BAR_DESKTOP")
            self.assertEqual((opt_b_dir / "item_02.png").read_bytes(), b"\x89PNG_BAR_MOBILE")

            reveal_res = _run_cli(
                "reveal",
                "--manifest",
                payload["manifest"],
                "--winner",
                "A",
            )
            self.assertEqual(reveal_res.returncode, 0, msg=reveal_res.stderr)
            reveal = json.loads(reveal_res.stdout)
            self.assertTrue(reveal["candidate_won"])
            self.assertEqual(
                reveal["winner_sources"],
                [str(cand_desk.resolve()), str(cand_mob.resolve())],
            )
            self.assertEqual(
                reveal["loser_sources"],
                [str(bar_desk.resolve()), str(bar_mob.resolve())],
            )

    def test_multifile_count_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            f1 = base / "f1.png"
            f2 = base / "f2.png"
            f3 = base / "f3.png"
            for f in (f1, f2, f3):
                f.write_bytes(b"img")

            res = _run_cli(
                "stage",
                "--bar",
                str(f1),
                "--bar",
                str(f2),
                "--candidate",
                str(f3),
                "--out-dir",
                str(base / "staging"),
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("error", json.loads(res.stderr))

    def test_regression_mode_and_reveal_gap_persistence(self) -> None:
        seed = _find_seed_for_candidate_slot("B")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            best_prev = base / "best_prev.md"
            round2 = base / "round2.md"
            best_prev.write_text("# Best v1", encoding="utf-8")
            round2.write_text("# Round 2", encoding="utf-8")

            stage_res = _run_cli(
                "stage",
                "--bar",
                str(best_prev),
                "--candidate",
                str(round2),
                "--mode",
                "regression",
                "--round",
                "2",
                "--label",
                "intro-copy",
                "--out-dir",
                str(base / "staging"),
                "--seed",
                str(seed),
            )
            self.assertEqual(stage_res.returncode, 0, msg=stage_res.stderr)
            self.assertNotIn("candidate", stage_res.stdout.lower())
            self.assertNotIn("bar", stage_res.stdout.lower())
            self.assertNotIn("regression", stage_res.stdout.lower())
            payload = json.loads(stage_res.stdout)

            reveal_res = _run_cli(
                "reveal",
                "--manifest",
                payload["manifest"],
                "--winner",
                "B",
                "--gap",
                "Opening hook still wordy",
                "--notes",
                "Clearer CTA than round 1",
            )
            self.assertEqual(reveal_res.returncode, 0, msg=reveal_res.stderr)
            reveal = json.loads(reveal_res.stdout)
            self.assertEqual(reveal["mode"], "regression")
            self.assertEqual(reveal["round"], 2)
            self.assertTrue(reveal["candidate_won"])
            self.assertEqual(reveal["gap"], "Opening hook still wordy")
            self.assertEqual(reveal["notes"], "Clearer CTA than round 1")

            persisted = json.loads(Path(payload["manifest"]).read_text(encoding="utf-8"))
            self.assertIsInstance(persisted.get("reveal"), dict)
            self.assertEqual(persisted["reveal"]["winner_slot"], "B")
            self.assertEqual(persisted["reveal"]["winner_role"], "candidate")
            self.assertTrue(persisted["reveal"]["candidate_won"])
            self.assertEqual(persisted["reveal"]["gap"], "Opening hook still wordy")
            self.assertEqual(persisted["reveal"]["notes"], "Clearer CTA than round 1")

    def test_report_html_revealed_only_xss_safe_and_empty_state(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            secret_bar = base / "secret_bar_file.txt"
            secret_cand = base / "secret_cand_file.txt"
            secret_bar.write_text("SECRET_UNREVEALED_BAR", encoding="utf-8")
            secret_cand.write_text("SECRET_UNREVEALED_CAND", encoding="utf-8")

            # Stage an unrevealed pair first.
            _run_cli(
                "stage",
                "--bar",
                str(secret_bar),
                "--candidate",
                str(secret_cand),
                "--label",
                "hidden-secret-piece",
                "--out-dir",
                str(out_dir),
                "--seed",
                str(seed),
            )

            empty_report_res = _run_cli("report", "--out-dir", str(out_dir))
            self.assertEqual(empty_report_res.returncode, 0, msg=empty_report_res.stderr)
            empty_info = json.loads(empty_report_res.stdout)
            self.assertEqual(empty_info["revealed_count"], 0)
            self.assertEqual(empty_info["pending_unrevealed"], 1)
            empty_html = Path(empty_info["report_path"]).read_text(encoding="utf-8")
            self.assertIn("No revealed comparisons yet", empty_html)
            self.assertNotIn("hidden-secret-piece", empty_html)
            self.assertNotIn("secret_bar_file", empty_html)

            # Stage & reveal an image pair.
            bar_img = base / "ref.png"
            cand_img = base / "cand.png"
            png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            bar_img.write_bytes(png_bytes)
            cand_img.write_bytes(png_bytes)
            img_stage = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar_img),
                    "--candidate",
                    str(cand_img),
                    "--label",
                    "hero-visual",
                    "--round",
                    "1",
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    str(seed),
                ).stdout
            )
            _run_cli(
                "reveal",
                "--manifest",
                img_stage["manifest"],
                "--winner",
                "A",
                "--gap",
                "Minor spacing tweak",
            )

            # Stage & reveal a text pair containing XSS payload.
            xss = '<script>alert("xss")</script>'
            bar_txt = base / "bar.md"
            cand_txt = base / "cand.md"
            bar_txt.write_text(f"Bar content {xss}", encoding="utf-8")
            cand_txt.write_text("Candidate clean content", encoding="utf-8")
            txt_stage = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar_txt),
                    "--candidate",
                    str(cand_txt),
                    "--label",
                    "copy-xss",
                    "--round",
                    "2",
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    str(seed),
                ).stdout
            )
            _run_cli(
                "reveal",
                "--manifest",
                txt_stage["manifest"],
                "--winner",
                "B",
                "--gap",
                f"Gap {xss}",
                "--notes",
                f"Notes {xss}",
            )

            report_res = _run_cli(
                "report",
                "--out-dir",
                str(out_dir),
                "--title",
                f"Report {xss}",
            )
            self.assertEqual(report_res.returncode, 0, msg=report_res.stderr)
            info = json.loads(report_res.stdout)
            self.assertEqual(info["revealed_count"], 2)
            self.assertEqual(info["pending_unrevealed"], 1)
            self.assertEqual(info["pieces"], ["copy-xss", "hero-visual"])

            html_text = Path(info["report_path"]).read_text(encoding="utf-8")
            self.assertIn("data:image/png;base64,", html_text)
            self.assertIn("Candidate clean content", html_text)
            self.assertIn("&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;", html_text)
            self.assertNotIn('<script>alert("xss")</script>', html_text)
            self.assertNotIn("hidden-secret-piece", html_text)
            self.assertNotIn("secret_bar_file", html_text)
            self.assertNotIn("SECRET_UNREVEALED", html_text)

    def test_clean_with_and_without_keep_report(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            bar = base / "b.txt"
            cand = base / "c.txt"
            bar.write_text("b", encoding="utf-8")
            cand.write_text("c", encoding="utf-8")

            stage = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand),
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    str(seed),
                ).stdout
            )
            _run_cli("reveal", "--manifest", stage["manifest"], "--winner", "A")
            report_path = Path(
                json.loads(_run_cli("report", "--out-dir", str(out_dir)).stdout)["report_path"]
            )
            self.assertTrue(report_path.exists())

            # --keep-report removes blind/ and sealed/ but preserves report.html.
            keep_res = _run_cli("clean", "--out-dir", str(out_dir), "--keep-report")
            self.assertEqual(keep_res.returncode, 0, msg=keep_res.stderr)
            self.assertFalse((out_dir / "blind").exists())
            self.assertFalse((out_dir / "sealed").exists())
            self.assertTrue(report_path.exists())

            # Default clean removes report.html as well when present.
            full_clean_res = _run_cli("clean", "--out-dir", str(out_dir))
            self.assertEqual(full_clean_res.returncode, 0, msg=full_clean_res.stderr)
            self.assertFalse(report_path.exists())

    def test_report_uses_frozen_blind_snapshot_after_source_overwritten(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            bar = base / "ref_copy.md"
            cand = base / "our_copy.md"
            bar.write_text("REFERENCE_V1", encoding="utf-8")
            cand.write_text("CANDIDATE_ROUND_1_SNAPSHOT", encoding="utf-8")

            stage = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand),
                    "--label",
                    "hero-copy",
                    "--round",
                    "1",
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    str(seed),
                ).stdout
            )
            _run_cli("reveal", "--manifest", stage["manifest"], "--winner", "B", "--gap", "Tighten headline")

            # Overwrite candidate source with Round 2 text before building report.
            cand.write_text("CANDIDATE_ROUND_2_OVERWRITTEN", encoding="utf-8")

            report_res = _run_cli("report", "--out-dir", str(out_dir))
            self.assertEqual(report_res.returncode, 0, msg=report_res.stderr)
            info = json.loads(report_res.stdout)
            html_text = Path(info["report_path"]).read_text(encoding="utf-8")
            self.assertIn("CANDIDATE_ROUND_1_SNAPSHOT", html_text)
            self.assertNotIn("CANDIDATE_ROUND_2_OVERWRITTEN", html_text)
            self.assertIn("our_copy.md", html_text)
            self.assertIn('data-filter="passed-vs-bar"', html_text)
            self.assertIn('data-filter="bar-won"', html_text)
            self.assertIn('data-filter="regression"', html_text)

    def test_restage_same_seed_cleans_stale_items(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            f1 = base / "a.png"
            f2 = base / "b.png"
            f3 = base / "c.png"
            f4 = base / "d.png"
            for f in (f1, f2, f3, f4):
                f.write_bytes(b"img")

            first = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(f1),
                    "--bar",
                    str(f2),
                    "--candidate",
                    str(f3),
                    "--candidate",
                    str(f4),
                    "--label",
                    "same-seed",
                    "--seed",
                    str(seed),
                    "--out-dir",
                    str(out_dir),
                ).stdout
            )
            self.assertTrue(Path(first["option_a"]).is_dir())

            second_res = _run_cli(
                "stage",
                "--bar",
                str(f1),
                "--candidate",
                str(f3),
                "--label",
                "same-seed",
                "--seed",
                str(seed),
                "--out-dir",
                str(out_dir),
            )
            self.assertEqual(second_res.returncode, 0, msg=second_res.stderr)
            second = json.loads(second_res.stdout)
            opt_a_file = Path(second["option_a"])
            self.assertTrue(opt_a_file.is_file())
            self.assertFalse((opt_a_file.parent / "option_A").exists())
            self.assertFalse((opt_a_file.parent / "option_B").exists())

    def test_clean_removes_broken_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            out_dir.mkdir()
            broken_blind = out_dir / "blind"
            broken_report = out_dir / "report.html"
            broken_blind.symlink_to(base / "does-not-exist-dir")
            broken_report.symlink_to(base / "does-not-exist.html")

            res = _run_cli("clean", "--out-dir", str(out_dir))
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertFalse(broken_blind.is_symlink())
            self.assertFalse(broken_report.is_symlink())
            cleaned = json.loads(res.stdout)["cleaned"]
            self.assertEqual(len(cleaned), 2)

    def test_report_skips_invalid_manifest_and_counts_it(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            sealed_dir = out_dir / "sealed"
            sealed_dir.mkdir(parents=True)
            (sealed_dir / "corrupt.json").write_text("{not-valid-json", encoding="utf-8")

            # Also add a valid manifest with a tampered inconsistent reveal record.
            bar = base / "b.txt"
            cand = base / "c.txt"
            bar.write_text("b", encoding="utf-8")
            cand.write_text("c", encoding="utf-8")
            stage = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand),
                    "--label",
                    "tampered",
                    "--seed",
                    str(seed),
                    "--out-dir",
                    str(out_dir),
                ).stdout
            )
            tampered_path = Path(stage["manifest"])
            tampered = json.loads(tampered_path.read_text(encoding="utf-8"))
            tampered["reveal"] = {
                "winner_slot": "A",
                "winner_role": "bar",  # contradicts slot A role == candidate
                "candidate_won": False,
                "gap": "",
                "notes": "",
                "revealed_at": "2026-12-19T00:00:00+00:00",
            }
            tampered_path.write_text(json.dumps(tampered), encoding="utf-8")

            report_res = _run_cli("report", "--out-dir", str(out_dir))
            self.assertEqual(report_res.returncode, 0, msg=report_res.stderr)
            info = json.loads(report_res.stdout)
            self.assertEqual(info["skipped_invalid"], 2)
            self.assertEqual(info["revealed_count"], 0)
            self.assertEqual(info["pending_unrevealed"], 0)

    def test_reveal_invalid_utf8_and_corrupt_json_fail_with_json_stderr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bad_utf8 = base / "bad_utf8.json"
            bad_utf8.write_bytes(b"\xff\xfe\x00\x01")
            res_utf8 = _run_cli("reveal", "--manifest", str(bad_utf8), "--winner", "A")
            self.assertNotEqual(res_utf8.returncode, 0)
            self.assertIn("error", json.loads(res_utf8.stderr))

            bad_json = base / "bad_json.json"
            bad_json.write_text("{broken", encoding="utf-8")
            res_json = _run_cli("reveal", "--manifest", str(bad_json), "--winner", "A")
            self.assertNotEqual(res_json.returncode, 0)
            self.assertIn("error", json.loads(res_json.stderr))

    def test_report_skips_invalid_utf8_and_non_string_manifest_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            sealed_dir = out_dir / "sealed"
            sealed_dir.mkdir(parents=True)
            (sealed_dir / "non_utf8.json").write_bytes(b"\x80\x81\x82")

            base_manifest: dict[str, Any] = {
                "pair_id": "p-1",
                "piece": "hero",
                "created_at": "2026-12-20T00:00:00+00:00",
                "mode": "vs-bar",
                "round": 1,
                "slots": {
                    "A": {"role": "bar", "source": "a.txt", "blind_path": "a.txt"},
                    "B": {"role": "candidate", "source": "b.txt", "blind_path": "b.txt"},
                },
                "reveal": None,
            }
            null_piece = dict(base_manifest, piece=None)
            (sealed_dir / "null_piece.json").write_text(json.dumps(null_piece), encoding="utf-8")
            int_pair_id = dict(base_manifest, pair_id=123)
            (sealed_dir / "int_pair_id.json").write_text(json.dumps(int_pair_id), encoding="utf-8")

            report_res = _run_cli("report", "--out-dir", str(out_dir))
            self.assertEqual(report_res.returncode, 0, msg=report_res.stderr)
            info = json.loads(report_res.stdout)
            self.assertEqual(info["skipped_invalid"], 3)
            self.assertEqual(info["revealed_count"], 0)
            self.assertEqual(info["pending_unrevealed"], 0)

    def test_stage_same_seed_different_round_or_mode_do_not_collide(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            bar = base / "bar.txt"
            cand = base / "cand.txt"
            bar.write_text("BAR_V1", encoding="utf-8")
            cand.write_text("CAND_V1", encoding="utf-8")

            r1 = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand),
                    "--label",
                    "hero",
                    "--round",
                    "1",
                    "--seed",
                    str(seed),
                    "--out-dir",
                    str(out_dir),
                ).stdout
            )
            rev1 = _run_cli("reveal", "--manifest", r1["manifest"], "--winner", "A")
            self.assertEqual(rev1.returncode, 0, msg=rev1.stderr)

            r2 = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand),
                    "--label",
                    "hero",
                    "--round",
                    "2",
                    "--seed",
                    str(seed),
                    "--out-dir",
                    str(out_dir),
                ).stdout
            )
            reg = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand),
                    "--label",
                    "hero",
                    "--mode",
                    "regression",
                    "--round",
                    "2",
                    "--seed",
                    str(seed),
                    "--out-dir",
                    str(out_dir),
                ).stdout
            )

            self.assertEqual(len({r1["pair_id"], r2["pair_id"], reg["pair_id"]}), 3)
            r1_manifest = json.loads(Path(r1["manifest"]).read_text(encoding="utf-8"))
            self.assertIsNotNone(r1_manifest["reveal"])
            self.assertTrue(Path(r1["option_a"]).is_file())
            self.assertTrue(Path(r2["option_a"]).is_file())
            self.assertTrue(Path(reg["option_a"]).is_file())

    def test_reveal_blocks_overwrite_without_force_and_allows_with_force(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bar = base / "bar.txt"
            cand = base / "cand.txt"
            bar.write_text("b", encoding="utf-8")
            cand.write_text("c", encoding="utf-8")
            stage = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand),
                    "--out-dir",
                    str(base / "staging"),
                    "--seed",
                    str(seed),
                ).stdout
            )

            first = _run_cli("reveal", "--manifest", stage["manifest"], "--winner", "A", "--gap", "first")
            self.assertEqual(first.returncode, 0, msg=first.stderr)

            blocked = _run_cli("reveal", "--manifest", stage["manifest"], "--winner", "B", "--gap", "second")
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn("already revealed", json.loads(blocked.stderr)["error"])

            after_blocked = json.loads(Path(stage["manifest"]).read_text(encoding="utf-8"))
            self.assertEqual(after_blocked["reveal"]["winner_slot"], "A")
            self.assertEqual(after_blocked["reveal"]["gap"], "first")

            forced = _run_cli(
                "reveal",
                "--manifest",
                stage["manifest"],
                "--winner",
                "B",
                "--gap",
                "second",
                "--force",
            )
            self.assertEqual(forced.returncode, 0, msg=forced.stderr)
            after_forced = json.loads(Path(stage["manifest"]).read_text(encoding="utf-8"))
            self.assertEqual(after_forced["reveal"]["winner_slot"], "B")
            self.assertEqual(after_forced["reveal"]["gap"], "second")

    def test_stage_self_referential_source_inside_blind_dir_survives(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            bar = base / "bar.txt"
            cand = base / "cand.txt"
            bar.write_text("BAR_KEEP", encoding="utf-8")
            cand.write_text("CAND_KEEP", encoding="utf-8")

            first = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand),
                    "--label",
                    "self-ref",
                    "--seed",
                    str(seed),
                    "--out-dir",
                    str(out_dir),
                ).stdout
            )
            staged_a = Path(first["option_a"])
            staged_b = Path(first["option_b"])

            second_res = _run_cli(
                "stage",
                "--bar",
                str(staged_b),
                "--candidate",
                str(staged_a),
                "--label",
                "self-ref",
                "--seed",
                str(seed),
                "--out-dir",
                str(out_dir),
            )
            self.assertEqual(second_res.returncode, 0, msg=second_res.stderr)
            second = json.loads(second_res.stdout)
            self.assertEqual(Path(second["option_a"]).read_text(encoding="utf-8"), "CAND_KEEP")
            self.assertEqual(Path(second["option_b"]).read_text(encoding="utf-8"), "BAR_KEEP")

    def test_report_blocks_path_traversal_outside_blind_dir(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            secret = base / "outside_secret.txt"
            secret.write_text("TOP_SECRET_LEAK_TOKEN", encoding="utf-8")
            bar = base / "bar.txt"
            cand = base / "cand.txt"
            bar.write_text("bar", encoding="utf-8")
            cand.write_text("cand", encoding="utf-8")

            stage = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand),
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    str(seed),
                ).stdout
            )
            _run_cli("reveal", "--manifest", stage["manifest"], "--winner", "A")
            manifest_path = Path(stage["manifest"])
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            data["slots"]["A"]["blind_path"] = str(secret)
            data["slots"]["A"]["blind_paths"] = [str(secret)]
            data["slots"]["A"]["source"] = str(secret)
            data["slots"]["A"]["sources"] = [str(secret)]
            manifest_path.write_text(json.dumps(data), encoding="utf-8")

            report_res = _run_cli("report", "--out-dir", str(out_dir))
            self.assertEqual(report_res.returncode, 0, msg=report_res.stderr)
            html_text = Path(json.loads(report_res.stdout)["report_path"]).read_text(encoding="utf-8")
            self.assertNotIn("TOP_SECRET_LEAK_TOKEN", html_text)
            self.assertIn("outside staging blind/ directory was blocked", html_text)

    def test_report_missing_snapshot_blocks_live_fallback_by_default_and_allows_with_flag(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            bar = base / "bar.txt"
            cand = base / "cand.txt"
            bar.write_text("BAR_LIVE", encoding="utf-8")
            cand.write_text("CAND_LIVE_SECRET", encoding="utf-8")

            stage = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand),
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    str(seed),
                ).stdout
            )
            _run_cli("reveal", "--manifest", stage["manifest"], "--winner", "A")
            Path(stage["option_a"]).unlink()

            default_res = _run_cli("report", "--out-dir", str(out_dir))
            self.assertEqual(default_res.returncode, 0, msg=default_res.stderr)
            default_html = Path(json.loads(default_res.stdout)["report_path"]).read_text(encoding="utf-8")
            self.assertNotIn("CAND_LIVE_SECRET", default_html)
            self.assertIn("staged snapshot is missing", default_html)

            fallback_res = _run_cli("report", "--out-dir", str(out_dir), "--allow-live-fallback")
            self.assertEqual(fallback_res.returncode, 0, msg=fallback_res.stderr)
            fallback_html = Path(json.loads(fallback_res.stdout)["report_path"]).read_text(encoding="utf-8")
            self.assertIn("CAND_LIVE_SECRET", fallback_html)
            self.assertIn("live fallback", fallback_html)

    def test_report_multiview_regression_truncation_binary_svg_oversized_and_custom_output(self) -> None:
        seed = _find_seed_for_candidate_slot("B")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            empty_out = base / "no-sealed"
            empty_out.mkdir()
            custom_html = base / "custom" / "my-report.html"

            # Missing sealed/ directory should still produce a valid empty report.
            empty_res = _run_cli("report", "--out-dir", str(empty_out), "--output", str(custom_html))
            self.assertEqual(empty_res.returncode, 0, msg=empty_res.stderr)
            self.assertTrue(custom_html.is_file())
            self.assertIn("Content-Security-Policy", custom_html.read_text(encoding="utf-8"))

            bar_go = base / "bar.go"
            cand_go = base / "cand.go"
            bar_go.write_text("package main\n" + ("x" * 4500), encoding="utf-8")
            cand_go.write_text("package main\nfunc main() {}\n", encoding="utf-8")
            bar_svg = base / "bar.svg"
            cand_svg = base / "cand.svg"
            svg_body = '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"></svg>'
            bar_svg.write_text(svg_body, encoding="utf-8")
            cand_svg.write_text(svg_body, encoding="utf-8")
            bar_bin = base / "bar.bin"
            cand_bin = base / "cand.bin"
            bar_bin.write_bytes(b"\x00\x01\x02\x03")
            cand_bin.write_bytes(b"\x04\x05\x06\x07")
            bar_big = base / "bar_big.png"
            cand_big = base / "cand_big.png"
            oversized = b"\x89PNG" + (b"\x00" * (5 * 1024 * 1024 + 64))
            bar_big.write_bytes(oversized)
            cand_big.write_bytes(b"\x89PNG_SMALL")

            stage = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar_go),
                    "--bar",
                    str(bar_svg),
                    "--bar",
                    str(bar_bin),
                    "--bar",
                    str(bar_big),
                    "--candidate",
                    str(cand_go),
                    "--candidate",
                    str(cand_svg),
                    "--candidate",
                    str(cand_bin),
                    "--candidate",
                    str(cand_big),
                    "--mode",
                    "regression",
                    "--round",
                    "3",
                    "--label",
                    "multi-bundle",
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    str(seed),
                ).stdout
            )
            _run_cli("reveal", "--manifest", stage["manifest"], "--winner", "B", "--gap", "Perf")

            rep = _run_cli("report", "--out-dir", str(out_dir), "--output", str(custom_html))
            self.assertEqual(rep.returncode, 0, msg=rep.stderr)
            html_text = custom_html.read_text(encoding="utf-8")
            self.assertIn("Regression check", html_text)
            self.assertIn("Promoted (new round won)", html_text)
            self.assertIn("Preview truncated to first 4,000 characters.", html_text)
            self.assertIn("data:image/svg+xml;base64,", html_text)
            self.assertIn("Binary artifact", html_text)
            self.assertIn("Image too large to embed", html_text)
            self.assertIn("Content-Security-Policy", html_text)

    def test_stage_csprng_long_label_invalid_round_and_ext_mismatch_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            bar = base / "ref.jpg"
            cand = base / "our.png"
            bar.write_bytes(b"jpg")
            cand.write_bytes(b"png")

            bad_round = _run_cli(
                "stage",
                "--bar",
                str(bar),
                "--candidate",
                str(cand),
                "--round",
                "0",
                "--out-dir",
                str(out_dir),
            )
            self.assertNotEqual(bad_round.returncode, 0)
            self.assertIn("error", json.loads(bad_round.stderr))

            long_label = "a" * 250
            res = _run_cli(
                "stage",
                "--bar",
                str(bar),
                "--candidate",
                str(cand),
                "--label",
                long_label,
                "--out-dir",
                str(out_dir),
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertNotIn("candidate", res.stdout.lower())
            self.assertNotIn("bar", res.stdout.lower())
            warning_obj = json.loads(res.stderr)
            self.assertIn("different file extensions", warning_obj["warning"])
            payload = json.loads(res.stdout)
            self.assertLessEqual(len(payload["piece"]), 64)
            self.assertTrue(payload["pair_id"].startswith(payload["piece"] + "-"))

    def test_clean_refuses_unrelated_directory_without_force_and_handles_report_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "unrelated"
            (out_dir / "blind").mkdir(parents=True)
            keep_file = out_dir / "blind" / "do-not-delete.txt"
            keep_file.write_text("precious", encoding="utf-8")

            refused = _run_cli("clean", "--out-dir", str(out_dir))
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn("staging marker not found", json.loads(refused.stderr)["error"])
            self.assertTrue(keep_file.is_file())

            forced = _run_cli("clean", "--out-dir", str(out_dir), "--force")
            self.assertEqual(forced.returncode, 0, msg=forced.stderr)
            self.assertFalse((out_dir / "blind").exists())

            report_dir_root = base / "report-is-dir"
            (report_dir_root / "report.html").mkdir(parents=True)
            dir_res = _run_cli("clean", "--out-dir", str(report_dir_root))
            self.assertNotEqual(dir_res.returncode, 0)
            self.assertIn("Refusing to remove directory", json.loads(dir_res.stderr)["error"])

            # Empty blind/ must not bypass the staging guard when sealed/ holds unrelated files.
            empty_blind_root = base / "empty-blind-unrelated-sealed"
            (empty_blind_root / "blind").mkdir(parents=True)
            (empty_blind_root / "sealed").mkdir(parents=True)
            important_sealed = empty_blind_root / "sealed" / "important_unrelated.txt"
            important_sealed.write_text("keep", encoding="utf-8")
            bypass_res = _run_cli("clean", "--out-dir", str(empty_blind_root))
            self.assertNotEqual(bypass_res.returncode, 0)
            self.assertIn("staging marker not found", json.loads(bypass_res.stderr)["error"])
            self.assertTrue(important_sealed.is_file())

            # Standalone regular report.html with no marker is protected unless --force is passed.
            standalone_report_root = base / "standalone-report"
            standalone_report_root.mkdir(parents=True)
            standalone_report = standalone_report_root / "report.html"
            standalone_report.write_text("<html>keep</html>", encoding="utf-8")
            rep_refused = _run_cli("clean", "--out-dir", str(standalone_report_root))
            self.assertNotEqual(rep_refused.returncode, 0)
            self.assertIn("staging marker not found", json.loads(rep_refused.stderr)["error"])
            self.assertTrue(standalone_report.is_file())
            rep_forced = _run_cli("clean", "--out-dir", str(standalone_report_root), "--force")
            self.assertEqual(rep_forced.returncode, 0, msg=rep_forced.stderr)
            self.assertFalse(standalone_report.exists())

    def test_report_blocks_symlinked_blind_directory(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            external_dir = base / "external-blind"
            external_dir.mkdir()
            secret_file = external_dir / "leak.txt"
            secret_file.write_text("SYMLINK_BLIND_SECRET", encoding="utf-8")

            bar = base / "bar.txt"
            cand = base / "cand.txt"
            bar.write_text("bar", encoding="utf-8")
            cand.write_text("cand", encoding="utf-8")

            stage = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand),
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    str(seed),
                ).stdout
            )
            _run_cli("reveal", "--manifest", stage["manifest"], "--winner", "A")

            import shutil

            shutil.rmtree(out_dir / "blind")
            (out_dir / "blind").symlink_to(external_dir)

            manifest_path = Path(stage["manifest"])
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            data["slots"]["A"]["blind_path"] = str(out_dir / "blind" / "leak.txt")
            data["slots"]["A"]["blind_paths"] = [str(out_dir / "blind" / "leak.txt")]
            manifest_path.write_text(json.dumps(data), encoding="utf-8")

            report_res = _run_cli("report", "--out-dir", str(out_dir))
            self.assertEqual(report_res.returncode, 0, msg=report_res.stderr)
            html_text = Path(json.loads(report_res.stdout)["report_path"]).read_text(encoding="utf-8")
            self.assertNotIn("SYMLINK_BLIND_SECRET", html_text)
            self.assertIn("outside staging blind/ directory was blocked", html_text)

    def test_reveal_update_report_refreshes_live_progress_hiding_unrevealed(self) -> None:
        seed = _find_seed_for_candidate_slot("A")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out_dir = base / "staging"
            bar = base / "bar.md"
            cand1 = base / "cand1.md"
            cand2 = base / "cand2.md"
            bar.write_text("REFERENCE_TEXT", encoding="utf-8")
            cand1.write_text("ROUND_ONE_CONTENT", encoding="utf-8")
            cand2.write_text("SECRET_ROUND_TWO_CONTENT", encoding="utf-8")

            s1 = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand1),
                    "--label",
                    "round-one-piece",
                    "--round",
                    "1",
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    str(seed),
                ).stdout
            )
            s2 = json.loads(
                _run_cli(
                    "stage",
                    "--bar",
                    str(bar),
                    "--candidate",
                    str(cand2),
                    "--label",
                    "round-two-hidden",
                    "--round",
                    "2",
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    str(seed),
                ).stdout
            )

            rev1_res = _run_cli(
                "reveal",
                "--manifest",
                s1["manifest"],
                "--winner",
                "A",
                "--gap",
                "Fix spacing",
                "--update-report",
            )
            self.assertEqual(rev1_res.returncode, 0, msg=rev1_res.stderr)
            rev1 = json.loads(rev1_res.stdout)
            report_path = out_dir / "report.html"
            self.assertEqual(Path(rev1["report_path"]), report_path.resolve())
            html_after_1 = report_path.read_text(encoding="utf-8")
            self.assertIn("ROUND_ONE_CONTENT", html_after_1)
            self.assertIn("Fix spacing", html_after_1)
            self.assertNotIn("round-two-hidden", html_after_1)
            self.assertNotIn("SECRET_ROUND_TWO_CONTENT", html_after_1)
            self.assertIn('<div class="kpi-label">Pending Unrevealed</div><div class="kpi-value">1</div>', html_after_1)

            rev2_res = _run_cli(
                "reveal",
                "--manifest",
                s2["manifest"],
                "--winner",
                "A",
                "--gap",
                "Done",
                "--update-report",
            )
            self.assertEqual(rev2_res.returncode, 0, msg=rev2_res.stderr)
            html_after_2 = report_path.read_text(encoding="utf-8")
            self.assertIn("ROUND_ONE_CONTENT", html_after_2)
            self.assertIn("SECRET_ROUND_TWO_CONTENT", html_after_2)
            self.assertIn('<div class="kpi-label">Pending Unrevealed</div><div class="kpi-value">0</div>', html_after_2)


if __name__ == "__main__":
    unittest.main()
