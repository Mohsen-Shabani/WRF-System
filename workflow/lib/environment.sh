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

# Per-case/run environment selection. This is sourced by the controller,
# dry-run and adoption scripts; batch stages load only their stage environment.
# With no &case environment selectors, respect the shell's selected ENV_FILE.

case_env_get() {
    python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" case "$1" "${2:-}"
}

resolve_named_environment() {
    local key="$1" path
    path=$(bash "$WORKFLOW_ROOT/select_env.sh" --path "$key") || {
        echo "[FAILED] ENVIRONMENT: unknown selection '$key'" >&2
        return 1
    }
    printf '%s\n' "$path"
}

resolve_case_environment_files() {
    local chosen wps_chosen wrf_chosen legacy
    chosen=$(case_env_get env_name "")
    wps_chosen=$(case_env_get wps_env_name "$chosen")
    wrf_chosen=$(case_env_get wrf_env_name "$chosen")
    legacy="${ENV_FILE:-$HOME/SRC/WRF-System/env/cesga_wrf_env.sh}"

    if [[ -n "$wps_chosen" ]]; then
        WPS_ENV_FILE=$(resolve_named_environment "$wps_chosen") || return 1
    else
        WPS_ENV_FILE="$legacy"
    fi
    if [[ -n "$wrf_chosen" ]]; then
        WRF_ENV_FILE=$(resolve_named_environment "$wrf_chosen") || return 1
    else
        WRF_ENV_FILE="$legacy"
    fi
    WPS_ENV_FILE=$(readlink -m -- "$WPS_ENV_FILE")
    WRF_ENV_FILE=$(readlink -m -- "$WRF_ENV_FILE")
    [[ -f "$WPS_ENV_FILE" ]] || { echo "[FAILED] ENVIRONMENT: missing WPS env file: $WPS_ENV_FILE" >&2; return 1; }
    [[ -f "$WRF_ENV_FILE" ]] || { echo "[FAILED] ENVIRONMENT: missing WRF env file: $WRF_ENV_FILE" >&2; return 1; }
    export WPS_ENV_FILE WRF_ENV_FILE
    # Compatibility for existing helper scripts and status output.
    ENV_FILE="$WRF_ENV_FILE"
    export ENV_FILE
}

load_case_environments() {
    local wps_root wrf_root selected_wps selected_wrf selected_geog
    resolve_case_environment_files || return 1
    # Sources run sequentially in this controller process, never across runs.
    # Stage scripts independently load the appropriate file on compute nodes.
    # Ensure no paths leak from a previously sourced environment.
    unset WPS_DIR WPS_GEOG_DIR WRF_RUN_ROOT
    # shellcheck disable=SC1090
    source "$WPS_ENV_FILE"
    selected_wps="${WPS_DIR:-}"
    selected_geog="${WPS_GEOG_DIR:-}"
    wps_root="${WRF_RUN_ROOT:-}"
    [[ -n "$selected_wps" && -n "$selected_geog" && -n "$wps_root" ]] || {
        echo "[FAILED] ENVIRONMENT: WPS selection must define WPS_DIR, WPS_GEOG_DIR and WRF_RUN_ROOT" >&2
        return 1
    }

    # Prevent stale WRF_DIR or WRF_RUN_ROOT from a previously sourced environment
    # being mistaken for values supplied by the selected file.
    unset WRF_DIR WRF_RUN_ROOT
    # shellcheck disable=SC1090
    source "$WRF_ENV_FILE"
    selected_wrf="${WRF_DIR:-}"
    wrf_root="${WRF_RUN_ROOT:-}"
    [[ -n "$selected_wrf" && -n "$wrf_root" ]] || {
        echo "[FAILED] ENVIRONMENT: WRF selection must define WRF_DIR and WRF_RUN_ROOT" >&2
        return 1
    }
    if [[ "$(readlink -m "$wrf_root")" != "$(readlink -m "$wps_root")" ]]; then
        echo "[FAILED] ENVIRONMENT: WPS and WRF environments have different WRF_RUN_ROOT values" >&2
        printf '  WPS: %s\n  WRF: %s\n' "$wps_root" "$wrf_root" >&2
        return 1
    fi
    WPS_EXEC_DIR="$selected_wps"
    WRF_EXEC_DIR="$selected_wrf"
    WPS_DIR="$selected_wps"
    WRF_DIR="$selected_wrf"
    WPS_GEOG_DIR="$selected_geog"
    WRF_RUN_ROOT="$wps_root"
    ENV_FILE="$WRF_ENV_FILE"
    export WPS_EXEC_DIR WRF_EXEC_DIR WPS_DIR WRF_DIR WPS_GEOG_DIR WRF_RUN_ROOT ENV_FILE
}
