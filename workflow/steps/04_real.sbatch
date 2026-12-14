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
load_wrf_environment real

stage="REAL"
mkdir -p "$WRF_CASE/logs/real"
cd "$WRF_CASE"
max_dom=$(config_get shared max_dom)

stage_patterns=(
    'wrfinput_d0*'
    'wrfbdy_d01'
    'wrflowinp_d0*'
    'rsl.out.*'
    'rsl.error.*'
    'namelist.input'
    'namelist.input.generated'
    'namelist_metadata.log'
)
stage_recover_orphaned real "$WRF_CASE" "${stage_patterns[@]}"
stage_archive_existing real "$WRF_CASE" "${stage_patterns[@]}"
stage_begin real "$WRF_CASE" "${stage_patterns[@]}"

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
    --source-dir "${TURBINE_SOURCE_DIR:-$(dirname "$CASE_CONFIG")}" --phase REAL_RUNTIME

rm -f met_em.d0*
for d in $(seq 1 "$max_dom"); do
    times=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" expected-times "$CASE_CONFIG" wrf "$d") || fail_stage "$stage" "DATES" "Invalid WRF timeline"
    mapfile -t expected_times <<< "$times"
    count=0
    for ts in "${expected_times[@]}"; do
        f="$WPS_CASE/$(printf 'met_em.d%02d.%s.nc' "$d" "$ts")"
        require_nonempty_file "$stage" "LINK_MET_EM" "$f"
        ln -sfn "$f" "$(basename "$f")"
        ((count+=1))
    done
    status_ok "$stage" "LINK_MET_EM" "d$(printf '%02d' "$d"): $count expected file(s) linked"
done

first_met=$(find "$WRF_CASE" -maxdepth 1 \( -type f -o -type l \) -name 'met_em.d01.*.nc' 2>/dev/null | sort | head -n 1 || true)
[[ -n "$first_met" ]] || fail_stage "$stage" "METADATA" "Could not locate first d01 met_em file"

status_info "$stage" "GENERATE_NAMELIST" "Reading metadata from $(basename "$first_met")"
python3 "$WORKFLOW_ROOT/lib/config_tool.py" generate-wrf "$CASE_CONFIG" "$first_met" namelist.input.generated \
    > namelist_metadata.log \
    || fail_stage "$stage" "GENERATE_NAMELIST" "Could not generate namelist.input" namelist_metadata.log
cp -f namelist.input.generated namelist.input
status_ok "$stage" "GENERATE_NAMELIST" "namelist.input generated; $(tr '\n' ' ' < namelist_metadata.log)"

export OMP_NUM_THREADS=1
status_info "$stage" "RUN" "Executing real.exe with ${SLURM_NTASKS:-?} MPI task(s)"
set +e
slurm_srun --cpu-bind=cores ./real.exe
rc=$?
set -e
[[ $rc -eq 0 ]] || fail_stage "$stage" "RUN" "real.exe returned exit code $rc" rsl.error.0000
require_nonempty_file "$stage" "RUN" rsl.error.0000
require_success_marker "$stage" "RUN" "SUCCESS COMPLETE REAL_EM INIT" rsl.error.0000
status_ok "$stage" "RUN" "real.exe reported SUCCESS COMPLETE REAL_EM INIT"

require_nonempty_file "$stage" "VERIFY_OUTPUT" wrfbdy_d01
status_ok "$stage" "VERIFY_OUTPUT" "wrfbdy_d01"
for d in $(seq 1 "$max_dom"); do
    f=$(printf 'wrfinput_d%02d' "$d")
    require_nonempty_file "$stage" "VERIFY_OUTPUT" "$f"
    status_ok "$stage" "VERIFY_OUTPUT" "$f"
done

attempt_dir="$WRF_CASE/logs/real/${SLURM_JOB_ID:-manual}_$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$attempt_dir"
cp -f rsl.out.* rsl.error.* namelist.input namelist_metadata.log "$attempt_dir/" 2>/dev/null || true
stage_mark_success real
