#!/usr/bin/env bash
set -euo pipefail

TARGET="both"
PROJECT_DIR=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)
      TARGET="${2:-}"
      shift 2
      ;;
    --project-dir)
      PROJECT_DIR="${2:-}"
      shift 2
      ;;
    -h|--help)
      echo "Usage: ./install.sh [--target both|antigravity|codex|project] [--project-dir /path/to/repo]"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS_SRC="${SCRIPT_DIR}/skills"
SKILL_NAMES=(
  "sci-research-pipeline"
  "my-sci-paper"
  "sci-method-figures"
  "codex-architect-loop"
)

DESTS=()
case "$TARGET" in
  antigravity)
    DESTS+=("${HOME}/.gemini/config/skills")
    ;;
  codex)
    DESTS+=("${HOME}/.codex/skills")
    ;;
  both)
    DESTS+=("${HOME}/.gemini/config/skills" "${HOME}/.codex/skills")
    ;;
  project)
    if [[ -z "$PROJECT_DIR" ]]; then
      echo "Error: --project-dir is required when --target project" >&2
      exit 1
    fi
    DESTS+=("${PROJECT_DIR}/.agents/skills")
    ;;
  *)
    echo "Error: invalid --target '$TARGET' (expected: both, antigravity, codex, project)" >&2
    exit 1
    ;;
esac

for dest in "${DESTS[@]}"; do
  mkdir -p "$dest"
  echo "Installing skills to: $dest"
  for name in "${SKILL_NAMES[@]}"; do
    rm -rf "${dest}/${name}"
    cp -R "${SKILLS_SRC}/${name}" "${dest}/${name}"
    echo "  [OK] ${name}"
  done
done

echo ""
echo "Done! Start a new session in Antigravity / Codex to pick up the installed skills."
echo "Optional: copy skills/sci-research-pipeline/templates/SCI_AGENTS.md to your paper repo as AGENTS.md."
