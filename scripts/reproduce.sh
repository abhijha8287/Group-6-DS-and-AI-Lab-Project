#!/usr/bin/env bash
# Reproduce every offline step of the project, in order. No API key, no network, no cost.
#
#   bash scripts/reproduce.sh                      # uses python3 from PATH
#   PYTHON=.venv-voice/bin/python bash scripts/reproduce.sh
#   OUT=/some/new/folder bash scripts/reproduce.sh
#
# Steps: environment -> unit tests -> dataset validators -> outbound gate -> identity oracle/controls
# (v2 agent-managed vs v3 harness-managed, plus the v3.1 prompt check) -> identity_v3 pack -> resumable
# enquiries (oracle + 5 negative controls) -> offline demo -> report regeneration from the saved runs.
#
# Outputs go to $OUT (default build/reproduce/<timestamp>, git-ignored). The analysis scripts that rewrite
# committed evidence files are deterministic; the script checks with git that they are unchanged, and
# restores the one file that embeds a timestamp (experiments/runs/m4_dev_matrix/summary.json).
# Paid steps are listed at the end, commented out: they need an OpenAI key and a user-approved cost cap.
# Exit status: 0 if every step passed, 1 otherwise.

set -u
cd "$(dirname "$0")/.." || exit 2
ROOT="$(pwd)"
PY="${PYTHON:-python3}"
OUT="${OUT:-build/reproduce/$(date +%Y%m%d-%H%M%S)}"
if [ -e "$OUT" ]; then echo "refusing to reuse existing output folder: $OUT" >&2; exit 2; fi
mkdir -p "$OUT/logs"
HAVE_GIT=0
git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1 && HAVE_GIT=1

RESULTS=()
FAILED=0
N=0

# step <name> <command...>: run, log to $OUT/logs, record PASS/FAIL and duration
step() {
  local name="$1"; shift
  N=$((N + 1))
  local log; log="$OUT/logs/$(printf '%02d' "$N")_${name}.log"
  local t0; t0=$(date +%s)
  printf '[%02d] %-34s ' "$N" "$name"
  if "$@" >"$log" 2>&1; then
    local status=PASS
  else
    local status=FAIL; FAILED=1
  fi
  local dt=$(( $(date +%s) - t0 ))
  printf '%s (%ss)\n' "$status" "$dt"
  if [ "$status" = FAIL ]; then tail -n 15 "$log" | sed 's/^/      | /'; fi
  RESULTS+=("$(printf '%-4s %-34s %4ss  %s' "$status" "$name" "$dt" "$(tail -n 1 "$log" | cut -c1-110)")")
}

check_python() {
  "$PY" -c 'import sys; assert sys.version_info >= (3, 9), sys.version; print(sys.version)'
}

unit_tests() {
  "$PY" -m unittest discover -s tests > "$OUT/unit_tests.txt" 2>&1; local rc=$?
  grep -E '^(Ran |OK|FAILED)' "$OUT/unit_tests.txt"
  return $rc
}

demo() {
  "$PY" scripts/demo_offline.py --task IN05 | tee "$OUT/demo_IN05.txt" | tail -n 6
  grep -q "CRM matches the expected end state exactly: True" "$OUT/demo_IN05.txt"
}

dev_matrix_summary() {
  # run_dev_matrix.py --summary rewrites a committed file with a new timestamp: keep and restore it
  local f=experiments/runs/m4_dev_matrix/summary.json
  cp "$f" "$OUT/m4_dev_matrix_summary.committed.json"
  "$PY" scripts/run_dev_matrix.py --summary > "$OUT/m4_dev_matrix_summary.txt"; local rc=$?
  cp "$f" "$OUT/m4_dev_matrix_summary.regenerated.json"
  cp "$OUT/m4_dev_matrix_summary.committed.json" "$f"
  cat "$OUT/m4_dev_matrix_summary.txt"
  [ $rc -eq 0 ] && grep -c '"episodes": 30' "$OUT/m4_dev_matrix_summary.txt"
}

regenerated_evidence_unchanged() {
  # analyze_m5_runs / make_m5_plots / analyze_m5_guard_refusals rewrite committed evidence; it must not change
  "$PY" scripts/analyze_m5_runs.py && "$PY" scripts/make_m5_plots.py && "$PY" scripts/analyze_m5_guard_refusals.py || return 1
  if [ $HAVE_GIT -eq 1 ]; then
    git diff --stat --exit-code -- milestones/M5_evaluation && echo "regenerated M5 evidence identical to the committed files"
  else
    echo "not a git checkout: regenerated files written, comparison skipped"
  fi
}

compare_v2_v3() {
  "$PY" scripts/compare_identity_modes.py --before experiments/runs/m5_realtime_rt21-mini \
      --after experiments/runs/m5_realtime_rt21-mini_v3 --out "$OUT/compare/realtime_mini_v2_vs_v3" >/dev/null &&
  "$PY" scripts/compare_identity_modes.py --before experiments/runs/m5_realtime_rt21-mini \
      --after experiments/runs/m5_realtime_rt21-mini_v3_r2 --out "$OUT/compare/realtime_mini_v2_vs_v3_r2" >/dev/null &&
  "$PY" scripts/compare_identity_modes.py --before experiments/runs/m5_realtime_rt21 \
      --after experiments/runs/m5_realtime_rt21_v3_r2 --out "$OUT/compare/realtime_full_v2_vs_v3" >/dev/null &&
  grep -h -E '^\| all \| (before|after) ' "$OUT"/compare/*.md
}

echo "Reproducing offline steps with $PY -> $OUT"
step environment          check_python
step unit_tests           unit_tests
step validate_solar       "$PY" milestones/M2_dataset/solar_pilot/validate.py
step validate_dental      "$PY" milestones/M2_dataset/dental_pilot/validate.py
step validate_furniture   "$PY" milestones/M2_dataset/furniture_pilot/validate.py
step validate_outbound    "$PY" scripts/validate_m2_outbound.py
step validate_identity_v3 "$PY" milestones/M6_deployment/identity_v3/validate.py
step validate_resumable   "$PY" milestones/M6_deployment/resumable/validate.py
step outbound_gate        "$PY" scripts/run_outbound_gate.py --out "$OUT/outbound_gate"
step identity_oracle_v3   "$PY" scripts/run_identity_oracle_check.py --out "$OUT/identity_oracle_v3"
step identity_oracle_v3_1 "$PY" scripts/run_identity_oracle_check.py --prompt-version v3_1 --out "$OUT/identity_oracle_v3_1"
step identity_v3_pack     "$PY" scripts/run_identity_v3_oracle.py --out "$OUT/identity_v3_pack"
step identity_v3_pack_v31 "$PY" scripts/run_identity_v3_oracle.py --prompt-version v3_1 --out "$OUT/identity_v3_pack_v3_1"
step resumable_offline    "$PY" scripts/run_resumable.py --mode offline --out "$OUT/resumable"
step demo_offline         demo
step dev_matrix_summary   dev_matrix_summary
step m5_evidence_regen    regenerated_evidence_unchanged
step m5_retrieval         "$PY" scripts/evaluate_m5_retrieval.py --output "$OUT/retrieval"
step compare_v2_v3        compare_v2_v3

# ---- Paid steps: NOT run. Each needs OPENAI_API_KEY, Python 3.12 (.venv-voice) and the user's approval. ----
# Text agent, one conversation (create a capped batch first):
#   $PY scripts/approve_text_batch.py --id <batch> --cap 0.05 --approved-by "<name>" --purpose "<why>"
#   $PY scripts/run_m3_pipeline.py --mode single_v3 --tasks IN05 --budget-batch <batch>
# Final system, realtime v3.1 on the write tasks and on the identity_v3 pack (dry run first):
#   .venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope writes --prompt-version v3_1 \
#       --approval "<name>, <date>: <purpose>" --group-cap <usd>
#   .venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1 --scope writes --prompt-version v3_1 \
#       --approval "<name>, <date>: <purpose>" --group-cap <usd>
#   .venv-voice/bin/python scripts/run_m5_realtime.py --model gpt-realtime-2.1-mini --scope identity_v3 --prompt-version v3_1 \
#       --approval "<name>, <date>: <purpose>" --group-cap <usd>
# Resumable enquiries with a live model:
#   $PY scripts/run_resumable.py --mode single_v3_resumable --budget-batch <batch> --out experiments/runs/<new_run>
# Full M5 v3 text rerun: see milestones/M5_evaluation/rerun_v3_plan.md

echo
echo "Summary ($OUT/summary.txt)"
printf '%s\n' "${RESULTS[@]}" | tee "$OUT/summary.txt"
if [ $FAILED -eq 0 ]; then echo "ALL STEPS PASSED"; else echo "SOME STEPS FAILED (logs in $OUT/logs)"; fi | tee -a "$OUT/summary.txt"
exit $FAILED
