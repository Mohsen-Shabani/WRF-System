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
load_wrf_environment metgrid

stage="METGRID"
mkdir -p "$WPS_CASE"
cd "$WPS_CASE"
max_dom=$(config_get shared max_dom)

stage_patterns=(
    'met_em.d0*.nc'
    'metgrid.log'
    'namelist.metgrid.wps'
)
stage_recover_orphaned metgrid "$WPS_CASE" "${stage_patterns[@]}"
stage_archive_existing metgrid "$WPS_CASE" "${stage_patterns[@]}"
stage_begin metgrid "$WPS_CASE" "${stage_patterns[@]}"

# Use existing geo_em files. The controller performs strict reuse validation if
# geogrid was skipped; this local check protects direct/manual stage execution.
missing_geo=false
for d in $(seq 1 "$max_dom"); do
    f=$(printf 'geo_em.d%02d.nc' "$d")
    [[ -s "$f" ]] || missing_geo=true
done

if $missing_geo; then
    source_dir=$(config_get workflow geogrid_source_dir "")
    [[ -n "$source_dir" ]] || fail_stage "$stage" "GEO_EM_INPUT" \
        "geo_em files are missing and &workflow/geogrid_source_dir is not set"
    for d in $(seq 1 "$max_dom"); do
        f=$(printf 'geo_em.d%02d.nc' "$d")
        require_nonempty_file "$stage" "GEO_EM_INPUT" "$source_dir/$f"
        ln -sfn "$source_dir/$f" "$f"
        status_ok "$stage" "GEO_EM_INPUT" "$f -> $source_dir/$f"
    done
else
    status_ok "$stage" "GEO_EM_INPUT" "Required geo_em files are present"
fi

# Verify every declared ungrib stream before metgrid.
mapfile -t sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" sources "$CASE_CONFIG")
for source in "${sources[@]}"; do
    prefix=$(config_get "forcing_${source}" prefix)
    if workflow_bool run_mod_levs .false.; then
        mapfile -t selected_sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" list "$CASE_CONFIG" workflow mod_levs_sources)
        for selected_source in "${selected_sources[@]}"; do
            if [[ "$source" == "$selected_source" ]]; then
                prefix="${prefix}_MOD"
                break
            fi
        done
    fi
    mapfile -t expected_times < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" expected-times "$CASE_CONFIG")
    for ts in "${expected_times[@]}"; do
        require_nonempty_file "$stage" "INPUT_${source}" "${prefix}:${ts:0:13}"
    done
    status_ok "$stage" "INPUT_${source}" "${#expected_times[@]} ${prefix}:timestamp file(s) available"
done

ln -sfn "$WPS_DIR/metgrid.exe" metgrid.exe
require_nonempty_file "$stage" "LINK_EXECUTABLE" metgrid.exe

python3 "$WORKFLOW_ROOT/lib/config_tool.py" generate-metgrid \
    "$CASE_CONFIG" namelist.metgrid.wps "$WPS_DIR" "$WPS_GEOG_DIR" \
    || fail_stage "$stage" "GENERATE_NAMELIST" "Could not generate namelist.metgrid.wps"
cp -f namelist.metgrid.wps namelist.wps
status_ok "$stage" "GENERATE_NAMELIST" "namelist.metgrid.wps"

status_info "$stage" "RUN" "Executing metgrid.exe"
set +e
slurm_srun ./metgrid.exe > metgrid.log 2>&1
rc=$?
set -e
[[ $rc -eq 0 ]] || fail_stage "$stage" "RUN" "metgrid.exe returned exit code $rc" metgrid.log
require_success_marker "$stage" "RUN" "Successful completion of program metgrid.exe" metgrid.log
status_ok "$stage" "RUN" "metgrid.exe reported successful completion"

mapfile -t expected_times < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" expected-times "$CASE_CONFIG")
for d in $(seq 1 "$max_dom"); do
    count=0
    for ts in "${expected_times[@]}"; do
        f=$(printf 'met_em.d%02d.%s.nc' "$d" "$ts")
        require_nonempty_file "$stage" "VERIFY_OUTPUT" "$f"
        ((count+=1))
    done
    status_ok "$stage" "VERIFY_OUTPUT" "d$(printf '%02d' "$d"): $count expected met_em file(s)"
done

stage_mark_success metgrid
