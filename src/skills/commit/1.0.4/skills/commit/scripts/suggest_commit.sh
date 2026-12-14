#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: suggest_commit.sh [options]

Options:
  --staged             Use staged diff (default)
  --working-tree       Use unstaged working-tree diff
  --files "a,b,c"      Comma-separated file paths (skip git diff)
  --type TYPE          Override type, e.g. feat/fix/docs
  --scope SCOPE        Override scope
  --subject SUBJECT    Override subject text
  --breaking           Mark as breaking change
  -h, --help           Show this help
EOF
}

to_lower() {
  printf '%s' "$1" | tr '[:upper:]' '[:lower:]'
}

trim_spaces() {
  printf '%s' "$1" | sed -E 's/[[:space:]]+/ /g; s/^ //; s/ $//'
}

normalize_path() {
  printf '%s' "$1" | sed 's#\\#/#g'
}

is_doc_path() {
  local lower="$1"
  case "$lower" in
    docs/*) return 0 ;;
  esac
  case "$lower" in
    *.md|*.mdx|*.rst|*.txt) return 0 ;;
    *) return 1 ;;
  esac
}

is_test_path() {
  local lower="$1"
  local base="${lower##*/}"
  case "/$lower/" in
    */test/*|*/tests/*|*/spec/*) return 0 ;;
  esac
  case "$base" in
    *_test.rs|*.spec.*|*.test.*) return 0 ;;
    *) return 1 ;;
  esac
}

infer_type() {
  local -a files=("$@")
  local all_docs=1
  local all_tests=1
  local has_ci=0
  local has_build=0
  local lower base

  for path in "${files[@]}"; do
    lower="$(to_lower "$path")"
    if ! is_doc_path "$lower"; then
      all_docs=0
    fi
    if ! is_test_path "$lower"; then
      all_tests=0
    fi
    case "$lower" in
      .github/workflows/*) has_ci=1 ;;
    esac
    base="${lower##*/}"
    case "$base" in
      cargo.toml|cargo.lock|package.json|pnpm-lock.yaml|yarn.lock|flake.nix|module.bazel|module.bazel.lock)
        has_build=1
        ;;
    esac
  done

  if [[ ${#files[@]} -gt 0 && $all_docs -eq 1 ]]; then
    printf '%s\n' "docs"
    return
  fi
  if [[ ${#files[@]} -gt 0 && $all_tests -eq 1 ]]; then
    printf '%s\n' "test"
    return
  fi
  if [[ $has_ci -eq 1 ]]; then
    printf '%s\n' "ci"
    return
  fi
  if [[ $has_build -eq 1 ]]; then
    printf '%s\n' "build"
    return
  fi
  printf '%s\n' "chore"
}

infer_scope() {
  local -a files=("$@")
  local candidate=""
  local path first normalized

  for path in "${files[@]}"; do
    IFS='/' read -r first _ <<<"$path"
    if [[ -z "${first:-}" || "$first" == .* ]]; then
      continue
    fi
    if [[ "$path" != */* ]]; then
      continue
    fi
    normalized="$(printf '%s' "$first" | tr '_' '-')"
    if [[ -z "$candidate" ]]; then
      candidate="$normalized"
    elif [[ "$candidate" != "$normalized" ]]; then
      printf '%s\n' ""
      return
    fi
  done

  if [[ -z "$candidate" ]]; then
    printf '%s\n' ""
    return
  fi

  if printf '%s' "$candidate" | grep -Eq '^[a-zA-Z0-9-]+$'; then
    printf '%s\n' "$(to_lower "$candidate")"
  else
    printf '%s\n' ""
  fi
}

default_subject() {
  local commit_type="$1"
  local scope="$2"
  local target="${scope:-project}"
  target="${target//-/ }"

  case "$commit_type" in
    feat) printf 'add %s updates\n' "$target" ;;
    fix) printf 'fix %s behavior\n' "$target" ;;
    docs) printf 'update documentation\n' ;;
    refactor) printf 'refactor %s internals\n' "$target" ;;
    perf) printf 'improve %s performance\n' "$target" ;;
    test) printf 'add tests for %s\n' "$target" ;;
    build) printf 'update build configuration\n' ;;
    ci) printf 'update ci configuration\n' ;;
    style) printf 'apply formatting updates\n' ;;
    revert) printf 'revert previous changes\n' ;;
    *) printf 'update project files\n' ;;
  esac
}

trim_subject() {
  local subject
  subject="$(trim_spaces "$1")"
  subject="${subject%.}"
  if [[ ${#subject} -le 72 ]]; then
    printf '%s\n' "$subject"
    return
  fi
  printf '%.69s...\n' "$subject"
}

build_header() {
  local commit_type="$1"
  local scope="$2"
  local subject="$3"
  local breaking="$4"
  local bang=""

  if [[ "$breaking" == "1" ]]; then
    bang="!"
  fi

  if [[ -n "$scope" ]]; then
    printf '%s(%s)%s: %s\n' "$commit_type" "$scope" "$bang" "$subject"
  else
    printf '%s%s: %s\n' "$commit_type" "$bang" "$subject"
  fi
}

mode="staged"
files_csv=""
commit_type=""
scope=""
subject=""
breaking=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --staged)
      mode="staged"
      shift
      ;;
    --working-tree)
      mode="working"
      shift
      ;;
    --files)
      [[ $# -ge 2 ]] || { echo "error: --files requires a value" >&2; exit 2; }
      files_csv="$2"
      shift 2
      ;;
    --type)
      [[ $# -ge 2 ]] || { echo "error: --type requires a value" >&2; exit 2; }
      commit_type="$2"
      shift 2
      ;;
    --scope)
      [[ $# -ge 2 ]] || { echo "error: --scope requires a value" >&2; exit 2; }
      scope="$2"
      shift 2
      ;;
    --subject)
      [[ $# -ge 2 ]] || { echo "error: --subject requires a value" >&2; exit 2; }
      subject="$2"
      shift 2
      ;;
    --breaking)
      breaking=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "error: unknown option '$1'" >&2
      usage >&2
      exit 2
      ;;
  esac
done

declare -a paths=()

if [[ -n "$files_csv" ]]; then
  IFS=',' read -r -a raw_paths <<<"$files_csv"
  for raw in "${raw_paths[@]}"; do
    trimmed="$(trim_spaces "$raw")"
    [[ -n "$trimmed" ]] || continue
    paths+=("$(normalize_path "$trimmed")")
  done
else
  diff_cmd=(git diff --name-only)
  if [[ "$mode" == "staged" ]]; then
    diff_cmd=(git diff --cached --name-only)
  fi

  if ! output="$("${diff_cmd[@]}")"; then
    echo "error: git diff failed" >&2
    exit 2
  fi

  while IFS= read -r line; do
    [[ -n "$line" ]] || continue
    paths+=("$(normalize_path "$line")")
  done <<<"$output"
fi

if [[ ${#paths[@]} -eq 0 ]]; then
  echo "error: no changed files detected" >&2
  exit 1
fi

if [[ -z "$commit_type" ]]; then
  commit_type="$(infer_type "${paths[@]}")"
fi
commit_type="$(to_lower "$commit_type")"

if [[ -z "$scope" ]]; then
  scope="$(infer_scope "${paths[@]}")"
fi
scope="$(to_lower "$scope")"

if [[ "$commit_type" == "docs" && "$scope" == "docs" ]]; then
  scope=""
fi

if [[ -z "$subject" ]]; then
  subject="$(default_subject "$commit_type" "$scope")"
fi
subject="$(trim_subject "$subject")"

build_header "$commit_type" "$scope" "$subject" "$breaking"
printf '\nDetected files:\n'
for path in "${paths[@]}"; do
  printf -- '- %s\n' "$path"
done
