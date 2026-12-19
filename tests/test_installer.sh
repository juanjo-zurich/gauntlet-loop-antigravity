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

echo "PASS: all installer tests passed"
