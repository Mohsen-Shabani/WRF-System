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

"""WRF Workflow V1.0: turbine input inventory and WRF log evidence.

INPUTS report: identifies files made available to a WRF run.  Never claims
that the Fortran model actually opened them.

LOGS report: lists actual messages found in rsl logs.  Never synthesizes
[WINDFARM] Loaded or Initialization completed records.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config_tool import parse_config, vals  # noqa: E402

INVENTORY = '.wind_inputs.sha256'
WINDFARM_LINE = re.compile(r'\[WINDFARM\]|WINDFARM\s+Turbine\s*#|WRF loc:', re.I)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for buf in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(buf)
    return digest.hexdigest()


def write_atomic(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.wind_report_', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(data)
        os.replace(name, path)
    finally:
        if os.path.lexists(name):
            os.unlink(name)


def opt_values(config: Path) -> list[int]:
    values = vals(parse_config(config), 'wrf_physics', 'windfarm_opt')
    return [int(v) for v in values] if values else []


def manifest_hashes(directory: Path) -> dict[str, str]:
    file = directory / INVENTORY
    if not file.exists():
        return {}
    if file.is_symlink() or not file.is_file():
        raise ValueError(f'unsafe inventory: {file}')
    result: dict[str, str] = {}
    for line in file.read_text(encoding='utf-8').splitlines():
        fields = line.split('  ', 1)
        if (len(fields) != 2 or len(fields[0]) != 64 or
                any(c not in '0123456789abcdef' for c in fields[0]) or
                not fields[1].startswith('wind') or '/' in fields[1] or
                fields[1] in result):
            raise ValueError(f'Invalid inventory row in {file}')
        result[fields[1]] = fields[0]
    return result


def collect_report(config: Path, run_dir: Path, wrf_dir: Path,
                   source_dir: Path, phase: str, preview: bool = False) -> tuple[str, bool]:
    opts = opt_values(config)
    enabled = any(x != 0 for x in opts)
    lines = [
        '========== WIND TURBINE INPUTS REPORT ==========',
        f'phase: {phase}',
        f'created_utc: {datetime.now(timezone.utc).isoformat(timespec="seconds")}',
        f'case_configuration: {config}',
        f'run_directory: {run_dir}',
        f'wrf_installation: {wrf_dir}',
        f'windfarm_opt: {", ".join(map(str, opts)) if opts else "not specified"}',
        f'windfarm_enabled: {str(enabled).lower()}',
    ]
    if not enabled:
        lines.extend(['No windfarm inputs required (windfarm_opt absent/all zero).',
                      'No file-read claim is made.',
                      '==============================================='])
        return '\n'.join(lines) + '\n', True

    manifest = manifest_hashes(run_dir)
    installed = wrf_dir / 'run'
    default_names = {p.name for p in installed.glob('wind*') if p.is_file()} if installed.is_dir() else set()
    run_names = {p.name for p in run_dir.glob('wind*')} if run_dir.is_dir() else set()
    preview_sources = ({p.name: p for p in source_dir.glob('wind*') if p.is_file()}
                       if preview and source_dir.is_dir() else {})
    names = sorted(run_names | default_names | set(manifest) | set(preview_sources))
    lines += ['Note: available files != proof that wrf.exe actually read these files.',
              '']
    valid = True
    if not names:
        lines.append('WARNING: No wind* files found in the Run or original WRF/run directory.')
    for name in names:
        path = run_dir / name
        install_path = installed / name
        origin = (source_dir / name) if name in manifest else install_path
        target = ''
        checksum = 'N/A'
        if name in preview_sources:
            origin = preview_sources[name]
            checksum = sha256(origin)
            if path.is_file() and not path.is_symlink() and sha256(path) == checksum:
                status = 'ALREADY_COPIED'
            elif path.exists() or path.is_symlink():
                status = 'PLANNED_REPLACE_WITH_COPY'
            else:
                status = 'PLANNED_COPY'
        elif path.is_symlink():
            target = os.readlink(path)
            resolved = path.resolve(strict=False)
            if not resolved.is_file():
                status = 'BROKEN_SYMLINK'
                valid = False
            else:
                checksum = sha256(path)
                if name in manifest:
                    status = 'ERROR_EXPECTED_RUN_COPY'
                    valid = False
                elif resolved != install_path.resolve(strict=False):
                    status = 'WRONG_SYMLINK_TARGET'
                    valid = False
                else:
                    status = 'SYMLINK'
        elif path.exists():
            if not path.is_file():
                status = 'INVALID_PATH'
                valid = False
            else:
                checksum = sha256(path)
                if name in manifest:
                    if checksum == manifest[name]:
                        status = 'RUN_SPECIFIC_COPY'
                    else:
                        status = 'COPY_SHA256_MISMATCH'
                        valid = False
                else:
                    status = 'UNTRACKED_LOCAL_FILE'
                    origin = path
                    # Legacy untracked files should not be falsely marked copied.
        elif name in manifest:
            status = 'MISSING_RUN_COPY'
            valid = False
        elif install_path.is_file():
            status = 'SYMLINK_PENDING'  # Link made by link_wrf_runtime on the compute node.
            checksum = sha256(install_path)
        else:
            status = 'MISSING_DEFAULT'
            valid = False
        lines += [f'FILE: {name}', f'  source: {origin}',
                  f'  destination: {path}', f'  status: {status}',
                  f'  sha256: {checksum}']
        if target:
            lines.append(f'  symlink_target: {target}')
    lines += ['', f'files_listed: {len(names)}',
              f'input_integrity: {"OK" if valid else "FAILED"}',
              'WRF open/read verification: NOT CHECKED BY THIS REPORT',
              '===============================================']
    return '\n'.join(lines) + '\n', valid


def input_report(args: argparse.Namespace) -> int:
    config = args.config.resolve(strict=True)
    run_dir = args.run_dir.resolve(strict=False)
    wrf_dir = args.wrf_dir.resolve(strict=True)
    source_dir = args.source_dir.resolve(strict=True) if args.source_dir else config.parent
    output, valid = collect_report(config, run_dir, wrf_dir, source_dir, args.phase, args.check)
    print(output, end='')
    if not args.check:
        dest = args.output or run_dir / 'slurm/turbine_inputs_report.txt'
        write_atomic(dest, output)
        print(f'[TURBINES] INPUT_REPORT_SAVED: {dest}')
    if not valid:
        print('[FAILED] TURBINE_INPUTS: inconsistent run-local files or symlinks', file=sys.stderr)
    return 0 if valid else 1


def wrf_logs_report(args: argparse.Namespace) -> int:
    run_dir = args.run_dir.resolve(strict=True)
    log_files = [run_dir / 'rsl.error.0000', run_dir / 'rsl.out.0000']
    seen: list[tuple[str, str]] = []
    for logfile in log_files:
        if not logfile.is_file():
            continue
        with logfile.open('r', encoding='utf-8', errors='replace') as stream:
            for row in stream:
                if WINDFARM_LINE.search(row):
                    if len(seen) < 100:
                        seen.append((logfile.name, row.rstrip()[:700]))
    lines = [
        '========== WRF WINDFARM LOG EVIDENCE ==========',
        f'run_directory: {run_dir}',
        'files_checked: rsl.error.0000, rsl.out.0000 (rank 0 only)',
        'Note: only messages emitted by actual WRF are reported here.',
    ]
    if seen:
        lines.append(f'WRF windfarm message(s) found: {len(seen)} (up to 100 shown)')
        for filename, line in seen:
            lines.append(f'[{filename}] {line}')
        if any('[WINDFARM]' in line and 'Initialization completed' in line for _, line in seen):
            lines.append('WRF initialization message: PRESENT (self-reported)')
        else:
            lines.append('WRF initialization completed message: NOT OBSERVED')
    else:
        lines.extend(['WRF windfarm messages: NOT OBSERVED in rank 0 logs',
                      'This does NOT prove files were not read.',
                      'For other ranks: grep -Ein "WINDFARM|wind.turbine" rsl.out.* rsl.error.*'])
    lines.append('===============================================')
    result = '\n'.join(lines) + '\n'
    print(result, end='')
    if args.output:
        write_atomic(args.output, result)
        print(f'[TURBINES] WRF_LOG_REPORT_SAVED: {args.output}')
    return 0  # Lack of diagnostic log messages does not imply a failed model run.


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    ip = subs.add_parser('inputs', help='List prepared run-specific copies and official WRF links')
    ip.add_argument('--config', required=True, type=Path)
    ip.add_argument('--run-dir', required=True, type=Path)
    ip.add_argument('--wrf-dir', required=True, type=Path)
    ip.add_argument('--source-dir', type=Path, help='Original case configuration directory')
    ip.add_argument('--phase', default='PRE_SUBMISSION')
    ip.add_argument('--output', type=Path)
    ip.add_argument('--check', action='store_true', help='Print report, do not write a file')
    lp = subs.add_parser('wrf-logs', help='Extract real WRF-emitted turbine diagnostics from rsl files')
    lp.add_argument('--run-dir', required=True, type=Path)
    lp.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        rc = input_report(args) if args.command == 'inputs' else wrf_logs_report(args)
    except (OSError, ValueError) as exc:
        print(f'[FAILED] TURBINE_REPORT: {exc}', file=sys.stderr)
        rc = 1
    raise SystemExit(rc)


if __name__ == '__main__':
    main()
