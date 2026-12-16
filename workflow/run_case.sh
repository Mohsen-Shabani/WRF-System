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

# Master WRF/WPS workflow controller.
# Usage: ./run_case.sh [case_config.nml]  (executable bit supplied by the release ZIP)

set -Eeuo pipefail

WORKFLOW_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
CASE_CONFIG=$(readlink -f "${1:-$WORKFLOW_ROOT/case_config.nml}")

# Per-run environment selection is resolved from &case (or legacy ENV_FILE).

[[ -f "$CASE_CONFIG" ]] || { echo "Missing config: $CASE_CONFIG" >&2; exit 2; }

bash "$WORKFLOW_ROOT/validate_case_config.sh" "$CASE_CONFIG"

# shellcheck disable=SC1091
source "$WORKFLOW_ROOT/lib/environment.sh"
load_case_environments

wrf_cfg() { python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$CASE_CONFIG" "$1" "$2" "${3:-}"; }
is_true() { case "${1,,}" in .true.|true|t|yes|1) return 0 ;; *) return 1 ;; esac; }

case_name=$(wrf_cfg case case_name)
run_name=$(wrf_cfg case run_name)
export CASE_ROOT="$WRF_RUN_ROOT/$case_name"
export WPS_CASE="$CASE_ROOT/${case_name}_WPS"
export WRF_CASE="$CASE_ROOT/${case_name}_WRF_${run_name}"
export CASE_CONFIG WORKFLOW_ROOT ENV_FILE WPS_ENV_FILE WRF_ENV_FILE CASE_ROOT
mkdir -p "$CASE_ROOT" "$WPS_CASE/slurm" "$WRF_CASE/slurm" "$WPS_CASE/status" "$WRF_CASE/status"

# shellcheck disable=SC1090
source "$WORKFLOW_ROOT/lib/common.sh"

# A dry run never submits work and does not replace the stored configuration.
if is_true "$(wrf_cfg workflow dry_run .false.)"; then
    VALIDATED_BY_CONTROLLER=1 ENV_LOADED_BY_CONTROLLER=1 ENV_FILE="$ENV_FILE" \
        bash "$WORKFLOW_ROOT/dry_run.sh" "$CASE_CONFIG"
    exit $?
fi

# The case-local lock serializes *submissions*, not whole simulations.  Multiple
# WRF runs of one case may run together after WPS has finished; WPS itself is a
# shared writable workspace.  Keep the lock through all sbatch submissions so
# the active Slurm list cannot change via another instance of this controller.
command -v flock >/dev/null 2>&1 || {
    echo '[FAILED] LAUNCH_LOCK: flock command is required' >&2
    exit 1
}
exec {launch_fd}>"$CASE_ROOT/.case_launch.lock"
flock -x "$launch_fd" || {
    echo '[FAILED] LAUNCH_LOCK: could not lock case' >&2
    exit 1
}

# Collision policy (all queued Slurm states, including PENDING and RUNNING):
# 1. The same (case_name, run_name) cannot be submitted twice simultaneously.
# 2. A new WPS writer cannot overlap ANY other stage of its WPS case.
# 3. A new REAL/WRF-only reader cannot overlap an active WPS writer, but it MAY
#    overlap REAL/WRF jobs of other run names of the same case.
# Legacy jobs have WRFCASE:<case> comments or only stage-specific job names.
# Infer their stage/run from names; reject ambiguous jobs rather than risking
# shared-file corruption.  Fail closed when Slurm cannot be queried.
new_wps_writes=false
for flag in run_geogrid run_ungrib run_mod_levs run_metgrid; do
    if is_true "$(wrf_cfg workflow "$flag" .true.)"; then
        new_wps_writes=true
        break
    fi
done

check_active_case_jobs() {
    local active_jobs jobname jid state comment suffix existing_run existing_stage
    local reason blocked="" wps_stages='|geogrid|ungrib|mod_levs|metgrid|'
    if ! active_jobs=$(squeue -h -u "$USER" -o '%j|%i|%T|%k'); then
        echo '[FAILED] SLURM / CHECK: cannot query active jobs; refusing to replace case configuration.' >&2
        return 1
    fi
    while IFS='|' read -r jobname jid state comment; do
        [[ -n "$jobname" ]] || continue
        existing_run="" existing_stage=""
        case "$comment" in
            "WRFCASE:${case_name};WRFRUN:"*';WRFSTAGE:'*)
                existing_run=${comment#*';WRFRUN:'}
                existing_run=${existing_run%%';WRFSTAGE:'*}
                existing_stage=${comment##*';WRFSTAGE:'}
                ;;
            "WRFCASE:${case_name}")
                # Stage/run must be inferred for older V1.0 submissions.
                ;;
            WRFCASE:*)
                # Different exact case identity; even a similarly named case
                # cannot interfere with this one.
                continue
                ;;
            *)
                # A job with no workflow comment could be an older submission.
                case "$jobname" in
                    "${case_name}_geogrid"|"${case_name}_ungrib"|"${case_name}_mod_levs"|"${case_name}_metgrid"|"${case_name}_"*'_real'|"${case_name}_"*'_wrf') ;;
                    *) continue ;;
                esac
                ;;
        esac

        if [[ -z "$existing_stage" ]]; then
            suffix=${jobname#"${case_name}_"}
            case "$suffix" in
                geogrid|ungrib|mod_levs|metgrid) existing_stage=$suffix ;;
                *_real) existing_stage=real; existing_run=${suffix%_real} ;;
                *_wrf)  existing_stage=wrf;  existing_run=${suffix%_wrf} ;;
            esac
        fi
        # Invalid metadata must not make a potentially colliding job invisible.
        case "$existing_stage" in
            geogrid|ungrib|mod_levs|metgrid|real|wrf) ;;
            *) existing_stage=unknown ;;
        esac

        reason=""
        if [[ "$new_wps_writes" == true ]]; then
            reason='new WPS stages would change the shared case workspace'
        elif [[ "$existing_stage" == unknown ]]; then
            reason='cannot determine the stage of an active case job'
        elif [[ "$wps_stages" == *"|${existing_stage}|"* ]]; then
            reason='shared WPS stages are still queued or running'
        elif [[ -z "$existing_run" ]]; then
            reason='cannot determine the run of an active case job'
        elif [[ "$existing_run" == "$run_name" ]]; then
            reason='this case/run already has active jobs'
        fi
        if [[ -n "$reason" ]]; then
            blocked+="  job=$jid name=$jobname state=$state reason=$reason"$'\n'
        fi
    done <<< "$active_jobs"
    if [[ -n "$blocked" ]]; then
        printf '[FAILED] ACTIVE_CASE / %s (run=%s)\n' "$case_name" "$run_name" >&2
        printf '%s' "$blocked" >&2
        echo 'Existing conflicting stages must finish or be cancelled before this launch.' >&2
        echo 'Other run names may execute concurrently when all shared WPS stages are inactive.' >&2
        echo 'No configuration files were replaced and no jobs were submitted.' >&2
        return 1
    fi
}
check_active_case_jobs

# Use the names chosen in &case as the stable filename, with no timestamp and
# no automatically appended WRF version. CTRL_4_7_1 is already a valid run_name.
SOURCE_CASE_CONFIG="$CASE_CONFIG"
SNAPSHOT_CONFIG="$CASE_ROOT/${case_name}_${run_name}.nml"

# Validate the actual bytes that will be run (not just the editable input).
# Copy to a private temp file and publish atomically only after validation.
tmp_snapshot=$(mktemp "$CASE_ROOT/.snapshot.XXXXXXXXXX")
cleanup_snapshot() { rm -f -- "${tmp_snapshot:-}"; }
trap cleanup_snapshot EXIT
cp -- "$SOURCE_CASE_CONFIG" "$tmp_snapshot"
chmod a-w "$tmp_snapshot"
bash "$WORKFLOW_ROOT/validate_case_config.sh" "$tmp_snapshot" >/dev/null || {
    echo '[FAILED] SNAPSHOT / VALIDATE: source changed or became invalid while copying' >&2
    exit 1
}
if [[ "$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$tmp_snapshot" case case_name)" != "$case_name" || \
      "$(python3 "$WORKFLOW_ROOT/lib/config_tool.py" get "$tmp_snapshot" case run_name)" != "$run_name" ]]; then
    echo '[FAILED] SNAPSHOT / IDENTITY: case_name or run_name changed during launch.' >&2
    exit 1
fi

# Resolve runtime I/O files next to the editable case config, not next to
# the immutable snapshot stored in CASE_ROOT. Hash their contents in REAL/WRF
# provenance, including reuse checks, before any run-local inputs are changed.
IOFIELDS_SOURCE_DIR=$(dirname "$SOURCE_CASE_CONFIG")
IOFIELDS_INPUT_DIR="$IOFIELDS_SOURCE_DIR"
export IOFIELDS_SOURCE_DIR IOFIELDS_INPUT_DIR
if is_true "$(wrf_cfg workflow run_real .true.)" || \
   is_true "$(wrf_cfg workflow run_wrf .true.)"; then
    python3 "$WORKFLOW_ROOT/lib/iofields_inputs.py" --config "$tmp_snapshot" \
        --source-dir "$IOFIELDS_SOURCE_DIR" --check
fi

# Check reuse against the validated pending config BEFORE replacing the stored
# file, so a rejected run does not alter the previous saved configuration.
CASE_CONFIG="$tmp_snapshot"
export CASE_CONFIG
preflight_reuse_dependencies
preflight_forcing_files

# Stage run-specific turbine inputs from next to the ORIGINAL editable .nml
# (not from the fixed-name snapshot).  Do this before any Slurm submission.
# If windfarm_opt is absent/zero, no custom turbine inputs are staged.
if is_true "$(wrf_cfg workflow run_real .true.)" || \
   is_true "$(wrf_cfg workflow run_wrf .true.)"; then
    TURBINE_SOURCE_DIR=$(dirname "$SOURCE_CASE_CONFIG")
    export TURBINE_SOURCE_DIR
    python3 "$WORKFLOW_ROOT/lib/turbine_inputs.py" \
        --config "$tmp_snapshot" --source-dir "$TURBINE_SOURCE_DIR" --run-dir "$WRF_CASE"
    # All WRF I/O field specification files are staged as regular run-local
    # copies. Two domains may refer to the same file; it is only copied once.
    python3 "$WORKFLOW_ROOT/lib/iofields_inputs.py" \
        --config "$tmp_snapshot" --source-dir "$IOFIELDS_SOURCE_DIR" \
        --run-dir "$WRF_CASE" --prepare
    # After staging, fingerprint exactly the frozen copies, not editable files.
    IOFIELDS_INPUT_DIR="$WRF_CASE"
    export IOFIELDS_INPUT_DIR
    # Inventory of files made available, not proof that wrf.exe opened them.
    python3 "$WORKFLOW_ROOT/lib/windfarm_reports.py" inputs \
        --config "$tmp_snapshot" --run-dir "$WRF_CASE" --wrf-dir "$WRF_DIR" \
        --source-dir "$TURBINE_SOURCE_DIR" --phase PRE_SUBMISSION
fi

# On reruns, preserve the old fixed-name file if archiving is enabled.
# Each archive directory is unique even for two submissions in one second.
if [[ -e "$SNAPSHOT_CONFIG" || -L "$SNAPSHOT_CONFIG" ]]; then
    [[ -f "$SNAPSHOT_CONFIG" && ! -L "$SNAPSHOT_CONFIG" ]] || {
        echo '[FAILED] SNAPSHOT / PATH: expected a regular existing configuration file' >&2
        exit 1
    }
    if workflow_bool archive_previous_outputs .true.; then
        archive_base="$CASE_ROOT/archive/config"
        mkdir -p "$archive_base"
        archive_dir=$(mktemp -d "$archive_base/${run_name}_$(date -u +%Y%m%dT%H%M%SZ)_XXXXXX")
        cp -p -- "$SNAPSHOT_CONFIG" "$archive_dir/$(basename "$SNAPSHOT_CONFIG")"
        printf '[CONFIG ARCHIVED] %s\n' "$archive_dir"
    fi
fi

# Atomic rename ensures that a reader sees a complete valid configuration.
# Stage-aware active-job checks + launch lock protect shared WPS and live runs.
mv -fT -- "$tmp_snapshot" "$SNAPSHOT_CONFIG"
tmp_snapshot=""
trap - EXIT
CASE_CONFIG="$SNAPSHOT_CONFIG"
export CASE_CONFIG
printf '[SNAPSHOT] %s\n' "$CASE_CONFIG"
# Per-launch manifest path prevents a late monitor from editing a newer launch.
export RUN_MANIFEST="$WRF_CASE/logs/manifests/run_manifest_$(date -u +%Y%m%dT%H%M%S%N)_$$.json"
python3 "$WORKFLOW_ROOT/lib/run_manifest.py" "$RUN_MANIFEST" init "$CASE_CONFIG"
if [[ -f "$WRF_CASE/run_manifest.json" && ! -L "$WRF_CASE/run_manifest.json" ]]; then
    mv "$WRF_CASE/run_manifest.json" "$WRF_CASE/logs/manifests/previous_$(date -u +%Y%m%dT%H%M%S%N).json"
fi
ln -sfn "logs/manifests/$(basename "$RUN_MANIFEST")" "$WRF_CASE/run_manifest.json"

printf '\n========================================================================\n'
printf 'CASE: %s\n' "$case_name"
printf 'RUN: %s\n' "$run_name"
printf 'CASE_ROOT: %s\n' "$CASE_ROOT"
printf 'WPS_CASE: %s\n' "$WPS_CASE"
printf 'WRF_CASE: %s\n' "$WRF_CASE"
printf 'WPS_ENV_FILE: %s\n' "$WPS_ENV_FILE"
printf 'WRF_ENV_FILE: %s\n' "$WRF_ENV_FILE"
printf '========================================================================\n'

# Existing per-stage protection is retained in addition to case-wide safety.
check_duplicate_stage() {
    local stage="$1" jobname active
    case "$stage" in
        real|wrf) jobname="${case_name}_${run_name}_${stage}" ;;
        *)        jobname="${case_name}_${stage}" ;;
    esac
    is_true "$(wrf_cfg workflow prevent_duplicate_jobs .true.)" || return 0
    active=$(squeue -h -u "$USER" -n "$jobname" -o '%i|%T|%R') || {
        echo '[FAILED] SLURM / DUPLICATE_CHECK: squeue failed' >&2
        exit 1
    }
    if [[ -n "$active" ]]; then
        echo "[FAILED] SLURM / DUPLICATE_JOB / $stage" >&2
        printf '%s\n' "$active" >&2
        echo 'No new jobs were submitted.' >&2
        exit 1
    fi
}

for spec in \
    'run_geogrid geogrid' \
    'run_ungrib ungrib' \
    'run_mod_levs mod_levs' \
    'run_metgrid metgrid' \
    'run_real real' \
    'run_wrf wrf'; do
    read -r flag stage <<< "$spec"
    if is_true "$(wrf_cfg workflow "$flag" .true.)"; then
        check_duplicate_stage "$stage"
    fi
done

account=$(wrf_cfg slurm account "")
qos=$(wrf_cfg slurm qos "")
partition=$(wrf_cfg slurm partition "")

stage_job_name() {
    local stage="$1"
    case "$stage" in
        real|wrf) printf '%s\n' "${case_name}_${run_name}_${stage}" ;;
        *)        printf '%s\n' "${case_name}_${stage}" ;;
    esac
}

sbatch_args_for_stage() {
    local stage="$1" outdir="$2"
    local ntasks cpus mem time nodes ntpn array jobname
    jobname=$(stage_job_name "$stage")

    ntasks=$(wrf_cfg slurm "${stage}_ntasks" 1)
    cpus=$(wrf_cfg slurm "${stage}_cpus_per_task" 1)
    mem=$(wrf_cfg slurm "${stage}_mem_per_cpu" "")
    time=$(wrf_cfg slurm "${stage}_time" "01:00:00")
    nodes=$(wrf_cfg slurm "${stage}_nodes" "")
    ntpn=$(wrf_cfg slurm "${stage}_ntasks_per_node" "")
    array=$(wrf_cfg slurm "${stage}_array" "")

    SBATCH_STAGE_ARGS=(
        --parsable
        --kill-on-invalid-dep=yes
        --job-name="$jobname"
        --comment="WRFCASE:$case_name;WRFRUN:$run_name;WRFSTAGE:$stage"
        --output="${outdir}/slurm/${stage}_%j.out"
        --error="${outdir}/slurm/${stage}_%j.err"
        --ntasks="$ntasks"
        --cpus-per-task="$cpus"
        --time="$time"
    )
    [[ -n "$mem" ]] && SBATCH_STAGE_ARGS+=(--mem-per-cpu="$mem")
    [[ -n "$nodes" ]] && SBATCH_STAGE_ARGS+=(--nodes="$nodes")
    [[ -n "$ntpn" ]] && SBATCH_STAGE_ARGS+=(--ntasks-per-node="$ntpn")
    [[ -n "$array" ]] && SBATCH_STAGE_ARGS+=(--array="$array")
    [[ -n "$account" ]] && SBATCH_STAGE_ARGS+=(--account="$account")
    [[ -n "$qos" ]] && SBATCH_STAGE_ARGS+=(--qos="$qos")
    [[ -n "$partition" ]] && SBATCH_STAGE_ARGS+=(--partition="$partition")
}

submit_stage() {
    local stage="$1" script="$2" outdir="$3" dependency="${4:-}"
    sbatch_args_for_stage "$stage" "$outdir"
    if [[ -n "$dependency" ]]; then
        SBATCH_STAGE_ARGS+=(--dependency="afterok:${dependency}")
    fi
    SBATCH_STAGE_ARGS+=(--export="ALL,ENV_FILE=$ENV_FILE,WPS_ENV_FILE=$WPS_ENV_FILE,WRF_ENV_FILE=$WRF_ENV_FILE,WPS_EXEC_DIR=$WPS_EXEC_DIR,WRF_EXEC_DIR=$WRF_EXEC_DIR,CASE_CONFIG=$CASE_CONFIG,WORKFLOW_ROOT=$WORKFLOW_ROOT,CASE_ROOT=$CASE_ROOT,WPS_CASE=$WPS_CASE,WRF_CASE=$WRF_CASE,RUN_NAME=$run_name,TURBINE_SOURCE_DIR=${TURBINE_SOURCE_DIR:-},IOFIELDS_INPUT_DIR=${IOFIELDS_INPUT_DIR:-},IOFIELDS_SOURCE_DIR=${IOFIELDS_SOURCE_DIR:-},RUN_MANIFEST=$RUN_MANIFEST")

    local sbatch_output jid
    if ! sbatch_output=$(sbatch "${SBATCH_STAGE_ARGS[@]}" "$script" 2>&1); then
        printf '[FAILED] SLURM / SUBMIT / %s\n' "$stage" >&2
        printf '%s\n' "$sbatch_output" >&2
        return 1
    fi
    # CESGA may print informational text before the parsable job id. Select the
    # final line that begins with digits and discard a possible cluster suffix.
    jid=$(printf '%s\n' "$sbatch_output" | awk '/^[0-9]+(;|$)/ {last=$0} END {print last}')
    jid=${jid%%;*}
    if [[ -z "$jid" ]]; then
        printf '[FAILED] SLURM / SUBMIT / %s\n' "$stage" >&2
        printf 'sbatch returned no parsable job ID. Raw output:\n%s\n' "$sbatch_output" >&2
        return 1
    fi
    # Preserve scheduler informational messages without contaminating the job id.
    printf '%s\n' "$sbatch_output" | grep -v -E '^[0-9]+(;|$)' >&2 || true
    printf '%s\n' "$jid"
}

stage_names=()
job_ids=()
previous_job=""

queue_stage() {
    local flag_key="$1" stage="$2" script="$3" outdir="$4"
    if is_true "$(wrf_cfg workflow "$flag_key" .true.)"; then
        local jid
        if ! jid=$(submit_stage "$stage" "$script" "$outdir" "$previous_job"); then
            echo >&2
            manifest_event state "$stage" SUBMISSION_FAILED
            echo "Workflow stopped. No following stages were submitted." >&2
            exit 1
        fi
        manifest_event submitted "$stage" "$jid"
        stage_names+=("$stage")
        job_ids+=("$jid")
        previous_job="$jid"
        printf '[SUBMITTED] %-8s job=%s' "$stage" "$jid"
        [[ ${#job_ids[@]} -gt 1 ]] && printf ' afterok:%s' "${job_ids[-2]}"
        printf '\n'
    else
        printf '[SKIPPED]   %-8s by &workflow\n' "$stage"
    fi
}

queue_stage run_geogrid geogrid "$WORKFLOW_ROOT/steps/01_geogrid.sbatch" "$WPS_CASE"
queue_stage run_ungrib  ungrib  "$WORKFLOW_ROOT/steps/02_ungrib.sbatch"  "$WPS_CASE"
queue_stage run_mod_levs mod_levs "$WORKFLOW_ROOT/steps/02b_mod_levs.sbatch" "$WPS_CASE"
queue_stage run_metgrid metgrid "$WORKFLOW_ROOT/steps/03_metgrid.sbatch" "$WPS_CASE"
queue_stage run_real    real    "$WORKFLOW_ROOT/steps/04_real.sbatch"    "$WRF_CASE"
queue_stage run_wrf     wrf     "$WORKFLOW_ROOT/steps/05_wrf.sbatch"     "$WRF_CASE"

# The controller may continue monitoring for days. Release the launch lock now;
# Slurm active-job checks still protect the fixed config until jobs finish.
flock -u "$launch_fd"
exec {launch_fd}>&-

if [[ ${#job_ids[@]} -eq 0 ]]; then
    echo "No stages were enabled."
    exit 0
fi

printf '\nAll enabled stages were submitted as an afterok dependency chain.\n'
printf 'If one stage exits non-zero, later stages will not execute.\n\n'

controller_interrupt() {
    echo >&2
    echo "Controller monitoring stopped. Submitted Slurm jobs continue running." >&2
    echo "Job IDs: ${job_ids[*]}" >&2
    echo "To cancel them explicitly: scancel ${job_ids[*]}" >&2
    exit 130
}
trap controller_interrupt INT TERM

follow=$(wrf_cfg workflow follow_stages .true.)
monitor=$(wrf_cfg workflow monitor_wrf .false.)
monitor_level=$(wrf_cfg workflow monitor_level timing)

if ! is_true "$follow" && ! is_true "$monitor"; then
    echo "Jobs are running independently of this shell."
    echo "Check with: squeue -u \$USER"
    exit 0
fi

job_state_reason() {
    local jid="$1" row state reason
    row=$(squeue -h -j "$jid" -o '%T|%R' 2>/dev/null | head -n 1 || true)
    if [[ -n "$row" ]]; then
        printf '%s\n' "$row"
        return
    fi
    state=$(sacct -n -X -j "$jid" --format=State -P 2>/dev/null | head -n 1 | cut -d'|' -f1 || true)
    state=${state%%+*}
    state=${state%% *}
    reason="completed-accounting"
    printf '%s|%s\n' "${state:-UNKNOWN}" "$reason"
}

print_new_wrf_lines() {
    local file="$WRF_CASE/rsl.error.0000"
    [[ -f "$file" ]] || return 0
    local total
    total=$(wc -l < "$file")
    if (( total < WRFLAST )); then WRFLAST=0; fi
    if (( total > WRFLAST )); then
        if [[ "$monitor_level" == "full" ]]; then
            sed -n "$((WRFLAST+1)),${total}p" "$file"
        else
            sed -n "$((WRFLAST+1)),${total}p" "$file" | \
                grep -E 'Timing for main:|SUCCESS COMPLETE WRF|FATAL|ERROR|CFL' || true
        fi
        WRFLAST=$total
    fi
}

WRFLAST=0
for i in "${!job_ids[@]}"; do
    stage=${stage_names[$i]}
    jid=${job_ids[$i]}
    last_report=""
    while :; do
        row=$(job_state_reason "$jid")
        state=${row%%|*}
        reason=${row#*|}
        report="$state|$reason"

        case "$state" in
            PENDING|CONFIGURING|COMPLETING|RUNNING|SUSPENDED|REQUEUED|RESIZING|UNKNOWN|'')
                if [[ "$report" != "$last_report" ]]; then
                    case "$state" in
                        PENDING) echo "[PENDING]   $stage job=$jid reason=$reason" ;;
                        RUNNING) echo "[RUNNING]   $stage job=$jid node/reason=$reason" ;;
                        *)       echo "[STATE]     $stage job=$jid state=${state:-UNKNOWN} reason=$reason" ;;
                    esac
                    last_report="$report"
                fi
                if [[ "$stage" == "wrf" && "$state" == "RUNNING" ]] && is_true "$monitor"; then
                    print_new_wrf_lines
                fi
                sleep 5
                ;;
            COMPLETED)
                if [[ "$stage" == "wrf" ]] && is_true "$monitor"; then print_new_wrf_lines; fi
                echo "[OK]        $stage job=$jid COMPLETED"
                break
                ;;
            *)
                echo "[FAILED]    $stage job=$jid state=$state reason=$reason"
                outdir="$WPS_CASE"
                [[ "$stage" == "real" || "$stage" == "wrf" ]] && outdir="$WRF_CASE"
                echo "Slurm logs: $outdir/slurm/${stage}_${jid}.out / .err"
                [[ -f "$outdir/slurm/${stage}_${jid}.err" ]] && tail -n 30 "$outdir/slurm/${stage}_${jid}.err" || true
                recover_stage_after_scheduler_failure "$stage" "$state" "$jid" || true
                manifest_event state "$stage" FAILED
                exit 1
                ;;
        esac
    done
done

trap - INT TERM
printf '\n========================================================================\n'
printf 'CASE COMPLETED SUCCESSFULLY: %s\n' "$case_name"
printf 'WRF outputs: %s/wrfout_d0*\n' "$WRF_CASE"
printf '========================================================================\n'
