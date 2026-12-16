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
load_wrf_environment ungrib

stage="UNGRIB"
mkdir -p "$WPS_CASE"
cd "$WPS_CASE"

common_forcing_dir=$(config_get forcing forcing_dir "")
mapfile -t sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" sources "$CASE_CONFIG")
[[ ${#sources[@]} -gt 0 ]] || fail_stage "$stage" "CONFIG" "No forcing sources declared"

preflight_forcing_files

stage_patterns=('GRIBFILE.*' 'ungrib.log' 'namelist.ungrib_*.wps')
for source in "${sources[@]}"; do
    prefix=$(config_get "forcing_${source}" prefix)
    stage_patterns+=("${prefix}:*" "ungrib_${source}.log")
done
stage_recover_orphaned ungrib "$WPS_CASE" "${stage_patterns[@]}"
stage_archive_existing ungrib "$WPS_CASE" "${stage_patterns[@]}"
stage_begin ungrib "$WPS_CASE" "${stage_patterns[@]}"
rm -f "$WPS_CASE/status/ungrib.forcing.json"

ln -sfn "$WPS_DIR/ungrib.exe" ungrib.exe
ln -sfn "$WPS_DIR/link_grib.csh" link_grib.csh
require_nonempty_file "$stage" "LINK_EXECUTABLE" ungrib.exe
require_nonempty_file "$stage" "LINK_GRIB_TOOL" link_grib.csh
status_ok "$stage" "LINK_EXECUTABLE" "ungrib.exe and link_grib.csh linked"

for source in "${sources[@]}"; do
    section="forcing_${source}"
    prefix=$(config_get "$section" prefix)
    pattern=$(config_get "$section" file_pattern)
    vtable=$(config_get "$section" vtable)
    forcing_dir=$(config_get "$section" forcing_dir "$common_forcing_dir")

    [[ -n "$forcing_dir" ]] || fail_stage "$stage" "$source / FIND_FILES" "forcing_dir is empty"

    status_info "$stage" "$source / FIND_FILES" "$forcing_dir/$pattern"
    selected=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" forcing-files "$CASE_CONFIG" "$source") \
        || fail_stage "$stage" "$source / FIND_FILES" "Forcing file selection failed"
    mapfile -t forcing_files <<< "$selected"
    status_ok "$stage" "$source / FIND_FILES" "${#forcing_files[@]} file(s) found"

    if [[ "$vtable" = /* ]]; then
        vtable_path="$vtable"
    else
        vtable_path="$WPS_DIR/ungrib/Variable_Tables/$vtable"
    fi
    require_nonempty_file "$stage" "$source / VTABLE" "$vtable_path"
    manifest_event forcing ungrib "$source" "$vtable_path" "${forcing_files[@]}"
    ln -sfn "$vtable_path" Vtable
    status_ok "$stage" "$source / VTABLE" "Vtable -> $vtable_path"

    rm -f GRIBFILE.*
    status_info "$stage" "$source / LINK_GRIB" "Linking ${#forcing_files[@]} GRIB file(s)"
    ./link_grib.csh "${forcing_files[@]}" \
        || fail_stage "$stage" "$source / LINK_GRIB" "link_grib.csh failed"
    mapfile -t grib_links < <(compgen -G 'GRIBFILE.*' | sort)
    [[ ${#grib_links[@]} -gt 0 ]] || fail_stage "$stage" "$source / LINK_GRIB" \
        "No GRIBFILE.* links were created"
    status_ok "$stage" "$source / LINK_GRIB" "${#grib_links[@]} GRIBFILE link(s) created"

    nml="namelist.ungrib_${source}.wps"
    python3 "$WORKFLOW_ROOT/lib/config_tool.py" generate-ungrib "$CASE_CONFIG" "$source" "$nml" \
        || fail_stage "$stage" "$source / GENERATE_NAMELIST" "Could not generate $nml"
    cp -f "$nml" namelist.wps
    status_ok "$stage" "$source / GENERATE_NAMELIST" "$nml"

    log="ungrib_${source}.log"
    rm -f "$log" ungrib.log "${prefix}:"*
    status_info "$stage" "$source / RUN" "Executing ungrib.exe with prefix '$prefix'"
    set +e
    slurm_srun ./ungrib.exe > "$log" 2>&1
    rc=$?
    set -e
    [[ $rc -eq 0 ]] || fail_stage "$stage" "$source / RUN" \
        "ungrib.exe returned exit code $rc" "$log"
    require_success_marker "$stage" "$source / RUN" \
        "Successful completion of ungrib." "$log"
    status_ok "$stage" "$source / RUN" "ungrib.exe completed"

    mapfile -t prefix_files < <(compgen -G "${prefix}:*" | sort)
    [[ ${#prefix_files[@]} -gt 0 ]] || fail_stage "$stage" "$source / VERIFY_OUTPUT" \
        "No ${prefix}:* intermediate files were created" "$log"
    status_ok "$stage" "$source / VERIFY_OUTPUT" \
        "${#prefix_files[@]} ${prefix}:* file(s) created"
done

rm -f GRIBFILE.*
validate_ungrib_outputs
stage_mark_success ungrib
