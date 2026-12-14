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

# Select an environment by name, or resolve its file without loading it.
# Sourcing preserves the interactive workflow; --path supports per-run selection.

ENV_DIR="${WRF_ENV_DIR:-$HOME/SRC/WRF-System/env}"

select_environment_file() {
    case "$1" in
        baseline) printf '%s\n' "$ENV_DIR/cesga_wrf_4.7.1.sh" ;;
        misol)    printf '%s\n' "$ENV_DIR/cesga_wrf_misol.sh" ;;
        ENE-WPS)  printf '%s\n' "$ENV_DIR/cesga_wps_ENE.sh" ;;
        ENE-WRF)  printf '%s\n' "$ENV_DIR/cesga_wrf_ENE.sh" ;;
        *) return 1 ;;
    esac
}

if [[ "${1:-}" == "--path" ]]; then
    select_environment_file "${2:-}" || {
        echo "Unknown environment: ${2:-}" >&2
        exit 2
    }
    exit 0
fi

if [[ "${1:-}" == "status" ]]; then
    printf '\nEnvironment status:\n'
    printf '  ENV_FILE     = %s\n' "${ENV_FILE:-not selected}"
    printf '  WRF_ENV_NAME = %s\n' "${WRF_ENV_NAME:-not loaded}"
    printf '  WRF_DIR      = %s\n' "${WRF_DIR:-not loaded}"
    printf '  WPS_DIR      = %s\n' "${WPS_DIR:-not loaded}"
    return 0 2>/dev/null || exit 0
fi
ENV_FILE=$(select_environment_file "${1:-}") || {
    echo 'Usage: source select_env.sh {baseline|misol|ENE-WPS|ENE-WRF|status}' >&2
    return 1 2>/dev/null || exit 1
}
export ENV_FILE
# shellcheck disable=SC1090
source "$ENV_FILE" || { return 1 2>/dev/null || exit 1; }
printf '\nEnvironment loaded:\n'
printf '  ENV_FILE     = %s\n' "$ENV_FILE"
printf '  WRF_ENV_NAME = %s\n' "${WRF_ENV_NAME:-not defined}"
printf '  WRF_DIR      = %s\n' "${WRF_DIR:-not defined}"
printf '  WPS_DIR      = %s\n' "${WPS_DIR:-not defined}"
