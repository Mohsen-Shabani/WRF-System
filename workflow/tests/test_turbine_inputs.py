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

"""Portable regression checks for V1.0 case-adjacent wind* file staging."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'lib/turbine_inputs.py'


def call(config, run_dir, *, check=False, good=True, source_dir=None):
    cmd = [sys.executable, str(SCRIPT), '--config', str(config), '--run-dir', str(run_dir)]
    if source_dir is not None:
        cmd += ['--source-dir', str(source_dir)]
    if check:
        cmd.append('--check')
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if good != (proc.returncode == 0):
        raise AssertionError(f'Unexpected return {proc.returncode}: {proc.stdout}\n{proc.stderr}')
    return proc


def config(path, val=None):
    field = '' if val is None else f'&wrf_physics\n windfarm_opt = {val},\n/\n'
    path.write_text("&case\n case_name='Demo',\n run_name='CTRL',\n/\n" + field)


with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    c = root / 'configs'; c.mkdir()
    nml = c / 'case.nml'
    run = root / 'run'
    table = c / 'wind-turbine-1.tbl'
    table.write_text('CUSTOM TABLE')
    coords = c / 'windturbines-ll.txt'; coords.write_text('43.1 -7.5 1 1\n')
    note = c / 'windAdditionalData.dat'; note.write_text('EXTRA DATA')

    config(nml, None)
    call(nml, run)
    assert not run.exists(), 'Absent windfarm_opt should not copy'
    config(nml, '0,0,0')
    call(nml, run)
    assert not run.exists(), 'Zero windfarm_opt should not copy'
    print('PASS: absent / zero windfarm_opt means no staging')

    config(nml, '0,0,1')
    call(nml, run, check=True)
    assert not run.exists(), 'Dry-run must not create WRF folder'
    print('PASS: dry-run is read-only')

    # A legacy default link is replaced with a private copy.
    original = root / 'official.tbl'; original.write_text('OFFICIAL TABLE')
    run.mkdir()
    (run / table.name).symlink_to(original)
    call(nml, run)
    assert (run / table.name).read_text() == 'CUSTOM TABLE'
    assert not (run / table.name).is_symlink()
    assert (run / coords.name).read_text() == '43.1 -7.5 1 1\n'
    assert (run / note.name).read_text() == 'EXTRA DATA'
    assert (run / '.wind_inputs.sha256').exists()
    print('PASS: copies every wind* file adjacent to config, independently')

    call(nml, run)
    print('PASS: rerun preserves identical independent files')

    # The real stage's link_wrf_runtime must preserve the independent table.
    wrf = root / 'WRF'; (wrf / 'run').mkdir(parents=True)
    (wrf / 'run' / table.name).write_text('OFFICIAL TABLE')
    (wrf / 'run' / 'wind-turbine-5.tbl').write_text('DEFAULT EXTRA TABLE')
    script = f'''set -Eeuo pipefail
WRF_DIR={str(wrf)!r}
WRF_CASE={str(run)!r}
source {str(ROOT / 'lib/common.sh')!r}
link_wrf_runtime
'''
    res = subprocess.run(['bash', '-c', script], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert not (run / table.name).is_symlink()
    assert (run / table.name).read_text() == 'CUSTOM TABLE'
    assert (run / 'wind-turbine-5.tbl').is_symlink()
    assert (run / 'wind-turbine-5.tbl').resolve() == (wrf / 'run' / 'wind-turbine-5.tbl').resolve()
    print('PASS: WRF/runtime links preserve custom copies and default fallback')

    # Changed source: archive older files + inventory, then replace.
    table.chmod(0o644)
    table.write_text('CHANGED CUSTOM TABLE')
    preview = call(nml, run, check=True)
    assert 'archive previous: True' in preview.stdout
    assert (run / table.name).read_text() == 'CUSTOM TABLE'
    result = call(nml, run)
    assert 'INPUTS_ARCHIVED' in result.stdout
    assert (run / table.name).read_text() == 'CHANGED CUSTOM TABLE'
    archives = sorted((run / 'archive/wind_inputs').iterdir())
    assert len(archives) == 1
    assert (archives[0] / table.name).read_text() == 'CUSTOM TABLE'
    assert (archives[0] / '.wind_inputs.sha256').exists()
    print('PASS: changed source is archived and replaced with new input')

    # Changed run-local file, same source: archive the manual edit, then heal.
    (run / table.name).chmod(0o644)
    (run / table.name).write_text('CHANGED STAGED TABLE')
    call(nml, run)
    assert (run / table.name).read_text() == 'CHANGED CUSTOM TABLE'
    archives = sorted((run / 'archive/wind_inputs').iterdir())
    assert len(archives) == 2
    assert any((archive / table.name).exists() and (archive / table.name).read_text() == 'CHANGED STAGED TABLE' for archive in archives)
    print('PASS: manually changed run-local file archived and recovered')

    # Unchanged rerun creates no new archive.
    call(nml, run)
    assert len(list((run / 'archive/wind_inputs').iterdir())) == 2
    print('PASS: identical rerun does not create unnecessary archive')

    # Delete one custom source: it must cease to be an old, stale custom file.
    coords.unlink()
    call(nml, run)
    assert not (run / coords.name).exists()
    assert any((archive / coords.name).exists() for archive in (run / 'archive/wind_inputs').iterdir())
    print('PASS: removed source removes obsolete run-local copy after archive')

    # Default WRF link comes back on the next stage startup.
    (wrf / 'run' / coords.name).write_text('OFFICIAL POSITIONS')
    res = subprocess.run(['bash', '-c', script], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert (run / coords.name).is_symlink()
    assert (run / coords.name).read_text() == 'OFFICIAL POSITIONS'
    print('PASS: removed custom source reverts to original WRF/run symlink')

    # No wind* source files left: all old independent data are removed.
    table.unlink()
    note.unlink()
    call(nml, run)
    assert (run / table.name).is_symlink() or not (run / table.name).exists()
    assert not (run / note.name).exists()
    assert not (run / '.wind_inputs.sha256').exists()
    print('PASS: no source files clears private copies and inventory')

    # New run with missing inventory and a legacy private file: preserve it.
    legacy = root / 'legacy'; legacy.mkdir()
    (legacy / 'windturbines.txt').write_text('LEGACY FILE')
    (c / 'windturbines.txt').write_text('NEW POSITION FILE')
    call(nml, legacy)
    assert (legacy / 'windturbines.txt').read_text() == 'NEW POSITION FILE'
    assert (sorted((legacy / 'archive/wind_inputs').iterdir())[0] / 'windturbines.txt').read_text() == 'LEGACY FILE'
    print('PASS: old untracked private wind file is archived')

    # Archive disabled is an explicit opt-out; loud warning and replacement.
    noarchive = root / 'noarchive'; noarchive.mkdir()
    na_cfg = noarchive / 'case.nml'
    config(na_cfg, '1')
    with na_cfg.open('a') as file:
        file.write('&workflow\n archive_previous_outputs = .false.,\n/\n')
    na_table = noarchive / 'wind-turbine-1.tbl'
    na_table.write_text('FIRST')
    na_run = root / 'na_run'
    call(na_cfg, na_run)
    na_table.write_text('SECOND')
    result = call(na_cfg, na_run)
    assert 'without archive' in result.stderr
    assert (na_run / na_table.name).read_text() == 'SECOND'
    assert not (na_run / 'archive/wind_inputs').exists()
    print('PASS: archive_previous_outputs=false replaces with warning')

    # Snapshot in output tree and source files in editable directory.
    snap_dir = root / 'snap'; snap_dir.mkdir()
    snapshot = snap_dir / 'case.nml'
    config(snapshot, '1')
    src_dir = root / 'source'; src_dir.mkdir()
    (src_dir / 'wind-turbine-9.tbl').write_text('FROM EDITABLE')
    run_snap = root / 'run_snap'
    call(snapshot, run_snap, source_dir=src_dir)
    assert (run_snap / 'wind-turbine-9.tbl').read_text() == 'FROM EDITABLE'
    print('PASS: immutable config snapshot with source-dir override')

    # Repeated replacements in the same second never overwrite an archive.
    rapid = root / 'rapid'; rapid.mkdir()
    rapid_cfg = rapid / 'case.nml'; config(rapid_cfg, '1')
    rapid_table = rapid / 'wind-turbine-7.tbl'
    rapid_table.write_text('VERSION 1')
    rapid_run = root / 'rapid_run'
    call(rapid_cfg, rapid_run)
    for version in (2, 3, 4):
        rapid_table.write_text(f'VERSION {version}')
        call(rapid_cfg, rapid_run)
    archive_versions = {
        (folder / rapid_table.name).read_text()
        for folder in (rapid_run / 'archive/wind_inputs').iterdir()
    }
    assert archive_versions == {'VERSION 1', 'VERSION 2', 'VERSION 3'}
    print('PASS: successive rapid reruns retain unique archives')

    # Distinct config directories make independent experiments unambiguous.
    other_c = root / 'other'; other_c.mkdir()
    other_nml = other_c / 'case.nml'; config(other_nml, '1')
    (other_c / 'windturbines.txt').write_text('43.1 -7.5 3\n')
    other_run = root / 'run_other'; call(other_nml, other_run)
    assert (other_run / 'windturbines.txt').is_file()
    assert not (other_run / table.name).exists()
    print('PASS: different source directories remain independent')

print('ALL TURBINE INPUT TESTS PASSED')
