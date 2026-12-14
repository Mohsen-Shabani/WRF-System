#!/bin/bash
# =============================================================================
# WRF-System Workflow
# Developed and maintained by Mohsen Shabani
# Contact: shabani.mohsen@outlook.com
# Designed for the CESGA FinisTerrae III (FT3) HPC system, Galicia, Spain.
#
# Copyright (c) 2026 Mohsen Shabani
# SPDX-License-Identifier: MIT
# =============================================================================

set -Eeuo pipefail
source "$WORKFLOW_ROOT/lib/common.sh"
load_wrf_environment wrf

stage="WRF"
mkdir -p "$WRF_CASE/logs/wrf"
cd "$WRF_CASE"
max_dom=$(config_get shared max_dom)

stage_patterns=(
    'wrfout_d0*'
    'wrfrst_d0*'
    'rsl.out.*'
    'rsl.error.*'
)
stage_recover_orphaned wrf "$WRF_CASE" "${stage_patterns[@]}"
stage_archive_existing wrf "$WRF_CASE" "${stage_patterns[@]}"
stage_begin wrf "$WRF_CASE" "${stage_patterns[@]}"

link_wrf_runtime
status_ok "$stage" "LINK_RUNTIME" "WRF runtime tables and executables linked"
# Job provenance and checksum checks use staged immutable runtime copies.
IOFIELDS_INPUT_DIR="$WRF_CASE"
export IOFIELDS_INPUT_DIR
python3 "$WORKFLOW_ROOT/lib/iofields_inputs.py" --config "$CASE_CONFIG" \
    --run-dir "$WRF_CASE" --verify \
    || fail_stage "$stage" "IOFIELDS" "Missing or modified WRF I/O field specification file"
status_ok "$stage" "IOFIELDS" "Runtime I/O configuration verified"
# Verify the exact files exposed by the selected WRF installation or run-local copies.
python3 "$WORKFLOW_ROOT/lib/windfarm_reports.py" inputs \
    --config "$CASE_CONFIG" --run-dir "$WRF_CASE" --wrf-dir "$WRF_DIR" \
    --source-dir "${TURBINE_SOURCE_DIR:-$(dirname "$CASE_CONFIG")}" --phase WRF_RUNTIME

require_nonempty_file "$stage" "INPUT" wrfbdy_d01
for d in $(seq 1 "$max_dom"); do
    f=$(printf 'wrfinput_d%02d' "$d")
    require_nonempty_file "$stage" "INPUT" "$f"
done
require_nonempty_file "$stage" "INPUT" namelist.input
require_nonempty_file "$stage" "INPUT" wrf.exe
status_ok "$stage" "INPUT" "WRF initial/boundary files are present"

export OMP_NUM_THREADS=1
status_info "$stage" "RUN" "Executing wrf.exe with ${SLURM_NTASKS:-?} MPI task(s)"
set +e
slurm_srun --cpu-bind=cores ./wrf.exe
rc=$?
set -e
python3 "$WORKFLOW_ROOT/lib/windfarm_reports.py" wrf-logs --run-dir "$WRF_CASE" \
    --output "$WRF_CASE/logs/wrf/${SLURM_JOB_ID:-manual}_windfarm_read_report.txt" || true
[[ $rc -eq 0 ]] || fail_stage "$stage" "RUN" "wrf.exe returned exit code $rc" rsl.error.0000
require_nonempty_file "$stage" "RUN" rsl.error.0000
require_success_marker "$stage" "RUN" "SUCCESS COMPLETE WRF" rsl.error.0000
status_ok "$stage" "RUN" "wrf.exe reported SUCCESS COMPLETE WRF"

for d in $(seq 1 "$max_dom"); do
    pattern=$(printf 'wrfout_d%02d_*' "$d")
    mapfile -t files < <(compgen -G "$pattern" | sort)
    [[ ${#files[@]} -gt 0 ]] || fail_stage "$stage" "VERIFY_OUTPUT" \
        "No WRF output files match $pattern" rsl.error.0000
    status_ok "$stage" "VERIFY_OUTPUT" "d$(printf '%02d' "$d"): ${#files[@]} wrfout file(s)"
done

attempt_dir="$WRF_CASE/logs/wrf/${SLURM_JOB_ID:-manual}_$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$attempt_dir"
cp -f rsl.out.* rsl.error.* "$attempt_dir/" 2>/dev/null || true
stage_mark_success wrf
