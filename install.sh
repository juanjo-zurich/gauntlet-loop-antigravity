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
FORCE=0

TMP_DL_DIR=""
TMP_STAGE_DIR=""
BACKUP_PARENT=""
BACKUP_DIR=""
TARGET_DIR=""
SWAP_IN_PROGRESS=0

cleanup() {
  if [ "${SWAP_IN_PROGRESS}" -eq 1 ] && [ -n "${TARGET_DIR}" ] \
    && [ ! -e "${TARGET_DIR}" ] && [ ! -L "${TARGET_DIR}" ] \
    && [ -n "${BACKUP_DIR}" ] && { [ -e "${BACKUP_DIR}" ] || [ -L "${BACKUP_DIR}" ]; }; then
    mv -- "${BACKUP_DIR}" "${TARGET_DIR}" || true
  fi
  if [ -n "${BACKUP_PARENT}" ] && [ -d "${BACKUP_PARENT}" ]; then
    rm -rf -- "${BACKUP_PARENT}"
  fi
  if [ -n "${TMP_DL_DIR}" ] && [ -d "${TMP_DL_DIR}" ]; then
    rm -rf -- "${TMP_DL_DIR}"
  fi
  if [ -n "${TMP_STAGE_DIR}" ] && [ -d "${TMP_STAGE_DIR}" ]; then
    rm -rf -- "${TMP_STAGE_DIR}"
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
  --force              Allow overwriting an existing non-skill directory or symlink at the target path.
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
  case "$2" in
    -*)
      die "Option $1 requires a value, got flag '$2'."
      ;;
  esac
}

strip_trailing_slashes() {
  local val="$1"
  while [ "${#val}" -gt 1 ] && [ "${val%/}" != "${val}" ]; do
    val="${val%/}"
  done
  printf '%s' "${val}"
}

validate_ref() {
  local val="$1"
  local ref_re='^[A-Za-z0-9._/-]+$'
  if [ -z "${val}" ]; then
    die "Option --ref requires a non-empty git ref."
  fi
  if ! [[ "${val}" =~ ${ref_re} ]]; then
    die "Invalid --ref '${val}': only letters, digits, '.', '_', '/', and '-' are allowed."
  fi
  case "${val}" in
    -*|/*|*/|*..*|*//*)
      die "Invalid --ref '${val}': must not start/end with '/', start with '-', or contain '..' or '//'."
      ;;
    .|./*|*/./*|*/.)
      die "Invalid --ref '${val}': must not contain dot-only path segments ('.')."
      ;;
  esac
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
      validate_ref "$2"
      REF="$2"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --force)
      FORCE=1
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
    if [ -n "${ANTIGRAVITY_SKILLS_DIR:-}" ]; then
      TARGET_BASE="$(strip_trailing_slashes "${ANTIGRAVITY_SKILLS_DIR}")"
    elif [ -n "${HOME:-}" ]; then
      home_clean="$(strip_trailing_slashes "${HOME}")"
      if [ "${home_clean}" = "/" ]; then
        TARGET_BASE="/.gemini/config/skills"
      else
        TARGET_BASE="${home_clean}/.gemini/config/skills"
      fi
    else
      die "HOME is unset or empty; set HOME, ANTIGRAVITY_SKILLS_DIR, or pass --dest / --workspace."
    fi
    ;;
  workspace)
    ws_clean="$(strip_trailing_slashes "${WORKSPACE_PATH}")"
    if [ "${ws_clean}" = "/" ]; then
      TARGET_BASE="/.agents/skills"
    else
      TARGET_BASE="${ws_clean}/.agents/skills"
    fi
    ;;
  dest)
    TARGET_BASE="$(strip_trailing_slashes "${DEST_BASE}")"
    ;;
  *)
    die "Invalid install mode: ${MODE}"
    ;;
esac

if [ -z "${TARGET_BASE}" ]; then
  die "Resolved target base directory is empty."
fi

if [ "${TARGET_BASE}" = "/" ]; then
  TARGET_DIR="/${SKILL_NAME}"
else
  TARGET_DIR="${TARGET_BASE}/${SKILL_NAME}"
fi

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
  rm -rf -- "${TARGET_DIR}"
  printf 'Uninstalled %s from %s\n' "${SKILL_NAME}" "${TARGET_DIR}"
  exit 0
fi

# Validate target safety before downloading or staging files.
if [ -e "${TARGET_DIR}" ] || [ -L "${TARGET_DIR}" ]; then
  if [ -L "${TARGET_DIR}" ] && [ ! -e "${TARGET_DIR}" ]; then
    : # Broken symlink can always be replaced cleanly.
  elif [ "${FORCE}" -ne 1 ]; then
    if [ -L "${TARGET_DIR}" ]; then
      die "Refusing to overwrite symlink ${TARGET_DIR} without --force."
    fi
    if [ ! -d "${TARGET_DIR}" ]; then
      die "Refusing to overwrite non-directory ${TARGET_DIR} without --force."
    fi
    if [ ! -f "${TARGET_DIR}/SKILL.md" ]; then
      die "Refusing to overwrite ${TARGET_DIR}: SKILL.md not found (pass --force to override)."
    fi
  fi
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
  validate_ref "${REF}"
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

mkdir -p -- "${TARGET_BASE}"
TMP_STAGE_DIR="$(mktemp -d "${TARGET_BASE}/.${SKILL_NAME}.tmp.XXXXXX")"

cp -R -- "${SOURCE_SKILL_DIR}/." "${TMP_STAGE_DIR}/"
find "${TMP_STAGE_DIR}" \( -name '__pycache__' -o -name '.DS_Store' -o -name '*.pyc' -o -name '*.pyo' \) -exec rm -rf -- {} +
if [ -f "${TMP_STAGE_DIR}/scripts/blind_pair.py" ]; then
  chmod +x "${TMP_STAGE_DIR}/scripts/blind_pair.py"
fi

# Pre-swap verification so a broken bundle never replaces a working install.
[ -f "${TMP_STAGE_DIR}/SKILL.md" ] || die "Verification failed: missing SKILL.md in staged bundle"
[ -f "${TMP_STAGE_DIR}/references/examples.md" ] || die "Verification failed: missing references/examples.md in staged bundle"
[ -x "${TMP_STAGE_DIR}/scripts/blind_pair.py" ] || die "Verification failed: scripts/blind_pair.py is not executable in staged bundle"

# Clean replace so stale files or broken symlinks from previous installs do not linger.
if [ -e "${TARGET_DIR}" ] || [ -L "${TARGET_DIR}" ]; then
  BACKUP_PARENT="$(mktemp -d "${TARGET_BASE}/.${SKILL_NAME}.bak.XXXXXX")"
  BACKUP_DIR="${BACKUP_PARENT}/${SKILL_NAME}"
  SWAP_IN_PROGRESS=1
  mv -- "${TARGET_DIR}" "${BACKUP_DIR}"
  if ! mv -- "${TMP_STAGE_DIR}" "${TARGET_DIR}"; then
    mv -- "${BACKUP_DIR}" "${TARGET_DIR}"
    SWAP_IN_PROGRESS=0
    die "Failed to move staged skill into ${TARGET_DIR}; previous install restored."
  fi
  SWAP_IN_PROGRESS=0
  TMP_STAGE_DIR=""
  rm -rf -- "${BACKUP_PARENT}"
  BACKUP_PARENT=""
  BACKUP_DIR=""
else
  mv -- "${TMP_STAGE_DIR}" "${TARGET_DIR}"
  TMP_STAGE_DIR=""
fi

printf 'Installed %s from %s\n' "${SKILL_NAME}" "${SOURCE_LABEL}"
printf 'Location: %s\n' "${TARGET_DIR}"
printf '\nNext step in Antigravity:\n'
printf '  /gauntlet-loop build a pricing page for my SaaS\n'
