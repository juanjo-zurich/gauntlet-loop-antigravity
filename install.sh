#!/usr/bin/env bash
set -euo pipefail

REPO_SLUG="juanjo-zurich/gauntlet-loop-antigravity"
SKILL_NAME="gauntlet-loop"

MODE="global"
WORKSPACE_PATH=""
DEST_BASE=""
REF="main"
DRY_RUN=0
UNINSTALL=0

TMP_DL_DIR=""
TMP_STAGE_DIR=""

cleanup() {
  if [ -n "${TMP_DL_DIR}" ] && [ -d "${TMP_DL_DIR}" ]; then
    rm -rf "${TMP_DL_DIR}"
  fi
  if [ -n "${TMP_STAGE_DIR}" ] && [ -d "${TMP_STAGE_DIR}" ]; then
    rm -rf "${TMP_STAGE_DIR}"
  fi
}
trap cleanup EXIT

usage() {
  cat <<'EOF'
Usage: install.sh [OPTIONS]

Install or uninstall the gauntlet-loop skill for Google Antigravity.

Options:
  --global             Install globally to ~/.gemini/config/skills/gauntlet-loop
                       (or $ANTIGRAVITY_SKILLS_DIR/gauntlet-loop). Default.
  --workspace <path>   Install into <path>/.agents/skills/gauntlet-loop.
  --dest <path>        Install into <path>/gauntlet-loop.
  --ref <git-ref>      Branch or tag for remote GitHub install (default: main).
  --dry-run            Show planned operations without modifying files.
  --uninstall          Remove gauntlet-loop from the selected target directory.
  -h, --help           Show this help message and exit.

Examples:
  ./install.sh
  ./install.sh --workspace /path/to/project
  curl -fsSL https://raw.githubusercontent.com/juanjo-zurich/gauntlet-loop-antigravity/main/install.sh | bash
  curl -fsSL https://raw.githubusercontent.com/juanjo-zurich/gauntlet-loop-antigravity/main/install.sh | bash -s -- --workspace .
EOF
}

die() {
  printf 'Error: %s\n' "$1" >&2
  exit 1
}

require_value() {
  if [ "$#" -lt 2 ] || [ -z "$2" ]; then
    die "Option $1 requires a non-empty value."
  fi
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --global)
      MODE="global"
      shift
      ;;
    --workspace)
      require_value "$1" "${2:-}"
      MODE="workspace"
      WORKSPACE_PATH="$2"
      shift 2
      ;;
    --dest)
      require_value "$1" "${2:-}"
      MODE="dest"
      DEST_BASE="$2"
      shift 2
      ;;
    --ref)
      require_value "$1" "${2:-}"
      REF="$2"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --uninstall)
      UNINSTALL=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "Unknown option: $1 (use --help for usage)"
      ;;
  esac
done

case "${MODE}" in
  global)
    TARGET_BASE="${ANTIGRAVITY_SKILLS_DIR:-${HOME}/.gemini/config/skills}"
    ;;
  workspace)
    TARGET_BASE="${WORKSPACE_PATH%/}/.agents/skills"
    ;;
  dest)
    TARGET_BASE="${DEST_BASE%/}"
    ;;
  *)
    die "Invalid install mode: ${MODE}"
    ;;
esac

if [ -z "${TARGET_BASE}" ]; then
  die "Resolved target base directory is empty."
fi

TARGET_DIR="${TARGET_BASE}/${SKILL_NAME}"

if [ "${UNINSTALL}" -eq 1 ]; then
  if [ ! -e "${TARGET_DIR}" ] && [ ! -L "${TARGET_DIR}" ]; then
    printf 'Nothing to uninstall: %s does not exist.\n' "${TARGET_DIR}"
    exit 0
  fi
  if [ -L "${TARGET_DIR}" ]; then
    die "Refusing to delete symlink path: ${TARGET_DIR}"
  fi
  if [ ! -d "${TARGET_DIR}" ]; then
    die "Refusing to delete non-directory path: ${TARGET_DIR}"
  fi
  if [ ! -f "${TARGET_DIR}/SKILL.md" ]; then
    die "Refusing to delete ${TARGET_DIR}: SKILL.md not found (safety check)."
  fi
  if [ "${DRY_RUN}" -eq 1 ]; then
    printf '[dry-run] Would remove %s\n' "${TARGET_DIR}"
    exit 0
  fi
  rm -rf "${TARGET_DIR}"
  printf 'Uninstalled %s from %s\n' "${SKILL_NAME}" "${TARGET_DIR}"
  exit 0
fi

# Resolve source skill directory: local checkout first, remote GitHub tarball fallback.
SCRIPT_PATH="${BASH_SOURCE[0]:-}"
SOURCE_SKILL_DIR=""
SOURCE_LABEL=""

if [ -n "${SCRIPT_PATH}" ] && [ -f "${SCRIPT_PATH}" ]; then
  SCRIPT_DIR="$(cd "$(dirname "${SCRIPT_PATH}")" && pwd)"
  if [ -f "${SCRIPT_DIR}/skills/${SKILL_NAME}/SKILL.md" ]; then
    SOURCE_SKILL_DIR="${SCRIPT_DIR}/skills/${SKILL_NAME}"
    SOURCE_LABEL="local (${SOURCE_SKILL_DIR})"
  fi
fi

if [ -z "${SOURCE_SKILL_DIR}" ]; then
  if [ "${DRY_RUN}" -eq 1 ]; then
    printf '[dry-run] Would download https://github.com/%s (ref: %s)\n' "${REPO_SLUG}" "${REF}"
    printf '[dry-run] Would install %s into %s\n' "${SKILL_NAME}" "${TARGET_DIR}"
    exit 0
  fi

  command -v curl >/dev/null 2>&1 || die "curl is required for remote installation."
  command -v tar >/dev/null 2>&1 || die "tar is required for remote installation."

  TMP_DL_DIR="$(mktemp -d "${TMPDIR:-/tmp}/gauntlet-loop-dl.XXXXXX")"
  TARBALL="${TMP_DL_DIR}/repo.tar.gz"
  HEAD_URL="https://github.com/${REPO_SLUG}/archive/refs/heads/${REF}.tar.gz"
  TAG_URL="https://github.com/${REPO_SLUG}/archive/refs/tags/${REF}.tar.gz"

  printf 'Downloading %s (ref: %s)...\n' "${REPO_SLUG}" "${REF}"
  if ! curl -fsSL "${HEAD_URL}" -o "${TARBALL}"; then
    printf 'Branch ref not found, trying tag ref %s...\n' "${REF}"
    curl -fsSL "${TAG_URL}" -o "${TARBALL}" || die "Failed to download ${REPO_SLUG} at ref '${REF}'."
  fi

  tar -xzf "${TARBALL}" -C "${TMP_DL_DIR}"
  for candidate in "${TMP_DL_DIR}"/*/skills/"${SKILL_NAME}"; do
    if [ -f "${candidate}/SKILL.md" ]; then
      SOURCE_SKILL_DIR="${candidate}"
      break
    fi
  done
  [ -n "${SOURCE_SKILL_DIR}" ] || die "Downloaded archive does not contain skills/${SKILL_NAME}/SKILL.md."
  SOURCE_LABEL="github (${REPO_SLUG}@${REF})"
fi

if [ "${DRY_RUN}" -eq 1 ]; then
  printf '[dry-run] Source: %s\n' "${SOURCE_LABEL}"
  printf '[dry-run] Would ensure directory exists: %s\n' "${TARGET_BASE}"
  printf '[dry-run] Would atomically install %s into %s\n' "${SKILL_NAME}" "${TARGET_DIR}"
  printf '[dry-run] Would set executable bit on %s/scripts/blind_pair.py\n' "${TARGET_DIR}"
  exit 0
fi

mkdir -p "${TARGET_BASE}"
TMP_STAGE_DIR="$(mktemp -d "${TARGET_BASE}/.${SKILL_NAME}.tmp.XXXXXX")"

cp -R "${SOURCE_SKILL_DIR}/." "${TMP_STAGE_DIR}/"
if [ -f "${TMP_STAGE_DIR}/scripts/blind_pair.py" ]; then
  chmod +x "${TMP_STAGE_DIR}/scripts/blind_pair.py"
fi

# Pre-swap verification so a broken bundle never replaces a working install.
[ -f "${TMP_STAGE_DIR}/SKILL.md" ] || die "Verification failed: missing SKILL.md in staged bundle"
[ -f "${TMP_STAGE_DIR}/references/examples.md" ] || die "Verification failed: missing references/examples.md in staged bundle"
[ -x "${TMP_STAGE_DIR}/scripts/blind_pair.py" ] || die "Verification failed: scripts/blind_pair.py is not executable in staged bundle"

# Clean replace so stale files or broken symlinks from previous installs do not linger.
if [ -e "${TARGET_DIR}" ] || [ -L "${TARGET_DIR}" ]; then
  BACKUP_DIR="${TARGET_BASE}/.${SKILL_NAME}.bak.$$"
  rm -rf "${BACKUP_DIR}"
  mv "${TARGET_DIR}" "${BACKUP_DIR}"
  if ! mv "${TMP_STAGE_DIR}" "${TARGET_DIR}"; then
    mv "${BACKUP_DIR}" "${TARGET_DIR}"
    die "Failed to move staged skill into ${TARGET_DIR}; previous install restored."
  fi
  rm -rf "${BACKUP_DIR}"
else
  mv "${TMP_STAGE_DIR}" "${TARGET_DIR}"
fi
TMP_STAGE_DIR=""

printf 'Installed %s from %s\n' "${SKILL_NAME}" "${SOURCE_LABEL}"
printf 'Location: %s\n' "${TARGET_DIR}"
printf '\nNext step in Antigravity:\n'
printf '  /gauntlet-loop build a pricing page for my SaaS\n'
