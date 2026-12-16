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
load_wrf_environment geogrid

stage="GEOGRID"
mkdir -p "$WPS_CASE"
cd "$WPS_CASE"

stage_patterns=(
    'geo_em.d0*.nc'
    'geogrid.log'
    'namelist.geogrid.wps'
)
stage_recover_orphaned geogrid "$WPS_CASE" "${stage_patterns[@]}"
stage_archive_existing geogrid "$WPS_CASE" "${stage_patterns[@]}"
stage_begin geogrid "$WPS_CASE" "${stage_patterns[@]}"

prepare_wps_geog_link "$stage"

status_info "$stage" "GENERATE_NAMELIST" "Creating namelist.geogrid.wps"
python3 "$WORKFLOW_ROOT/lib/config_tool.py" generate-geogrid \
    "$CASE_CONFIG" namelist.geogrid.wps "$WPS_GEOG_DIR" "$WPS_DIR" \
    || fail_stage "$stage" "GENERATE_NAMELIST" "Could not generate namelist.geogrid.wps"
cp -f namelist.geogrid.wps namelist.wps
status_ok "$stage" "GENERATE_NAMELIST" "namelist.geogrid.wps"

ln -sfn "$WPS_DIR/geogrid.exe" geogrid.exe
require_nonempty_file "$stage" "LINK_EXECUTABLE" geogrid.exe
status_ok "$stage" "LINK_EXECUTABLE" "geogrid.exe -> $WPS_DIR/geogrid.exe"

status_info "$stage" "RUN" "Executing geogrid.exe"
set +e
slurm_srun ./geogrid.exe > geogrid.log 2>&1
rc=$?
set -e
[[ $rc -eq 0 ]] || fail_stage "$stage" "RUN" "geogrid.exe returned exit code $rc" geogrid.log
require_success_marker "$stage" "RUN" "Successful completion of program geogrid.exe" geogrid.log
status_ok "$stage" "RUN" "geogrid.exe reported successful completion"

max_dom=$(config_get shared max_dom)
for d in $(seq 1 "$max_dom"); do
    f=$(printf 'geo_em.d%02d.nc' "$d")
    require_nonempty_file "$stage" "VERIFY_OUTPUT" "$f"
    status_ok "$stage" "VERIFY_OUTPUT" "$f"
done

stage_mark_success geogrid
