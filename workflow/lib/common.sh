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

# Shared shell helpers for stage scripts and the master controller.

set -Eeuo pipefail

status_ok()   { printf '[OK] %s / %s\n' "$1" "$2"; [[ ${3:-} ]] && printf '     %s\n' "$3" || true; }
status_info() { printf '[INFO] %s / %s\n' "$1" "$2"; [[ ${3:-} ]] && printf '       %s\n' "$3" || true; }
status_fail() { printf '[FAILED] %s / %s\n' "$1" "$2" >&2; [[ ${3:-} ]] && printf '         %s\n' "$3" >&2 || true; }

is_true() {
    case "${1,,}" in .true.|true|t|yes|1) return 0 ;; *) return 1 ;; esac
}

fail_stage() {
    local stage="$1" step="$2" message="$3" log_file="${4:-}"
    echo >&2
    echo '========================================================================' >&2
    status_fail "$stage" "$step" "$message"
    if [[ -n "$log_file" && -f "$log_file" ]]; then
        echo '------------------------------------------------------------------------' >&2
        echo "Last 30 lines of $log_file:" >&2
        tail -n 30 "$log_file" >&2 || true
    fi
    echo '========================================================================' >&2
    exit 1
}

require_nonempty_file() {
    local stage="$1" step="$2" file="$3"
    [[ -s "$file" ]] || fail_stage "$stage" "$step" "Required non-empty file not found: $file"
}

require_success_marker() {
    local stage="$1" step="$2" marker="$3" log="$4"
    grep -Fq "$marker" "$log" || fail_stage "$stage" "$step" \
        "Success marker not found: $marker" "$log"
}

config_get() {
    python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" "$1" "$2" "${3:-}"
}

config_raw() {
    python3 "$WORKFLOW_ROOT/lib/config_tool.py" raw "$CASE_CONFIG" "$1" "$2"
}

workflow_bool() {
    local key="$1" default="${2:-.true.}"
    is_true "$(config_get workflow "$key" "$default")"
}

load_wrf_environment() {
    local stage="${1:-wrf}" chosen_file
    local keep_case_root="${CASE_ROOT:-}" keep_wps_case="${WPS_CASE:-}"
    local keep_wrf_case="${WRF_CASE:-}" keep_case_config="${CASE_CONFIG:-}"
    local keep_workflow_root="${WORKFLOW_ROOT:-}" keep_env_file="${ENV_FILE:-}"
    local keep_wps_env_file="${WPS_ENV_FILE:-${ENV_FILE:-}}"
    local keep_wrf_env_file="${WRF_ENV_FILE:-${ENV_FILE:-}}"
    local keep_wps_exec="${WPS_EXEC_DIR:-}" keep_wrf_exec="${WRF_EXEC_DIR:-}"

    case "$stage" in
        geogrid|ungrib|mod_levs|metgrid) chosen_file="$keep_wps_env_file" ;;
        real|wrf) chosen_file="$keep_wrf_env_file" ;;
        *) echo "Unknown WRF/WPS stage: $stage" >&2; return 1 ;;
    esac
    [[ -n "$chosen_file" && -f "$chosen_file" ]] || {
        echo "[FAILED] ENVIRONMENT: missing selected file for $stage: $chosen_file" >&2
        return 1
    }
    # shellcheck disable=SC1090
    source "$chosen_file"
    export CASE_ROOT="$keep_case_root"
    export WPS_CASE="$keep_wps_case"
    export WRF_CASE="$keep_wrf_case"
    export CASE_CONFIG="$keep_case_config"
    export WORKFLOW_ROOT="$keep_workflow_root"
    export ENV_FILE="$keep_env_file"
    export WPS_ENV_FILE="$keep_wps_env_file"
    export WRF_ENV_FILE="$keep_wrf_env_file"
    export WPS_EXEC_DIR="$keep_wps_exec"
    export WRF_EXEC_DIR="$keep_wrf_exec"
    # Keep software identities consistent even with different WPS/WRF toolchains.
    [[ -n "$keep_wps_exec" ]] && export WPS_DIR="$keep_wps_exec"
    [[ -n "$keep_wrf_exec" ]] && export WRF_DIR="$keep_wrf_exec"
    status_info "${stage^^}" "ENVIRONMENT" "$chosen_file"
}


prepare_wps_geog_link() {
    local stage="${1:-GEOGRID}"

    [[ -n "${WPS_CASE:-}" ]] || \
        fail_stage "$stage" "WPS_GEOG_LINK" "WPS_CASE is not defined"

    [[ -n "${WPS_GEOG_DIR:-}" ]] || \
        fail_stage "$stage" "WPS_GEOG_LINK" "WPS_GEOG_DIR is not defined"

    [[ -d "$WPS_GEOG_DIR" ]] || \
        fail_stage "$stage" "WPS_GEOG_LINK" \
        "WPS geography directory does not exist: $WPS_GEOG_DIR"

    mkdir -p "$WPS_CASE"
    ln -sfn "$WPS_GEOG_DIR" "$WPS_CASE/WPS_GEOG"

    [[ -L "$WPS_CASE/WPS_GEOG" ]] || \
        fail_stage "$stage" "WPS_GEOG_LINK" \
        "Failed to create symbolic link: $WPS_CASE/WPS_GEOG"

    [[ -d "$WPS_CASE/WPS_GEOG" ]] || \
        fail_stage "$stage" "WPS_GEOG_LINK" \
        "WPS_GEOG link target is not a readable directory: $WPS_CASE/WPS_GEOG"

    status_ok "$stage" "WPS_GEOG_LINK" \
        "WPS_GEOG -> $(readlink "$WPS_CASE/WPS_GEOG")"
}

link_wrf_runtime() {
    cd "$WRF_CASE"
    local iofields_list
    # Protect any explicitly configured private I/O file from the WRF/run
    # runtime linker. Each must remain a regular, checked run-local copy.
    iofields_list=""
    if [[ -n "${CASE_CONFIG:-}" ]]; then
        local iofields_helper="${WORKFLOW_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/lib/iofields_inputs.py"
        iofields_list=$(python3 "$iofields_helper" \
            --config "$CASE_CONFIG" --list) || fail_stage "WRF" "IOFIELDS" "Cannot read iofields_filename"
    fi
    for f in "$WRF_DIR"/run/*; do
        local b
        b=$(basename "$f")
        if [[ -f "$b" && ! -L "$b" ]] && grep -Fxq -- "$b" <<< "$iofields_list"; then
            continue
        fi
        case "$b" in
            namelist.input|wrf.exe|real.exe|ndown.exe|tc.exe) continue ;;
            wind*)
                # A regular wind* input belongs to this run. Never replace it
                # with a link to the installation's WRF/run directory.
                [[ -e "$b" && ! -L "$b" ]] && continue
                ;;
        esac
        ln -sfn "$f" "$b"
    done
    ln -sfn "$WRF_DIR/main/real.exe" real.exe
    ln -sfn "$WRF_DIR/main/wrf.exe" wrf.exe
}

# -----------------------------------------------------------------------------
# Stage status, fingerprints, archive/quarantine, and cancellation handling.
# -----------------------------------------------------------------------------

stage_case_dir() {
    case "${1,,}" in
        geogrid|ungrib|mod_levs|metgrid) printf '%s\n' "$WPS_CASE" ;;
        real|wrf)               printf '%s\n' "$WRF_CASE" ;;
        *) return 1 ;;
    esac
}

stage_software_identity() {
    local stage="${1,,}" dir commit
    case "$stage" in
        geogrid|ungrib|mod_levs|metgrid) dir="${WPS_EXEC_DIR:-$WPS_DIR}" ;;
        real|wrf) dir="${WRF_EXEC_DIR:-$WRF_DIR}" ;;
        *) return 1 ;;
    esac
    commit=$(git -C "$dir" rev-parse HEAD 2>/dev/null || true)
    if [[ -n "$commit" ]]; then
        printf '%s@%s\n' "$dir" "$commit"
    else
        printf '%s\n' "$dir"
    fi
}

stage_fingerprint() {
    python3 "$WORKFLOW_ROOT/lib/config_tool.py" fingerprint "$CASE_CONFIG" "${1,,}"
}

stage_fingerprint_data() {
    python3 "$WORKFLOW_ROOT/lib/config_tool.py" fingerprint-data "$CASE_CONFIG" "${1,,}"
}

marker_value() {
    local file="$1" key="$2"
    awk -F= -v k="$key" '$1==k {sub($1"=", ""); print; exit}' "$file" 2>/dev/null || true
}

# Manifest is supplementary provenance, not a substitute for stage SUCCESS records.
manifest_event() {
    [[ -n "${RUN_MANIFEST:-}" ]] || return 0
    python3 "$WORKFLOW_ROOT/lib/run_manifest.py" "$RUN_MANIFEST" "$@" || {
        echo "[WARNING] Run manifest update failed: $*" >&2
        return 0
    }
}

write_stage_marker() {
    local stage="${1,,}" state="$2" extra="${3:-}"
    local case_dir status_dir marker fingerprint software
    case_dir=$(stage_case_dir "$stage")
    status_dir="$case_dir/status"
    mkdir -p "$status_dir"
    marker="$status_dir/${stage}.${state}"
    fingerprint=$(stage_fingerprint "$stage")
    software=$(stage_software_identity "$stage")
    {
        printf 'stage=%s\n' "$stage"
        printf 'state=%s\n' "$state"
        printf 'job_id=%s\n' "${SLURM_JOB_ID:-manual}"
        printf 'timestamp_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
        printf 'fingerprint=%s\n' "$fingerprint"
        printf 'software=%s\n' "$software"
        printf 'case_config=%s\n' "$CASE_CONFIG"
        [[ -n "$extra" ]] && printf 'detail=%s\n' "$extra"
    } > "$marker"
    stage_fingerprint_data "$stage" > "$status_dir/${stage}.config"
    manifest_event state "$stage" "$state" "$marker"
}

archive_matches() {
    local base_dir="$1" dest="$2"; shift 2
    local pattern p src moved=0
    mkdir -p "$dest"
    for pattern in "$@"; do
        while IFS= read -r p; do
            src="$base_dir/$p"
            [[ -e "$src" || -L "$src" ]] || continue
            mv -f -- "$src" "$dest/"
            moved=1
        done < <(cd "$base_dir" && compgen -G "$pattern" || true)
    done
    if (( moved == 0 )); then
        rmdir "$dest" 2>/dev/null || true
        return 1
    fi
    return 0
}

stage_archive_existing() {
    local stage="${1,,}" case_dir="$2"; shift 2
    workflow_bool archive_previous_outputs .true. || {
        local pat p
        for pat in "$@"; do
            while IFS= read -r p; do
                rm -rf -- "$case_dir/$p"
            done < <(cd "$case_dir" && compgen -G "$pat" || true)
        done
        return 0
    }

    local stamp dest
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    dest="$case_dir/archive/${stage}_${SLURM_JOB_ID:-manual}_${stamp}"
    if archive_matches "$case_dir" "$dest" "$@"; then
        local success="$case_dir/status/${stage}.SUCCESS"
        local cfg="$case_dir/status/${stage}.config"
        [[ -f "$success" ]] && cp -f "$success" "$dest/previous.SUCCESS" || true
        [[ -f "$cfg" ]] && cp -f "$cfg" "$dest/previous.config" || true
        status_info "${stage^^}" "ARCHIVE_PREVIOUS" "$dest"
    fi
}



stage_recover_orphaned() {
    local stage="${1,,}" case_dir="$2"; shift 2
    local running="$case_dir/status/${stage}.RUNNING"
    [[ -f "$running" ]] || return 0
    local old_job stamp dest
    old_job=$(marker_value "$running" job_id)
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    dest="$case_dir/failed/${stage}_${old_job:-orphan}_${stamp}"
    if archive_matches "$case_dir" "$dest" "$@"; then
        printf '%s
' 'ORPHANED_PREVIOUS_ATTEMPT' > "$dest/ATTEMPT_STATE"
        cp -f "$CASE_CONFIG" "$dest/case_config.used.nml" 2>/dev/null || true
        status_info "${stage^^}" "RECOVER_ORPHAN" "$dest"
    fi
    rm -f "$running"
    SLURM_JOB_ID="${old_job:-orphan}" write_stage_marker "$stage" "FAILED" "orphaned_running_marker_recovered=true"
}

stage_patterns_for_name() {
    local stage="${1,,}"
    RECOVERY_PATTERNS=()
    case "$stage" in
        geogrid)
            RECOVERY_PATTERNS=('geo_em.d0*.nc' 'geogrid.log' 'namelist.geogrid.wps') ;;
        ungrib)
            RECOVERY_PATTERNS=('GRIBFILE.*' 'ungrib.log' 'namelist.ungrib_*.wps')
            mapfile -t _p_sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" sources "$CASE_CONFIG")
            local source prefix
            for source in "${_p_sources[@]}"; do
                prefix=$(config_get "forcing_${source}" prefix)
                RECOVERY_PATTERNS+=("${prefix}:*" "ungrib_${source}.log")
            done ;;
        mod_levs)
            RECOVERY_PATTERNS=('namelist.mod_levs.wps' 'mod_levs_*.log')
            mapfile -t _mod_sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" list "$CASE_CONFIG" workflow mod_levs_sources)
            local mod_src mod_prefix
            for mod_src in "${_mod_sources[@]}"; do
                mod_prefix=$(config_get "forcing_${mod_src}" prefix)
                RECOVERY_PATTERNS+=("${mod_prefix}_MOD:*")
            done ;;
        metgrid)
            RECOVERY_PATTERNS=('met_em.d0*.nc' 'metgrid.log' 'namelist.metgrid.wps') ;;
        real)
            RECOVERY_PATTERNS=('wrfinput_d0*' 'wrfbdy_d01' 'wrflowinp_d0*' 'rsl.out.*' 'rsl.error.*' 'namelist.input' 'namelist.input.generated' 'namelist_metadata.log') ;;
        wrf)
            RECOVERY_PATTERNS=('wrfout_d0*' 'wrfrst_d0*' 'rsl.out.*' 'rsl.error.*') ;;
        *) return 1 ;;
    esac
}

recover_stage_after_scheduler_failure() {
    local stage="${1,,}" scheduler_state="$2" jid="$3"
    local case_dir stamp dest marker_state
    case_dir=$(stage_case_dir "$stage")
    stage_patterns_for_name "$stage" || return 0
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    dest="$case_dir/failed/${stage}_${jid}_${stamp}"
    if workflow_bool quarantine_failed_outputs .true.; then
        if archive_matches "$case_dir" "$dest" "${RECOVERY_PATTERNS[@]}"; then
            printf '%s
' "$scheduler_state" > "$dest/ATTEMPT_STATE"
            cp -f "$CASE_CONFIG" "$dest/case_config.used.nml" 2>/dev/null || true
            status_info "${stage^^}" "SCHEDULER_RECOVERY" "$dest"
        fi
    fi
    rm -f "$case_dir/status/${stage}.RUNNING"
    case "$scheduler_state" in
        CANCELLED*|TIMEOUT*|PREEMPTED*) marker_state="CANCELLED" ;;
        *) marker_state="FAILED" ;;
    esac
    SLURM_JOB_ID="$jid" write_stage_marker "$stage" "$marker_state" "scheduler_state=$scheduler_state"
}

STAGE_ACTIVE=0
STAGE_FINALIZED=0
STAGE_CANCELLED=0
STAGE_NAME=""
STAGE_CASE_DIR=""
declare -a STAGE_OUTPUT_PATTERNS=()

_stage_quarantine_current() {
    (( STAGE_ACTIVE == 1 )) || return 0
    local state="$1" stamp dest
    if ! workflow_bool quarantine_failed_outputs .true.; then
        local pat p
        for pat in "${STAGE_OUTPUT_PATTERNS[@]}"; do
            while IFS= read -r p; do
                rm -rf -- "$STAGE_CASE_DIR/$p"
            done < <(cd "$STAGE_CASE_DIR" && compgen -G "$pat" || true)
        done
        return 0
    fi
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    dest="$STAGE_CASE_DIR/failed/${STAGE_NAME}_${SLURM_JOB_ID:-manual}_${stamp}"
    if archive_matches "$STAGE_CASE_DIR" "$dest" "${STAGE_OUTPUT_PATTERNS[@]}"; then
        printf '%s\n' "$state" > "$dest/ATTEMPT_STATE"
        cp -f "$CASE_CONFIG" "$dest/case_config.used.nml" 2>/dev/null || true
        status_info "${STAGE_NAME^^}" "QUARANTINE" "$dest"
    fi
}

_stage_signal() {
    STAGE_CANCELLED=1
    exit "$1"
}

_stage_on_exit() {
    local rc="$1"
    (( STAGE_ACTIVE == 1 )) || return 0
    (( STAGE_FINALIZED == 1 )) && return 0

    # Reaching shell exit without stage_mark_success is never considered valid,
    # even if the shell exit code happened to be zero (e.g. interrupted wait).
    local state="FAILED"
    (( STAGE_CANCELLED == 1 )) && state="CANCELLED"
    _stage_quarantine_current "$state" || true
    rm -f "$STAGE_CASE_DIR/status/${STAGE_NAME}.RUNNING"
    write_stage_marker "$STAGE_NAME" "$state" "exit_code=$rc"
}

stage_begin() {
    local stage="${1,,}" case_dir="$2"; shift 2
    STAGE_NAME="$stage"
    STAGE_CASE_DIR="$case_dir"
    STAGE_OUTPUT_PATTERNS=("$@")
    STAGE_ACTIVE=1
    STAGE_FINALIZED=0
    STAGE_CANCELLED=0

    mkdir -p "$case_dir/status" "$case_dir/failed" "$case_dir/archive"
    rm -f "$case_dir/status/${stage}.RUNNING" \
          "$case_dir/status/${stage}.FAILED" \
          "$case_dir/status/${stage}.CANCELLED" \
          "$case_dir/status/${stage}.SUCCESS"
    write_stage_marker "$stage" "RUNNING"

    trap '_stage_signal 143' TERM HUP
    trap '_stage_signal 130' INT
    trap '_stage_on_exit $?' EXIT
}

stage_mark_success() {
    local stage="${1,,}"
    rm -f "$STAGE_CASE_DIR/status/${stage}.RUNNING" \
          "$STAGE_CASE_DIR/status/${stage}.FAILED" \
          "$STAGE_CASE_DIR/status/${stage}.CANCELLED"
    write_stage_marker "$stage" "SUCCESS"
    STAGE_FINALIZED=1
    STAGE_ACTIVE=0
    trap - EXIT TERM HUP INT
    status_ok "${stage^^}" "STATUS" "Recorded status/${stage}.SUCCESS"
}

# -----------------------------------------------------------------------------
# Reuse validation. A skipped upstream stage is accepted only when both the
# SUCCESS record and the expected output files match the current configuration.
# -----------------------------------------------------------------------------

require_stage_success_record() {
    local stage="${1,,}" override_dir="${2:-}" case_dir marker saved current saved_software current_software tmp
    case_dir="${override_dir:-$(stage_case_dir "$stage")}" 
    marker="$case_dir/status/${stage}.SUCCESS"
    [[ -s "$marker" ]] || fail_stage "REUSE" "${stage^^}" \
        "Missing $marker. Existing files are not trusted without a SUCCESS record. Rerun the stage, or explicitly adopt verified legacy outputs with adopt_existing_outputs.sh."

    saved=$(marker_value "$marker" fingerprint)
    current=$(stage_fingerprint "$stage")
    if [[ "$saved" != "$current" ]]; then
        echo "Configuration fingerprint changed for reused stage ${stage^^}:" >&2
        tmp=$(mktemp)
        stage_fingerprint_data "$stage" > "$tmp"
        if [[ -f "$case_dir/status/${stage}.config" ]]; then
            diff -u "$case_dir/status/${stage}.config" "$tmp" | head -n 80 >&2 || true
        fi
        rm -f "$tmp"
        fail_stage "REUSE" "${stage^^}" \
            "Existing ${stage^^} outputs were created with a different relevant configuration. Set run_${stage}=.true."
    fi

    saved_software=$(marker_value "$marker" software)
    current_software=$(stage_software_identity "$stage")
    [[ "$saved_software" == "$current_software" ]] || fail_stage "REUSE" "${stage^^}" \
        "Software identity changed. Saved='$saved_software' current='$current_software'. Rerun ${stage^^}."
    status_ok "REUSE" "${stage^^}_STATUS" "SUCCESS record and fingerprint match"
}

validate_geogrid_outputs() {
    local base_dir="${1:-$WPS_CASE}" max_dom d f
    max_dom=$(config_get shared max_dom)
    for d in $(seq 1 "$max_dom"); do
        f="$base_dir/$(printf 'geo_em.d%02d.nc' "$d")"
        require_nonempty_file "REUSE" "GEOGRID_OUTPUT" "$f"
    done
    status_ok "REUSE" "GEOGRID_OUTPUT" "$max_dom geo_em file(s) present"
}

validate_ungrib_outputs() {
    local source prefix ts expected_file count
    mapfile -t _expected_times < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" expected-times "$CASE_CONFIG")
    mapfile -t _reuse_sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" sources "$CASE_CONFIG")
    for source in "${_reuse_sources[@]}"; do
        prefix=$(config_get "forcing_${source}" prefix)
        count=0
        for ts in "${_expected_times[@]}"; do
            # WPS intermediate names use PREFIX:YYYY-MM-DD_HH.
            expected_file="$WPS_CASE/${prefix}:${ts:0:13}"
            require_nonempty_file "REUSE" "UNGRIB_${source}" "$expected_file"
            ((count+=1))
        done
        status_ok "REUSE" "UNGRIB_${source}" "$count expected ${prefix}:timestamp file(s) present"
    done
}

validate_mod_levs_outputs() {
    local source prefix ts f count
    mapfile -t _mod_times < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" expected-times "$CASE_CONFIG")
    mapfile -t _mod_sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" list "$CASE_CONFIG" workflow mod_levs_sources)
    for source in "${_mod_sources[@]}"; do
        prefix=$(config_get "forcing_${source}" prefix)
        count=0
        for ts in "${_mod_times[@]}"; do
            f="$WPS_CASE/${prefix}_MOD:${ts:0:13}"
            require_nonempty_file "REUSE" "MOD_LEVS_${source}" "$f"
            ((count+=1))
        done
        status_ok "REUSE" "MOD_LEVS_${source}" "$count expected processed files present"
    done
}

validate_metgrid_outputs() {
    local max_dom d ts f count=0 times
    max_dom=$(config_get shared max_dom)
    for d in $(seq 1 "$max_dom"); do
        times=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" expected-times "$CASE_CONFIG" wrf "$d") || fail_stage "REUSE" "DATES" "Invalid WRF timeline"
        mapfile -t _expected_times <<< "$times"
        count=0
        for ts in "${_expected_times[@]}"; do
            f="$WPS_CASE/$(printf 'met_em.d%02d.%s.nc' "$d" "$ts")"
            require_nonempty_file "REUSE" "METGRID_OUTPUT" "$f"
            ((count+=1))
        done
        status_ok "REUSE" "METGRID_OUTPUT" "d$(printf '%02d' "$d"): $count expected met_em file(s) present"
    done
}

validate_real_outputs() {
    local max_dom d f
    max_dom=$(config_get shared max_dom)
    require_nonempty_file "REUSE" "REAL_OUTPUT" "$WRF_CASE/wrfbdy_d01"
    require_nonempty_file "REUSE" "REAL_OUTPUT" "$WRF_CASE/namelist.input"
    for d in $(seq 1 "$max_dom"); do
        f="$WRF_CASE/$(printf 'wrfinput_d%02d' "$d")"
        require_nonempty_file "REUSE" "REAL_OUTPUT" "$f"
    done
    status_ok "REUSE" "REAL_OUTPUT" "wrfinput/wrfbdy/namelist.input are present"
}

validate_wrf_outputs() {
    local max_dom d pattern
    max_dom=$(config_get shared max_dom)
    require_nonempty_file "REUSE" "WRF_LOG" "$WRF_CASE/rsl.error.0000"
    grep -Fq 'SUCCESS COMPLETE WRF' "$WRF_CASE/rsl.error.0000" || \
        fail_stage "REUSE" "WRF_LOG" "rsl.error.0000 does not contain SUCCESS COMPLETE WRF"
    for d in $(seq 1 "$max_dom"); do
        pattern=$(printf 'wrfout_d%02d_*' "$d")
        mapfile -t _wrfouts < <(compgen -G "$WRF_CASE/$pattern" | sort)
        [[ ${#_wrfouts[@]} -gt 0 ]] || fail_stage "REUSE" "WRF_OUTPUT" "No files match $WRF_CASE/$pattern"
    done
    status_ok "REUSE" "WRF_OUTPUT" "WRF success log and wrfout files present"
}

validate_reuse_stage() {
    local stage="${1,,}" base_dir source_dir
    workflow_bool validate_reuse .true. || {
        status_info "REUSE" "${stage^^}" "Reuse validation disabled explicitly in &workflow"
        return 0
    }

    if [[ "$stage" == "geogrid" && ! -s "$WPS_CASE/status/geogrid.SUCCESS" ]]; then
        source_dir=$(config_get workflow geogrid_source_dir "")
        if [[ -n "$source_dir" ]]; then
            base_dir="$source_dir"
            status_info "REUSE" "GEOGRID_SOURCE" "$source_dir"
        else
            base_dir="$WPS_CASE"
        fi
    else
        base_dir=$(stage_case_dir "$stage")
    fi

    require_stage_success_record "$stage" "$base_dir"
    case "$stage" in
        geogrid) validate_geogrid_outputs "$base_dir" ;;
        ungrib)  validate_ungrib_outputs ;;
        mod_levs) validate_mod_levs_outputs ;;
        metgrid) validate_metgrid_outputs ;;
        real)    validate_real_outputs ;;
        wrf)     validate_wrf_outputs ;;
    esac
}

# Calendar-template and glob selection use the same resolver in all stages.
preflight_forcing_files() {
    workflow_bool run_ungrib .true. || return 0
    local sources source selected count
    sources=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" sources "$CASE_CONFIG") || return 1
    [[ -n "$sources" ]] || fail_stage "PREFLIGHT" "FORCING" "No forcing sources declared"
    while IFS= read -r source; do
        selected=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" forcing-files "$CASE_CONFIG" "$source") \
            || fail_stage "PREFLIGHT" "FORCING_${source}" "Forcing selection failed"
        count=$(printf '%s\n' "$selected" | wc -l)
        status_ok "PREFLIGHT" "FORCING_${source}" "$count file(s) selected"
    done <<< "$sources"
}

preflight_reuse_dependencies() {
    local rg ru rm rr rw
    rg=$(config_get workflow run_geogrid .true.)
    ru=$(config_get workflow run_ungrib .true.)
    rm=$(config_get workflow run_metgrid .true.)
    rr=$(config_get workflow run_real .true.)
    rw=$(config_get workflow run_wrf .true.)
    local rmod
    rmod=$(config_get workflow run_mod_levs .false.)

    # Only require a skipped stage when a downstream enabled stage needs it.
    if ! is_true "$rg" && is_true "$rm"; then validate_reuse_stage geogrid; fi
    if ! is_true "$ru" && { is_true "$rm" || is_true "$rmod"; }; then validate_reuse_stage ungrib; fi
    if ! is_true "$rm" && is_true "$rr"; then validate_reuse_stage metgrid; fi
    if ! is_true "$rr" && is_true "$rw"; then validate_reuse_stage real; fi
}


# Return every output that materially proves a legacy stage exists. These are
# used only during one-time adoption of outputs created by the old workflow.
stage_adoption_output_paths() {
    local stage="${1,,}" max_dom d ts source prefix pattern f
    max_dom=$(config_get shared max_dom)
    case "$stage" in
        geogrid)
            for d in $(seq 1 "$max_dom"); do
                printf '%s\n' "$WPS_CASE/$(printf 'geo_em.d%02d.nc' "$d")"
            done
            ;;
        ungrib)
            mapfile -t _adopt_times < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" expected-times "$CASE_CONFIG")
            mapfile -t _adopt_sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" sources "$CASE_CONFIG")
            for source in "${_adopt_sources[@]}"; do
                prefix=$(config_get "forcing_${source}" prefix)
                for ts in "${_adopt_times[@]}"; do
                    printf '%s\n' "$WPS_CASE/${prefix}:${ts:0:13}"
                done
            done
            ;;
        mod_levs)
            mapfile -t _adopt_times < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" expected-times "$CASE_CONFIG")
            mapfile -t _adopt_sources < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" list "$CASE_CONFIG" workflow mod_levs_sources)
            for source in "${_adopt_sources[@]}"; do
                prefix=$(config_get "forcing_${source}" prefix)
                for ts in "${_adopt_times[@]}"; do
                    printf '%s\n' "$WPS_CASE/${prefix}_MOD:${ts:0:13}"
                done
            done ;;
        metgrid)
            mapfile -t _adopt_times < <(python3 "$WORKFLOW_ROOT/lib/config_tool.py" expected-times "$CASE_CONFIG")
            for d in $(seq 1 "$max_dom"); do
                for ts in "${_adopt_times[@]}"; do
                    printf '%s\n' "$WPS_CASE/$(printf 'met_em.d%02d.%s.nc' "$d" "$ts")"
                done
            done
            ;;
        real)
            printf '%s\n' "$WRF_CASE/wrfbdy_d01" "$WRF_CASE/namelist.input"
            for d in $(seq 1 "$max_dom"); do
                printf '%s\n' "$WRF_CASE/$(printf 'wrfinput_d%02d' "$d")"
            done
            ;;
        wrf)
            printf '%s\n' "$WRF_CASE/rsl.error.0000"
            for d in $(seq 1 "$max_dom"); do
                pattern=$(printf 'wrfout_d%02d_*' "$d")
                compgen -G "$WRF_CASE/$pattern" | sort || true
            done
            ;;
    esac
}

# Prove that legacy outputs were created under a configuration compatible with
# the CURRENT case before allowing adoption. The old controller saved
# <case_name>_<run_name>.nml before submitting stages; on reruns, the previous
# configuration is archived under CASE_ROOT/archive/config. Legacy timestamped
# and case_config.used_*.nml snapshots are accepted for backward compatibility.
# The matching snapshot must predate the files being adopted.
require_adoption_provenance() {
    local stage="${1,,}" case_dir current_fp snapshot snap_fp snap_time
    local earliest_output_time output output_time matched=""
    case_dir=$(stage_case_dir "$stage")
    current_fp=$(stage_fingerprint "$stage")

    mapfile -t _adopt_outputs < <(stage_adoption_output_paths "$stage")
    [[ ${#_adopt_outputs[@]} -gt 0 ]] || fail_stage "ADOPT" "${stage^^}_PROVENANCE" \
        "No expected outputs were found for provenance checking."

    earliest_output_time=""
    for output in "${_adopt_outputs[@]}"; do
        [[ -s "$output" ]] || fail_stage "ADOPT" "${stage^^}_PROVENANCE" \
            "Expected legacy output is missing or empty: $output"
        output_time=$(stat -c %Y "$output" 2>/dev/null || echo 0)
        if [[ -z "$earliest_output_time" || "$output_time" -lt "$earliest_output_time" ]]; then
            earliest_output_time="$output_time"
        fi
    done

    # Include the stable file and archived prior fixed-name files. Preserve
    # compatibility with older timestamped configuration snapshots.
    mapfile -t _snapshots < <({
        [[ -n "${CASE_ROOT:-}" && -d "$CASE_ROOT" ]] && \
            find "$CASE_ROOT" -maxdepth 1 -type f \( -name '*.nml' \) -print
        [[ -n "${CASE_ROOT:-}" && -d "$CASE_ROOT/archive/config" ]] && \
            find "$CASE_ROOT/archive/config" -type f -name '*.nml' -print
        [[ -d "$case_dir" ]] && \
            find "$case_dir" -maxdepth 1 -type f -name 'case_config.used_*.nml' -print
    } | sort -u)
    [[ ${#_snapshots[@]} -gt 0 ]] || fail_stage "ADOPT" "${stage^^}_PROVENANCE" \
        "No saved case/run configuration snapshot exists in ${CASE_ROOT:-$case_dir}. Cannot prove that outputs belong to the current configuration. Rerun ${stage^^} with the workflow instead of adopting."

    for snapshot in "${_snapshots[@]}"; do
        snap_fp=$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" fingerprint "$snapshot" "$stage" 2>/dev/null || true)
        [[ "$snap_fp" == "$current_fp" ]] || continue
        snap_time=$(stat -c %Y "$snapshot" 2>/dev/null || echo 0)
        # run_case saved the snapshot before jobs produced their outputs.
        if [[ "$snap_time" -le "$earliest_output_time" ]]; then
            matched="$snapshot"
            break
        fi
    done

    if [[ -z "$matched" ]]; then
        echo "No compatible legacy configuration snapshot was found for ${stage^^}." >&2
        echo "Current fingerprint: $current_fp" >&2
        echo "This commonly means the date/domain/forcing/WRF settings changed after the existing outputs were created." >&2
        fail_stage "ADOPT" "${stage^^}_PROVENANCE" \
            "Refusing to register old outputs under a new configuration. Rerun ${stage^^} (and downstream stages) for the current case."
    fi

    status_ok "ADOPT" "${stage^^}_PROVENANCE" \
        "Matched compatible provenance snapshot $(basename "$matched"); configuration and output chronology are compatible"
}

adopt_existing_stage() {
    local stage="${1,,}" case_dir
    case_dir=$(stage_case_dir "$stage")
    mkdir -p "$case_dir/status"
    require_adoption_provenance "$stage"
    case "$stage" in
        geogrid) validate_geogrid_outputs ;;
        ungrib)  validate_ungrib_outputs ;;
        mod_levs) validate_mod_levs_outputs ;;
        metgrid) validate_metgrid_outputs ;;
        real)    validate_real_outputs ;;
        wrf)     validate_wrf_outputs ;;
        *) fail_stage "ADOPT" "STAGE" "Unknown stage: $stage" ;;
    esac
    rm -f "$case_dir/status/${stage}.RUNNING" "$case_dir/status/${stage}.FAILED" \
          "$case_dir/status/${stage}.CANCELLED"
    write_stage_marker "$stage" "SUCCESS" "adopted_existing_outputs=true"
    status_ok "ADOPT" "${stage^^}" "Existing outputs recorded as reusable for the current configuration"
}

# ============================================================
# SLURM: Run a job step without inherited memory conflicts
# ============================================================
slurm_srun() {
    env -u SLURM_MEM_PER_CPU \
        -u SLURM_MEM_PER_NODE \
        -u SLURM_MEM_PER_GPU \
        srun "$@"
}
