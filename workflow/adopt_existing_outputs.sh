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

# Explicitly register already-existing outputs as SUCCESS under the new safety
# system. Adoption is deliberately strict: a compatible saved configuration
# (fixed-name, archived, or legacy snapshot) must match the CURRENT stage
# fingerprint and predate the outputs.
# This prevents an old date/domain/forcing setup from being adopted into a new case.
#
# Usage:
#   ./adopt_existing_outputs.sh CASE_CONFIG geogrid ungrib metgrid
#   ./adopt_existing_outputs.sh CASE_CONFIG real
#   ./adopt_existing_outputs.sh CASE_CONFIG wrf

set -Eeuo pipefail
WORKFLOW_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
CASE_CONFIG=$(readlink -f "${1:-}")
shift || true

if [[ -z "${CASE_CONFIG:-}" || ! -f "$CASE_CONFIG" || $# -eq 0 ]]; then
    echo "Usage: $0 CASE_CONFIG STAGE [STAGE ...]" >&2
    echo "Stages: geogrid ungrib mod_levs metgrid real wrf" >&2
    exit 2
fi

bash "$WORKFLOW_ROOT/validate_case_config.sh" "$CASE_CONFIG"
# shellcheck disable=SC1091
source "$WORKFLOW_ROOT/lib/environment.sh"
load_case_environments
case_name=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" case case_name)
run_name=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" case run_name)
export CASE_ROOT="$WRF_RUN_ROOT/$case_name"
export WPS_CASE="$CASE_ROOT/${case_name}_WPS"
export WRF_CASE="$CASE_ROOT/${case_name}_WRF_${run_name}"
export CASE_CONFIG WORKFLOW_ROOT ENV_FILE WPS_ENV_FILE WRF_ENV_FILE CASE_ROOT
# shellcheck disable=SC1090
source "$WORKFLOW_ROOT/lib/common.sh"

printf 'Adopting existing outputs for case/run: %s / %s\n' "$case_name" "$run_name"
printf '%s\n' 'This does not rerun WPS/WRF. It requires a compatible saved case/run configuration,'
printf '%s\n\n' 'checks expected outputs for the CURRENT case, then records a SUCCESS fingerprint.'

overall_rc=0
adopted_stages=()
failed_stages=()

for stage in "$@"; do
    stage=${stage,,}
    case "$stage" in
        geogrid|ungrib|mod_levs|metgrid|real|wrf) ;;
        *)
            echo "Unknown stage: $stage" >&2
            overall_rc=2
            failed_stages+=("$stage")
            continue
            ;;
    esac

    printf '\n%s\n' '------------------------------------------------------------------------'
    printf 'ADOPTION CHECK: %s\n' "${stage^^}"
    printf '%s\n' '------------------------------------------------------------------------'

    # Run each stage adoption in a subshell. fail_stage() intentionally exits
    # on a failed provenance/output check; the subshell contains that exit so
    # the remaining requested stages are still inspected and reported.
    if ( adopt_existing_stage "$stage" ); then
        adopted_stages+=("$stage")
    else
        rc=$?
        (( overall_rc == 0 )) && overall_rc=$rc
        failed_stages+=("$stage")
    fi
done

printf '\n%s\n' '========================================================================'
printf '%s\n' 'ADOPTION SUMMARY'
printf '%s\n' '========================================================================'

if (( ${#adopted_stages[@]} > 0 )); then
    printf 'Adopted successfully : %s\n' "${adopted_stages[*]}"
else
    printf '%s\n' 'Adopted successfully : none'
fi

if (( ${#failed_stages[@]} > 0 )); then
    printf 'Not adopted          : %s\n' "${failed_stages[*]}"
    printf '\n%s\n' 'RESULT: ONE OR MORE REQUESTED STAGES WERE NOT ADOPTED'
else
    printf '%s\n' 'Not adopted          : none'
    printf '\n%s\n' 'RESULT: ALL REQUESTED STAGES ADOPTED SUCCESSFULLY'
fi
printf '%s\n' '========================================================================'

exit "$overall_rc"
