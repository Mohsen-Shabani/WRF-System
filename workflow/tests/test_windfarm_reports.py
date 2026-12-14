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

"""Regression checks for V1.0 wind input reporting and WRF log evidence."""
from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
PREP = ROOT / 'lib/turbine_inputs.py'
REPORT = ROOT / 'lib/windfarm_reports.py'


def call(script: Path, *args: str, success=True):
    proc = subprocess.run([PYTHON, str(script), *map(str, args)], text=True, capture_output=True)
    if (proc.returncode == 0) != success:
        raise AssertionError(f'Unexpected return {proc.returncode}\n{proc.stdout}\n{proc.stderr}')
    return proc


with tempfile.TemporaryDirectory() as t:
    base = Path(t)
    src = base / 'cases'; src.mkdir()
    run = base / 'run'
    wrf = base / 'WRF'
    (wrf / 'run').mkdir(parents=True)
    original = wrf / 'run' / 'wind-turbine-3.tbl'
    original.write_text('DEFAULT')
    custom = src / 'wind-turbine-1.tbl'
    custom.write_text('CUSTOM')
    nml = src / 'case.nml'
    nml.write_text('&case\n case_name="Test",\n run_name="A",\n/\n'
                   '&wrf_physics\n windfarm_opt=2, 0, 0,\n/\n'
                   '&workflow\n archive_previous_outputs=.true.,\n/\n')
    call(PREP, '--config', nml, '--run-dir', run)
    report = run / 'slurm/turbine_inputs_report.txt'
    proc = call(REPORT, 'inputs', '--config', nml, '--source-dir', src,
                '--run-dir', run, '--wrf-dir', wrf, '--phase', 'PRE_SUBMISSION')
    assert report.is_file()
    assert 'FILE: wind-turbine-1.tbl' in proc.stdout
    assert f'source: {custom}' in proc.stdout
    assert 'status: RUN_SPECIFIC_COPY' in proc.stdout
    assert hashlib.sha256(b'CUSTOM').hexdigest() in proc.stdout
    assert 'status: SYMLINK_PENDING' in proc.stdout
    assert 'WRF open/read verification: NOT CHECKED BY THIS REPORT' in proc.stdout
    print('PASS: initial copy, default pending link, sources and SHA256 are reported')

    script = (f'WRF_DIR={str(wrf)!r}; WRF_CASE={str(run)!r}; '
              f'source {str(ROOT / "lib/common.sh")!r}; link_wrf_runtime')
    proc = subprocess.run(['bash', '-c', script], text=True, capture_output=True)
    assert proc.returncode == 0, proc.stderr
    proc = call(REPORT, 'inputs', '--config', nml, '--source-dir', src,
                '--run-dir', run, '--wrf-dir', wrf, '--phase', 'WRF_RUNTIME')
    assert 'status: SYMLINK\n' in proc.stdout
    assert 'status: RUN_SPECIFIC_COPY' in proc.stdout
    assert 'symlink_target:' in proc.stdout
    assert 'phase: WRF_RUNTIME' in report.read_text()
    print('PASS: rank-independent runtime inventory resolves copied files and actual links')

    # Source change triggers the existing archiver and preserves the earlier report.
    custom.write_text('CUSTOM-NEW')
    call(PREP, '--config', nml, '--run-dir', run)
    archive = list((run / 'archive/wind_inputs').iterdir())
    assert len(archive) == 1
    assert (archive[0] / 'turbine_inputs_report.previous.txt').is_file()
    assert 'phase: WRF_RUNTIME' in (archive[0] / 'turbine_inputs_report.previous.txt').read_text()
    print('PASS: earlier inventory report archived alongside older wind input')

    # The inventory must fail safely if a run-local input changes after submission.
    staged = run / custom.name
    staged.chmod(0o644)
    staged.write_text('MUTATED_AFTER_SUBMISSION')
    call(REPORT, 'inputs', '--config', nml, '--source-dir', src,
         '--run-dir', run, '--wrf-dir', wrf, success=False)
    print('PASS: staged input SHA256 mismatch blocks execution')

    # The WRF log checker only reflects actual WRF messages, never creates them.
    (run / 'rsl.error.0000').write_text('wrf: SUCCESS COMPLETE WRF\n')
    proc = call(REPORT, 'wrf-logs', '--run-dir', run)
    assert 'NOT OBSERVED' in proc.stdout and 'Loaded' not in proc.stdout
    (run / 'rsl.error.0000').write_text(
        '[WINDFARM] Loaded windturbines-ll.txt\n'
        '[WINDFARM] Number of turbines = 85\n'
        '[WINDFARM] Initialization completed\n')
    proc = call(REPORT, 'wrf-logs', '--run-dir', run,
                '--output', run / 'logs/wrf/123_windfarm_read_report.txt')
    assert 'Loaded windturbines-ll.txt' in proc.stdout
    assert 'WRF initialization message: PRESENT' in proc.stdout
    assert (run / 'logs/wrf/123_windfarm_read_report.txt').is_file()
    print('PASS: WRF log check distinguishes missing messages from actual WRF-emitted evidence')

    # windfarm_opt zero means no active-input reporting even if files are present.
    nml.write_text('&wrf_physics\n windfarm_opt=0,0,0,\n/\n')
    proc = call(REPORT, 'inputs', '--config', nml, '--source-dir', src,
                '--run-dir', run, '--wrf-dir', wrf, '--check')
    assert 'No windfarm inputs required' in proc.stdout
    print('PASS: disabled windfarm generates explicit inactive report')
