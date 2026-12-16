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

# Optional serial WPS pressure-level filtering: preserve original UNGRIB data.
set -Eeuo pipefail
source "$WORKFLOW_ROOT/lib/common.sh"
load_wrf_environment mod_levs

stage="MOD_LEVS"
mkdir -p "$WPS_CASE"
cd "$WPS_CASE"

workflow_bool run_mod_levs .false. || fail_stage "$stage" "DISABLED" "Stage not enabled"
mapfile -t selected_sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" list "$CASE_CONFIG" workflow mod_levs_sources)
mapfile -t expected_times < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" expected-times "$CASE_CONFIG")
[[ ${#selected_sources[@]} -gt 0 ]] || fail_stage "$stage" "SOURCES" "No mod_levs_sources declared"

stage_patterns=('namelist.mod_levs.wps' 'mod_levs_*.log')
for source in "${selected_sources[@]}"; do
    prefix=$(config_get "forcing_${source}" prefix)
    stage_patterns+=("${prefix}_MOD:*")
done
stage_recover_orphaned mod_levs "$WPS_CASE" "${stage_patterns[@]}"
stage_archive_existing mod_levs "$WPS_CASE" "${stage_patterns[@]}"
stage_begin mod_levs "$WPS_CASE" "${stage_patterns[@]}"

# WPS installations commonly place the utility in util/, sometimes also link
# it at the WPS root. Never assume the current working directory contains it.
if [[ -x "$WPS_DIR/util/mod_levs.exe" ]]; then
    executable="$WPS_DIR/util/mod_levs.exe"
elif [[ -x "$WPS_DIR/mod_levs.exe" ]]; then
    executable="$WPS_DIR/mod_levs.exe"
else
    fail_stage "$stage" "EXECUTABLE"         "Cannot find executable in $WPS_DIR/util/mod_levs.exe or $WPS_DIR/mod_levs.exe. Compile WPS util/mod_levs."
fi
ln -sfn "$executable" mod_levs.exe
require_nonempty_file "$stage" "EXECUTABLE" mod_levs.exe

python3 "$WORKFLOW_ROOT/lib/config_tool.py" generate-mod-levs     "$CASE_CONFIG" namelist.mod_levs.wps     || fail_stage "$stage" "NAMELIST" "Failed to generate mod_levs namelist"
cp -f namelist.mod_levs.wps namelist.wps
status_ok "$stage" "NAMELIST" "namelist.mod_levs.wps"

for source in "${selected_sources[@]}"; do
    prefix=$(config_get "forcing_${source}" prefix)
    count=0
    for ts in "${expected_times[@]}"; do
        input="${prefix}:${ts:0:13}"
        output="${prefix}_MOD:${ts:0:13}"
        log="mod_levs_${source}_${ts:0:13}.log"
        require_nonempty_file "$stage" "${source} / INPUT" "$input"
        [[ ! -e "$output" && ! -L "$output" ]] ||             fail_stage "$stage" "${source} / OUTPUT_COLLISION" "$output already exists after archival"
        status_info "$stage" "${source} / RUN" "$input -> $output"
        set +e
        ./mod_levs.exe "$input" "$output" > "$log" 2>&1
        rc=$?
        set -e
        [[ $rc -eq 0 ]] || fail_stage "$stage" "${source} / RUN"             "mod_levs.exe returned $rc for $input" "$log"
        require_nonempty_file "$stage" "${source} / OUTPUT" "$output"
        ((count+=1))
    done
    status_ok "$stage" "${source} / OUTPUT" "$count modified file(s)"
done

stage_mark_success mod_levs
