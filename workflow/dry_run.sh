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
WORKFLOW_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
CASE_CONFIG=$(readlink -f "${1:-$WORKFLOW_ROOT/case_config.nml}")

[[ -f "$CASE_CONFIG" ]] || { echo "Missing config: $CASE_CONFIG" >&2; exit 2; }

if [[ "${VALIDATED_BY_CONTROLLER:-0}" != "1" ]]; then
    bash "$WORKFLOW_ROOT/validate_case_config.sh" "$CASE_CONFIG"
fi
if [[ "${ENV_LOADED_BY_CONTROLLER:-0}" != "1" ]]; then
    # shellcheck disable=SC1091
    source "$WORKFLOW_ROOT/lib/environment.sh"
    load_case_environments
fi

case_name=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" case case_name)
run_name=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" case run_name)
export CASE_ROOT="$WRF_RUN_ROOT/$case_name"
export WPS_CASE="$CASE_ROOT/${case_name}_WPS"
export WRF_CASE="$CASE_ROOT/${case_name}_WRF_${run_name}"
export CASE_CONFIG WORKFLOW_ROOT ENV_FILE WPS_ENV_FILE WRF_ENV_FILE CASE_ROOT
DRY_DIR="$CASE_ROOT/${case_name}_DRYRUN_${run_name}"
mkdir -p "$CASE_ROOT" "$DRY_DIR"

# shellcheck disable=SC1090
source "$WORKFLOW_ROOT/lib/common.sh"

printf '\n========================================================================\n'
printf 'DRY RUN: %s / %s\n' "$case_name" "$run_name"
printf '========================================================================\n'
printf 'WPS env     : %s\n' "$WPS_ENV_FILE"
printf 'WRF env     : %s\n' "$WRF_ENV_FILE"
printf 'Case root   : %s\n' "$CASE_ROOT"
printf 'WPS case    : %s\n' "$WPS_CASE"
printf 'WRF case    : %s\n' "$WRF_CASE"
printf 'Preview dir : %s\n' "$DRY_DIR"
printf 'No Slurm jobs will be submitted.\n\n'

# If a skipped upstream stage will be reused by an enabled downstream stage,
# dry-run performs the same SUCCESS/fingerprint/output checks as a real run.
preflight_reuse_dependencies

# Validate run-local turbine source files without staging or modifying them.
if [[ "$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" workflow run_real .true.)" == '.true.' || \
      "$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" workflow run_wrf .true.)" == '.true.' ]]; then
    python3 "$WORKFLOW_ROOT/lib/turbine_inputs.py" --config "$CASE_CONFIG" --source-dir "$(dirname "$CASE_CONFIG")" --run-dir "$WRF_CASE" --check
    IOFIELDS_INPUT_DIR=$(dirname "$CASE_CONFIG")
    export IOFIELDS_INPUT_DIR
    python3 "$WORKFLOW_ROOT/lib/iofields_inputs.py" --config "$CASE_CONFIG" \
        --source-dir "$IOFIELDS_INPUT_DIR" --check
    python3 "$WORKFLOW_ROOT/lib/windfarm_reports.py" inputs --config "$CASE_CONFIG" \
        --source-dir "$(dirname "$CASE_CONFIG")" --run-dir "$WRF_CASE" \
        --wrf-dir "$WRF_DIR" --phase DRY_RUN --check
fi

python3 "$WORKFLOW_ROOT/lib/config_tool.py" generate-geogrid \
    "$CASE_CONFIG" "$DRY_DIR/namelist.geogrid.wps" "$WPS_GEOG_DIR" "$WPS_DIR"
echo "[OK] DRY_RUN / GENERATE namelist.geogrid.wps"

mapfile -t sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" sources "$CASE_CONFIG")
common_forcing_dir=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" forcing forcing_dir "")
for source in "${sources[@]}"; do
    sec="forcing_${source}"
    python3 "$WORKFLOW_ROOT/lib/config_tool.py" generate-ungrib \
        "$CASE_CONFIG" "$source" "$DRY_DIR/namelist.ungrib_${source}.wps"
    forcing_dir=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" "$sec" forcing_dir "$common_forcing_dir")
    pattern=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" "$sec" file_pattern)
    if ! workflow_bool run_ungrib .true.; then
        echo "[SKIPPED] DRY_RUN / FORCING_${source}: UNGRIB disabled"
        continue
    fi
    selected=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" forcing-files "$CASE_CONFIG" "$source") || exit 1
    mapfile -t files <<< "$selected"
    echo "[OK] DRY_RUN / FORCING_${source}: ${#files[@]} file(s) match"
done

python3 "$WORKFLOW_ROOT/lib/config_tool.py" generate-metgrid \
    "$CASE_CONFIG" "$DRY_DIR/namelist.metgrid.wps" "$WPS_DIR" "$WPS_GEOG_DIR"
echo "[OK] DRY_RUN / GENERATE namelist.metgrid.wps"
if [[ "$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" workflow run_mod_levs .false.)" == '.true.' ]]; then
    python3 "$WORKFLOW_ROOT/lib/config_tool.py" generate-mod-levs \
        "$CASE_CONFIG" "$DRY_DIR/namelist.mod_levs.wps"
    echo "[OK] DRY_RUN / GENERATE namelist.mod_levs.wps"
    mapfile -t mod_sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" list "$CASE_CONFIG" workflow mod_levs_sources)
    for source in "${mod_sources[@]}"; do
        prefix=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" "forcing_${source}" prefix)
        echo "[PLAN] MOD_LEVS / $source: ${prefix}:* -> ${prefix}_MOD:*"
    done
fi

start_times=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" expected-times "$CASE_CONFIG" wrf 1)
first_met="$WPS_CASE/met_em.d01.${start_times%%$'\n'*}.nc"
if [[ -s "$first_met" ]]; then
    python3 "$WORKFLOW_ROOT/lib/config_tool.py" generate-wrf \
        "$CASE_CONFIG" "$first_met" "$DRY_DIR/namelist.input.preview" \
        > "$DRY_DIR/derived_metgrid_metadata.txt"
    echo "[OK] DRY_RUN / GENERATE namelist.input.preview"
else
    echo "[INFO] DRY_RUN / NAMELIST_INPUT"
    echo "       No existing met_em.d01 file was found in $WPS_CASE"
    echo "       namelist.input generation is deferred until METGRID succeeds."
fi

printf '\nStage fingerprints (first 16 characters):\n'
for stage in geogrid ungrib mod_levs metgrid real wrf; do
    fp=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" fingerprint "$CASE_CONFIG" "$stage")
    printf '  %-8s %.16s\n' "$stage" "$fp"
done

printf '\nPlanned stage sequence:\n'
for key in run_geogrid run_ungrib run_mod_levs run_metgrid run_real run_wrf; do
    val=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" workflow "$key" ".false.")
    printf '  %-13s %s\n' "$key" "$val"
done
printf '\nDRY RUN COMPLETED SUCCESSFULLY\n'
