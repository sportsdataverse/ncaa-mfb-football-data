#!/usr/bin/env bash
# Rebuild + publish NCAA MFB season datasets from ncaa-mfb-football-raw.
#
# Usage: bash scripts/daily_ncaa_mfb_data_processor.sh -s 2026 [-e 2026] [-d player_crosswalk] [--no-publish|--dry-run]
#   (-d builds and publishes that one table, around the season's QA gate; default all)
#   (-s/-e are STARTING years: 2026 = fall 2026 = raw academic year 2027)
#
# Entry point of .github/workflows/daily_ncaa_mfb_data.yml, which the raw repo's
# push dispatches. The raw repo is never cloned: NCAA_MFB_RAW_ROOT defaults to its
# raw.githubusercontent.com base and ingest.mirror_season fetches exactly one
# season's inputs (gitignored cache .ncaa_mfb_raw_cache/). Set
# NCAA_MFB_RAW_ROOT=/path/to/ncaa-mfb-football-raw to build from a checkout.
#
#   watch: tail -f logs/ncaa_mfb_data_<season>.log
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO" || exit 1

START_YEAR=""; END_YEAR=""; PUBLISH="--publish"; DATASET="all"
while [ $# -gt 0 ]; do
  case "$1" in
    -s) START_YEAR="$2"; shift 2;;
    -e) END_YEAR="$2"; shift 2;;
    -d) DATASET="$2"; shift 2;;
    --no-publish) PUBLISH=""; shift;;
    --dry-run) PUBLISH="--dry-run"; shift;;
    *) echo "usage: $0 -s <start> [-e <end>] [-d <table>] [--no-publish|--dry-run]" >&2; exit 2;;
  esac
done
END_YEAR=${END_YEAR:-$START_YEAR}
# `seq 2026 2025` and a malformed bound both yield an empty loop -- a green run
# that built nothing.
if ! [[ "$START_YEAR" =~ ^[0-9]{4}$ && "$END_YEAR" =~ ^[0-9]{4}$ ]] || [ "$START_YEAR" -gt "$END_YEAR" ]; then
  echo "usage: $0 -s <start> [-e <end>]  (4-digit years, start <= end; got '$START_YEAR'..'$END_YEAR')" >&2
  exit 2
fi

export NCAA_MFB_RAW_ROOT="${NCAA_MFB_RAW_ROOT:-https://raw.githubusercontent.com/sportsdataverse/ncaa-mfb-football-raw/main}"
export PYTHONUNBUFFERED=1
export PYTHONIOENCODING=utf-8

sdv_commit_push() {
  local msg="$1"; shift
  # Rotate any tracked *.log over 50 MiB before staging: GitHub's pre-receive hook rejects a
  # push carrying a blob over 100 MiB, and every later push then carries it too (2026-09-30,
  # cfb_player_stats_logfile_2026.log at 105 MB). A no-op where the droplet helper is absent.
  [ -x "${SDV_ROTATE_LOGS:-/mnt/sdv_repos/bin/rotate_tracked_logs.sh}" ] && "${SDV_ROTATE_LOGS:-/mnt/sdv_repos/bin/rotate_tracked_logs.sh}" -- "$@"
  git add -- "$@" || { echo "::error ::git add failed for: $msg"; return 1; }
  if git diff --cached --quiet; then echo "nothing to commit for: $msg"; return 0; fi
  git commit -q -m "$msg" || { echo "::error ::commit failed: $msg"; return 1; }
  local attempt
  for attempt in 1 2 3; do
    if git push -q origin HEAD; then echo "pushed: $msg (attempt $attempt)"; return 0; fi
    echo "push rejected (attempt $attempt); syncing with origin"
    # Rebasing a feature branch (a hand dispatch from one) onto main can never
    # fast-forward; fail now instead of three times.
    [ "$(git branch --show-current)" = main ] || { echo "::error ::push rejected off main: $msg"; return 1; }
    git fetch --quiet origin main || true
    if ! git rebase --merge origin/main >/dev/null; then
      git rebase --abort >/dev/null 2>&1 || true
      echo "::error ::cannot rebase onto origin/main for: $msg"; return 1
    fi
  done
  echo "::error ::push still rejected after 3 attempts: $msg"; return 1
}

# shellcheck source=scripts/_venv.sh
. "$REPO/scripts/_venv.sh"
sdv_preflight ncaa_mfb_data_build polars sportsdataverse

mkdir -p logs
ANY_FAILED=0
for i in $(seq "$START_YEAR" "$END_YEAR"); do
  LOGFILE="logs/ncaa_mfb_data_${i}.log"
  {
    echo "=== season $i  $(date -u '+%F %T')Z  raw=$NCAA_MFB_RAW_ROOT ==="
    # shellcheck disable=SC2086
    PYTHONPATH=python "$SDV_PY" -m ncaa_mfb_data_build build --dataset "$DATASET" --season "$i" $PUBLISH
  } 2>&1 | tee -a "$LOGFILE"
  rc=${PIPESTATUS[0]}
  echo "season $i build EXIT=$rc" | tee -a "$LOGFILE"
  [ "$rc" = "0" ] || ANY_FAILED=1

  # Commit only a season that built AND published cleanly: a failed build uploads
  # nothing (cli builds every dataset before publishing any), and its partial
  # parquet must not reach the repo either. A failure during upload can leave the
  # release a step ahead of the repo until the next clean run re-commits.
  # Load-bearing subject -- downstream tooling parses the years out of it.
  # rc 3 = published, but a game failed the final-score check: commit what was
  # published so the repo keeps up with the release; the run still goes red.
  # rc 4 = held by the QA gate: commit only its QA summary, so the reason is kept.
  if [ -n "$PUBLISH" ] && [ "$PUBLISH" != "--dry-run" ]; then
    if [ "$rc" = "0" ] || [ "$rc" = "3" ]; then
      sdv_commit_push "NCAA MFB Data Update (Start: $i End: $i)" mfb 2>&1 | tee -a "$LOGFILE"
      [ "${PIPESTATUS[0]}" = "0" ] || ANY_FAILED=1
    fi
  fi
  # A held season's build output was not published: put mfb back to HEAD
  # (tracked files restored, the season's new files removed) so neither a later
  # season's `git add mfb` nor the summary push's rebase meets it; keep only the
  # QA summary, committed when publishing.
  if [ "$rc" = "4" ]; then
    SUMMARY="mfb/qa/parquet/ncaa_mfb_qa_${i}_summary.json"
    HELD=$(mktemp); cp "$SUMMARY" "$HELD" 2>/dev/null
    git checkout -q -- mfb
    git clean -fq -- ":(glob)mfb/**/*_${i}.*"
    if [ -s "$HELD" ] && [ -n "$PUBLISH" ] && [ "$PUBLISH" != "--dry-run" ]; then
      cp "$HELD" "$SUMMARY"
      sdv_commit_push "NCAA MFB QA gate summary (season $i, not published)" "$SUMMARY" 2>&1 | tee -a "$LOGFILE"
    fi
    rm -f "$HELD"
  fi
done

echo "EXIT=$ANY_FAILED"
exit "$ANY_FAILED"
