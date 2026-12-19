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


if __name__ == "__main__":
    unittest.main()
