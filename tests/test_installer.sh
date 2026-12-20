#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
INSTALLER="${REPO_ROOT}/install.sh"

TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/gauntlet-installer-test.XXXXXX")"
trap 'rm -rf "${TMP_ROOT}"' EXIT

FAKE_HOME="${TMP_ROOT}/my home"
FAKE_WS="${TMP_ROOT}/my workspace"
mkdir -p "${FAKE_HOME}" "${FAKE_WS}"

assert_eq() {
  local expected="$1"
  local actual="$2"
  local msg="$3"
  if [ "${expected}" != "${actual}" ]; then
    printf 'FAIL: %s (expected=%s actual=%s)\n' "${msg}" "${expected}" "${actual}" >&2
    exit 1
  fi
}

assert_file() {
  local path="$1"
  local msg="$2"
  if [ ! -f "${path}" ]; then
    printf 'FAIL: %s (missing file: %s)\n' "${msg}" "${path}" >&2
    exit 1
  fi
}

assert_exec() {
  local path="$1"
  local msg="$2"
  if [ ! -x "${path}" ]; then
    printf 'FAIL: %s (not executable: %s)\n' "${msg}" "${path}" >&2
    exit 1
  fi
}

assert_absent() {
  local path="$1"
  local msg="$2"
  if [ -e "${path}" ]; then
    printf 'FAIL: %s (should not exist: %s)\n' "${msg}" "${path}" >&2
    exit 1
  fi
}

echo "1. Test --dry-run does not create files"
HOME="${FAKE_HOME}" bash "${INSTALLER}" --global --dry-run >/dev/null
assert_absent "${FAKE_HOME}/.gemini/config/skills/gauntlet-loop" "dry-run must not create target"

echo "2. Test --global installs skill into HOME with spaces"
HOME="${FAKE_HOME}" bash "${INSTALLER}" --global >/dev/null
GLOBAL_TARGET="${FAKE_HOME}/.gemini/config/skills/gauntlet-loop"
assert_file "${GLOBAL_TARGET}/SKILL.md" "SKILL.md installed"
assert_file "${GLOBAL_TARGET}/references/examples.md" "examples.md installed"
assert_exec "${GLOBAL_TARGET}/scripts/blind_pair.py" "blind_pair.py executable"

echo "3. Test idempotent reinstall removes stale files"
touch "${GLOBAL_TARGET}/stale-old-file.txt"
HOME="${FAKE_HOME}" bash "${INSTALLER}" --global >/dev/null
assert_absent "${GLOBAL_TARGET}/stale-old-file.txt" "stale file removed on reinstall"
assert_file "${GLOBAL_TARGET}/SKILL.md" "SKILL.md intact after reinstall"

echo "4. Test --workspace installs into .agents/skills/gauntlet-loop"
bash "${INSTALLER}" --workspace "${FAKE_WS}" >/dev/null
WS_TARGET="${FAKE_WS}/.agents/skills/gauntlet-loop"
assert_file "${WS_TARGET}/SKILL.md" "workspace SKILL.md installed"
assert_exec "${WS_TARGET}/scripts/blind_pair.py" "workspace blind_pair.py executable"

echo "5. Test --uninstall removes valid skill installation"
bash "${INSTALLER}" --workspace "${FAKE_WS}" --uninstall >/dev/null
assert_absent "${WS_TARGET}" "workspace skill removed"

echo "6. Test --uninstall refuses to delete folder without SKILL.md"
UNRELATED_BASE="${TMP_ROOT}/unrelated"
mkdir -p "${UNRELATED_BASE}/gauntlet-loop"
touch "${UNRELATED_BASE}/gauntlet-loop/keep-me.txt"
set +e
bash "${INSTALLER}" --dest "${UNRELATED_BASE}" --uninstall >/dev/null 2>&1
UNSAFE_RC=$?
set -e
if [ "${UNSAFE_RC}" -eq 0 ]; then
  printf 'FAIL: uninstall should refuse deleting folder without SKILL.md\n' >&2
  exit 1
fi
assert_file "${UNRELATED_BASE}/gauntlet-loop/keep-me.txt" "unrelated folder preserved"

echo "7. Test invalid flag exits non-zero"
set +e
bash "${INSTALLER}" --not-a-real-flag >/dev/null 2>&1
BAD_RC=$?
set -e
if [ "${BAD_RC}" -eq 0 ]; then
  printf 'FAIL: invalid flag should exit non-zero\n' >&2
  exit 1
fi

echo "8. Test broken symlink at target is cleanly replaced on install"
SYMLINK_BASE="${TMP_ROOT}/symlink-install"
mkdir -p "${SYMLINK_BASE}"
ln -s "${TMP_ROOT}/does-not-exist" "${SYMLINK_BASE}/gauntlet-loop"
bash "${INSTALLER}" --dest "${SYMLINK_BASE}" >/dev/null
if [ -L "${SYMLINK_BASE}/gauntlet-loop" ]; then
  printf 'FAIL: target should be a real directory, not a symlink after install\n' >&2
  exit 1
fi
assert_file "${SYMLINK_BASE}/gauntlet-loop/SKILL.md" "SKILL.md installed over broken symlink"

echo "9. Test --uninstall refuses to delete symlink path"
SYMLINK_UNINSTALL_BASE="${TMP_ROOT}/symlink-uninstall"
REAL_DIR="${TMP_ROOT}/real-target-dir"
mkdir -p "${SYMLINK_UNINSTALL_BASE}" "${REAL_DIR}"
touch "${REAL_DIR}/SKILL.md"
touch "${REAL_DIR}/keep-safe.txt"
ln -s "${REAL_DIR}" "${SYMLINK_UNINSTALL_BASE}/gauntlet-loop"
set +e
bash "${INSTALLER}" --dest "${SYMLINK_UNINSTALL_BASE}" --uninstall >/dev/null 2>&1
SYM_RC=$?
set -e
if [ "${SYM_RC}" -eq 0 ]; then
  printf 'FAIL: uninstall should refuse deleting symlink path\n' >&2
  exit 1
fi
if [ ! -L "${SYMLINK_UNINSTALL_BASE}/gauntlet-loop" ]; then
  printf 'FAIL: symlink should remain untouched when uninstall refuses\n' >&2
  exit 1
fi
assert_file "${REAL_DIR}/keep-safe.txt" "symlink target contents preserved"

echo "10. Test --ref rejects path traversal and invalid characters"
for bad_ref in "../evil" "/main" "main?a=1" "bad ref" "heads/a..b" "main/" "." "./main" "a/./b" "a/."; do
  set +e
  bash "${INSTALLER}" --dest "${TMP_ROOT}/ref-check" --ref "${bad_ref}" --dry-run >/dev/null 2>&1
  REF_RC=$?
  set -e
  if [ "${REF_RC}" -eq 0 ]; then
    printf 'FAIL: invalid --ref should exit non-zero: %s\n' "${bad_ref}" >&2
    exit 1
  fi
done

echo "11. Test install refuses unrelated folder without SKILL.md unless --force"
OVERWRITE_BASE="${TMP_ROOT}/overwrite-guard"
mkdir -p "${OVERWRITE_BASE}/gauntlet-loop"
echo "preserve" > "${OVERWRITE_BASE}/gauntlet-loop/keep-me.txt"
set +e
bash "${INSTALLER}" --dest "${OVERWRITE_BASE}" >/dev/null 2>&1
GUARD_RC=$?
set -e
if [ "${GUARD_RC}" -eq 0 ]; then
  printf 'FAIL: install should refuse overwriting unrelated directory without --force\n' >&2
  exit 1
fi
assert_file "${OVERWRITE_BASE}/gauntlet-loop/keep-me.txt" "unrelated folder preserved on install"
bash "${INSTALLER}" --dest "${OVERWRITE_BASE}" --force >/dev/null
assert_absent "${OVERWRITE_BASE}/gauntlet-loop/keep-me.txt" "unrelated file replaced with --force"
assert_file "${OVERWRITE_BASE}/gauntlet-loop/SKILL.md" "SKILL.md installed with --force"

echo "12. Test local install excludes __pycache__, *.pyc, and .DS_Store"
FAKE_REPO="${TMP_ROOT}/fake-repo"
mkdir -p "${FAKE_REPO}"
cp "${INSTALLER}" "${FAKE_REPO}/install.sh"
cp -R "${REPO_ROOT}/skills" "${FAKE_REPO}/skills"
mkdir -p "${FAKE_REPO}/skills/gauntlet-loop/scripts/__pycache__"
touch "${FAKE_REPO}/skills/gauntlet-loop/scripts/__pycache__/blind_pair.cpython-315.pyc"
touch "${FAKE_REPO}/skills/gauntlet-loop/.DS_Store"
CLEAN_BASE="${TMP_ROOT}/clean-install"
bash "${FAKE_REPO}/install.sh" --dest "${CLEAN_BASE}" >/dev/null
assert_absent "${CLEAN_BASE}/gauntlet-loop/scripts/__pycache__" "__pycache__ excluded"
assert_absent "${CLEAN_BASE}/gauntlet-loop/.DS_Store" ".DS_Store excluded"
assert_file "${CLEAN_BASE}/gauntlet-loop/SKILL.md" "SKILL.md installed cleanly"

echo "13. Test ANTIGRAVITY_SKILLS_DIR override and empty HOME failure"
CUSTOM_SKILLS_DIR="${TMP_ROOT}/custom skills dir"
ANTIGRAVITY_SKILLS_DIR="${CUSTOM_SKILLS_DIR}" bash "${INSTALLER}" --global >/dev/null
assert_file "${CUSTOM_SKILLS_DIR}/gauntlet-loop/SKILL.md" "installed via ANTIGRAVITY_SKILLS_DIR"
set +e
env -i PATH="${PATH}" HOME="" bash "${INSTALLER}" --global >/dev/null 2>&1
NO_HOME_RC=$?
set -e
if [ "${NO_HOME_RC}" -eq 0 ]; then
  printf 'FAIL: empty HOME without ANTIGRAVITY_SKILLS_DIR should exit non-zero\n' >&2
  exit 1
fi

echo "14. Test require_value rejects flag-like values"
set +e
bash "${INSTALLER}" --workspace --dry-run >/dev/null 2>&1
FLAG_VAL_RC=$?
set -e
if [ "${FLAG_VAL_RC}" -eq 0 ]; then
  printf 'FAIL: --workspace --dry-run should exit non-zero\n' >&2
  exit 1
fi

echo "15. Test --uninstall --dry-run preserves install and missing target exits 0"
bash "${INSTALLER}" --dest "${CLEAN_BASE}" --uninstall --dry-run >/dev/null
assert_file "${CLEAN_BASE}/gauntlet-loop/SKILL.md" "uninstall --dry-run preserves SKILL.md"
bash "${INSTALLER}" --dest "${TMP_ROOT}/does-not-exist-uninstall" --uninstall >/dev/null

echo "16. Test install refuses valid symlink without --force and replaces safely with --force"
VALID_SYM_BASE="${TMP_ROOT}/valid-symlink-install"
VALID_SYM_TARGET="${TMP_ROOT}/valid-symlink-target"
mkdir -p "${VALID_SYM_BASE}" "${VALID_SYM_TARGET}"
echo "original-target" > "${VALID_SYM_TARGET}/keep-target.txt"
ln -s "${VALID_SYM_TARGET}" "${VALID_SYM_BASE}/gauntlet-loop"
set +e
bash "${INSTALLER}" --dest "${VALID_SYM_BASE}" >/dev/null 2>&1
VALID_SYM_RC=$?
set -e
if [ "${VALID_SYM_RC}" -eq 0 ]; then
  printf 'FAIL: install should refuse overwriting valid symlink without --force\n' >&2
  exit 1
fi
if [ ! -L "${VALID_SYM_BASE}/gauntlet-loop" ]; then
  printf 'FAIL: valid symlink should remain untouched without --force\n' >&2
  exit 1
fi
bash "${INSTALLER}" --dest "${VALID_SYM_BASE}" --force >/dev/null
if [ -L "${VALID_SYM_BASE}/gauntlet-loop" ]; then
  printf 'FAIL: valid symlink should be replaced with real directory under --force\n' >&2
  exit 1
fi
assert_file "${VALID_SYM_BASE}/gauntlet-loop/SKILL.md" "SKILL.md installed over valid symlink with --force"
assert_file "${VALID_SYM_TARGET}/keep-target.txt" "original symlink target contents preserved"

echo "PASS: all installer tests passed"
