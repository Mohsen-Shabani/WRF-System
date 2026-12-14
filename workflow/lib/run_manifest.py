#!/usr/bin/env python3
# =============================================================================
# WRF-System Workflow
# Developed and maintained by Mohsen Shabani
# Contact: shabani.mohsen@outlook.com
# Designed for the CESGA FinisTerrae III (FT3) HPC system, Galicia, Spain.
#
# Copyright (c) 2026 Mohsen Shabani
# SPDX-License-Identifier: MIT
# =============================================================================

"""Atomic, launch-local provenance record. No scheduler or GRIB reads for reuse."""
from __future__ import annotations
import fcntl
import hashlib
import json
import os
import sys
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from config_tool import parse_config, scalar, logical, time_window, TIME_FORMAT, stage_fingerprint_payload, stage_fingerprint

STAGES = ('geogrid', 'ungrib', 'mod_levs', 'metgrid', 'real', 'wrf')
TERMINAL = {'SUCCESS', 'FAILED', 'CANCELLED', 'SUBMISSION_FAILED', 'BLOCKED'}


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    if not path or not Path(path).is_file():
        return None
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def git_commit(path):
    if not path:
        return None
    try:
        result = subprocess.run(['git', '-C', str(path), 'rev-parse', 'HEAD'], capture_output=True, text=True, timeout=5)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def atomic_write(path, data):
    fd, temp = tempfile.mkstemp(prefix='.manifest-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write('\n')
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def marker(path):
    if not path.is_file():
        return None
    return dict(line.split('=', 1) for line in path.read_text().splitlines() if '=' in line)


def initial(config):
    groups = parse_config(config)
    fmt = lambda seq: [x.strftime(TIME_FORMAT) for x in seq]
    windows = {k: dict(zip(('start_date', 'end_date'), map(fmt, time_window(groups, k)))) for k in ('wps', 'wrf')}
    paths = {k: os.environ.get(k) for k in ('WPS_CASE', 'WRF_CASE', 'WPS_EXEC_DIR', 'WRF_EXEC_DIR', 'WPS_ENV_FILE', 'WRF_ENV_FILE')}
    stages = {}
    for stage in STAGES:
        enabled = logical(groups, 'workflow', 'run_'+stage, stage != 'mod_levs')
        record = {'enabled': enabled, 'state': 'PLANNED' if enabled else 'SKIPPED'}
        if not enabled:
            base = paths['WPS_CASE'] if stage in STAGES[:4] else paths['WRF_CASE']
            if stage == 'geogrid' and base and not (Path(base)/'status/geogrid.SUCCESS').is_file():
                base = scalar(groups, 'workflow', 'geogrid_source_dir', base) or base
            if base:
                status = Path(base)/'status'/f'{stage}.SUCCESS'
                saved = marker(status)
                if saved:
                    record['existing_success_record'] = saved
                    record['existing_success_path'] = str(status)
                    cfg = status.with_suffix('.config')
                    if cfg.is_file():
                        try: record['existing_stage_configuration'] = json.loads(cfg.read_text())
                        except (ValueError, OSError): pass
                    if stage == 'ungrib':
                        inventory = Path(base)/'status/ungrib.forcing.json'
                        if inventory.is_file():
                            record['existing_forcing_inventory'] = json.loads(inventory.read_text())
        stages[stage] = record
    # Distinguish genuinely checked dependencies from other skipped stages.
    en = lambda s: stages[s]['enabled']
    deps = {'geogrid': en('metgrid'), 'ungrib': en('metgrid') or en('mod_levs'), 'metgrid': en('real'), 'real': en('wrf')}
    for stage, required in deps.items():
        if required and not en(stage):
            stages[stage]['state'] = 'REUSED' if logical(groups, 'workflow', 'validate_reuse', True) else 'UNVERIFIED_REUSE'
    data = {'schema_version': 1, 'workflow_version': '1.0.0', 'author': 'Mohsen Shabani',
            'created_utc': now(), 'status': 'PLANNED', 'configuration_sha256': sha(config),
            'configuration_text': Path(config).read_text(), 'case_config': str(config),
            'case_name': scalar(groups,'case','case_name'), 'run_name': scalar(groups,'case','run_name'),
            'wrf_version': scalar(groups,'case','wrf_version'), 'wps_version': scalar(groups,'case','wps_version'),
            'max_dom': int(scalar(groups,'shared','max_dom')), 'interval_seconds': int(scalar(groups,'wps_time','interval_seconds')),
            'wps_time': windows['wps'], 'wrf_time': windows['wrf'], 'forcing': groups.get('forcing',{}),
            'paths': paths, 'workflow_git_commit': git_commit(Path(__file__).resolve().parents[1]),
            'wps_git_commit': git_commit(paths['WPS_EXEC_DIR']), 'wrf_git_commit': git_commit(paths['WRF_EXEC_DIR']),
            'environment_sha256': {k:sha(paths[k]) for k in ('WPS_ENV_FILE','WRF_ENV_FILE')},
            'stages': stages}
    for stage in STAGES:
        data['stages'][stage]['requested_fingerprint_payload'] = stage_fingerprint_payload(groups, stage)
        data['stages'][stage]['requested_fingerprint'] = stage_fingerprint(groups, stage)
    return data


def update_status(data):
    enabled = [s['state'] for s in data['stages'].values() if s['enabled']]
    if not enabled: state = 'NO_STAGES_REQUESTED'
    elif any(x in {'FAILED','CANCELLED','SUBMISSION_FAILED','BLOCKED'} for x in enabled): state = 'FAILED'
    elif all(x == 'SUCCESS' for x in enabled): state = 'SUCCESS'
    elif any(x in {'RUNNING','SUCCESS'} for x in enabled): state = 'IN_PROGRESS'
    elif any(x == 'SUBMITTED' for x in enabled): state = 'SUBMITTED'
    else: state = 'PLANNED'
    data['status'] = state
    data['updated_utc'] = now()


def operate(path, action, args):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path)+'.lock','a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action == 'init':
            if path.exists():
                archive = path.parent/'logs'/'manifests'; archive.mkdir(parents=True, exist_ok=True)
                os.replace(path, archive/('run_manifest_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json'))
            data = initial(args[0])
        else:
            if not path.is_file():
                raise ValueError(f'Missing manifest: {path}')
            data = json.loads(path.read_text())
            stage = args[0]; record = data['stages'][stage]
            if action == 'submitted':
                record['job_id'] = args[1]; record['submitted_utc'] = now()
                if record['state'] == 'PLANNED': record['state'] = 'SUBMITTED'
            elif action == 'state':
                state = args[1]; saved = marker(Path(args[2])) if len(args)>2 and args[2] else None
                record['state'] = state
                if saved: record['stage_record'] = saved
                if state == 'RUNNING':
                    record['started_utc'] = now(); record['loaded_modules'] = os.environ.get('LOADEDMODULES','').split(':') if os.environ.get('LOADEDMODULES') else []
                    record['job_id'] = os.environ.get('SLURM_JOB_ID', record.get('job_id','manual'))
                if state in TERMINAL:
                    record['finished_utc'] = now()
                    if 'started_utc' in record:
                        record['elapsed_seconds'] = (datetime.fromisoformat(record['finished_utc'])-datetime.fromisoformat(record['started_utc'])).total_seconds()
                    if state != 'SUCCESS':
                        # Dependency-chain jobs may remain queued until cancelled by Slurm/user.
                        idx = STAGES.index(stage)
                        for later in STAGES[idx+1:]:
                            if data['stages'][later]['state'] in {'PLANNED','SUBMITTED'}:
                                data['stages'][later]['state'] = 'BLOCKED'
            elif action == 'forcing':
                source, vtable, *files = args[1:]
                record.setdefault('forcing_files',{})[source] = {
                    'vtable': vtable, 'vtable_sha256': sha(vtable),
                    'files': [{'path':p, 'size_bytes':Path(p).stat().st_size, 'mtime_ns':Path(p).stat().st_mtime_ns} for p in files]}
            else: raise ValueError(f'Unknown manifest action: {action}')
        update_status(data)
        atomic_write(path,data)
        if action == 'forcing':
            # Keep provenance next to shared WPS output for future independent runs.
            shared = Path(data['paths']['WPS_CASE'])/'status'/'ungrib.forcing.json'
            shared.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(shared, data['stages']['ungrib']['forcing_files'])


if __name__ == '__main__':
    try:
        operate(Path(sys.argv[1]), sys.argv[2], sys.argv[3:])
    except Exception as exc:
        print(f'MANIFEST ERROR: {exc}', file=sys.stderr)
        sys.exit(1)
