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

"""Interpreter regressions for the initial V1.0 workflow."""
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='wrf_noexec_') as td:
    copied = Path(td) / 'workflow'
    shutil.copytree(ROOT, copied, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for item in copied.rglob('*'):
        if item.is_file() and item.suffix in {'.sh', '.py', '.sbatch'}:
            item.chmod(0o644)
    def check(command):
        proc = subprocess.run(command, cwd=copied, capture_output=True, text=True)
        assert proc.returncode == 0, f'{command}: {proc.stdout}\n{proc.stderr}'
        return proc.stdout
    check(['bash', '-n', 'run_case.sh', 'dry_run.sh', 'adopt_existing_outputs.sh',
           'validate_case_config.sh', 'lib/common.sh', 'lib/environment.sh'])
    output=check(['bash', 'validate_case_config.sh', 'cases/WTFarmsGal_3D.nml'])
    assert 'CONFIGURATION VALID' in output
    output=check(['bash', 'select_env.sh', '--path', 'baseline'])
    assert 'cesga_wrf_4.7.1.sh' in output
    check(['python3', 'lib/turbine_inputs.py', '--help'])
    check(['python3', 'lib/windfarm_reports.py', '--help'])
    controller = (copied / 'run_case.sh').read_text()
    for fragment in (
        'bash "$WORKFLOW_ROOT/validate_case_config.sh" "$CASE_CONFIG"',
        'bash "$WORKFLOW_ROOT/dry_run.sh" "$CASE_CONFIG"',
        'bash "$WORKFLOW_ROOT/validate_case_config.sh" "$tmp_snapshot"',
        'python3 "$WORKFLOW_ROOT/lib/turbine_inputs.py"',
        'python3 "$WORKFLOW_ROOT/lib/windfarm_reports.py"',
    ):
        assert fragment in controller, fragment
    for name in ('dry_run.sh', 'adopt_existing_outputs.sh'):
        assert 'bash "$WORKFLOW_ROOT/validate_case_config.sh" "$CASE_CONFIG"' in (copied / name).read_text()
print('PASS: workflow internal entrypoints work without executable permissions')
