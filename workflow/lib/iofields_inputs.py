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

"""Stage WRF runtime I/O field files named by &wrf_time_control/iofields_filename.

Sources live beside the original editable case .nml; destinations live beside
namelist.input in the case's WRF run directory. Uses an independent SHA256
inventory and optional archives to keep reruns traceable. Only the workflow
controller is allowed to call --prepare while holding the launch lock and
having checked for active jobs.
"""
from __future__ import annotations
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config_tool import parse_config, vals, unquote, logical

INVENTORY = '.iofields_inputs.sha256'
SAFE_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]*\Z')
RESERVED = {'namelist.input', 'namelist.input.generated', 'real.exe', 'wrf.exe',
            'ndown.exe', 'tc.exe', INVENTORY}


def filenames(config: Path) -> list[str]:
    groups = parse_config(config)
    result = [unquote(v) for v in vals(groups, 'wrf_time_control', 'iofields_filename')]
    for name in result:
        if (not SAFE_NAME.fullmatch(name) or name in ('.', '..') or '..' in name
                or name in RESERVED or name.startswith(('wrfout', 'wrfinput', 'wrfbdy', 'wrfrst', 'rsl.'))):
            raise ValueError(f'Unsafe iofields_filename {name!r}: use a plain filename without directories')
    return list(dict.fromkeys(result))  # same file is allowed for multiple domains


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def required_sources(config: Path, source_dir: Path) -> dict[str, tuple[Path, str]]:
    result = {}
    for name in filenames(config):
        path = source_dir / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f'Missing/empty/nonregular iofields file: {path} (put it beside the editable .nml)')
        result[name] = (path, digest(path))
    return result


def get_inventory(path: Path) -> dict[str, str]:
    if not os.path.lexists(path):
        return {}
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'Unsafe iofields inventory: {path}')
    entries = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        match = re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9][A-Za-z0-9_.-]*)', line)
        if match is None or match[2] in entries:
            raise ValueError(f'Invalid iofields inventory line: {line!r}')
        entries[match[2]] = match[1]
    return entries


def replace_atomic(source: Path, destination: Path, sha: str) -> None:
    fd, temp = tempfile.mkstemp(prefix='.iofields_', dir=destination.parent)
    try:
        with os.fdopen(fd, 'wb') as target, source.open('rb') as src:
            shutil.copyfileobj(src, target)
        if digest(Path(temp)) != sha:
            raise ValueError(f'Source changed while staging: {source}')
        os.chmod(temp, 0o444)
        os.replace(temp, destination)  # replaces a run-local symlink, never follows it
    finally:
        if os.path.lexists(temp):
            os.unlink(temp)


def write_inventory(path: Path, hashes: dict[str, str]) -> None:
    fd, temp = tempfile.mkstemp(prefix='.iofields_manifest_', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            for name, sha in sorted(hashes.items()):
                stream.write(f'{sha}  {name}\n')
        os.replace(temp, path)
    finally:
        if os.path.lexists(temp):
            os.unlink(temp)


def prepare(config: Path, source_dir: Path, run_dir: Path) -> None:
    sources = required_sources(config, source_dir)
    if not sources:
        print('[IOFIELDS] No iofields_filename configured; nothing to stage')
        return
    run_dir.mkdir(parents=True, exist_ok=True)
    if run_dir.is_symlink():
        raise ValueError(f'Unsafe symlink run directory: {run_dir}')
    manifest = run_dir / INVENTORY
    previous = get_inventory(manifest)
    hashes = {name: sha for name, (_, sha) in sources.items()}
    changed = []
    for name, (source, sha) in sources.items():
        dest = run_dir / name
        if dest.is_symlink() or not dest.is_file() or digest(dest) != sha:
            changed.append(name)
    obsolete = [name for name in previous if name not in hashes and os.path.lexists(run_dir / name)]
    if not changed and not obsolete and previous == hashes:
        print(f'[IOFIELDS] {len(sources)} distinct file(s) already staged unchanged')
        return

    groups = parse_config(config)
    can_archive = logical(groups, 'workflow', 'archive_previous_outputs', True)
    to_archive = [run_dir / name for name in sorted(set(changed + obsolete))
                  if os.path.lexists(run_dir / name)]
    if os.path.lexists(manifest):
        to_archive.append(manifest)
    if can_archive and to_archive:
        root = run_dir / 'archive' / 'iofields_inputs'
        root.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(
            prefix=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ_'), dir=root))
        for old in to_archive:
            target = folder / old.name
            if old.is_symlink():
                target.symlink_to(os.readlink(old))
            elif old.is_file():
                shutil.copy2(old, target)
            else:
                raise ValueError(f'Unsafe existing runtime file: {old}')
        print(f'[IOFIELDS] Archived previous input(s): {folder}')
    elif to_archive:
        print('[IOFIELDS] WARNING: overwriting without archive (archive_previous_outputs=.false.)',
              file=sys.stderr)
    for name in obsolete:
        (run_dir / name).unlink()
    for name in changed:
        src, sha = sources[name]
        replace_atomic(src, run_dir / name, sha)
        print(f'[IOFIELDS] Staged {src} -> {run_dir / name}')
    write_inventory(manifest, hashes)
    verify(config, run_dir)


def verify(config: Path, run_dir: Path) -> None:
    names = filenames(config)
    if not names:
        return
    inventory = get_inventory(run_dir / INVENTORY)
    if set(inventory) != set(names):
        raise ValueError('iofields runtime inventory does not match iofields_filename configuration')
    for name in names:
        target = run_dir / name
        if target.is_symlink() or not target.is_file() or not target.stat().st_size:
            raise ValueError(f'Missing or unsafe run-local iofields file: {target}')
        if digest(target) != inventory[name]:
            raise ValueError(f'iofields runtime file checksum mismatch: {target}')
    print(f'[IOFIELDS] Verified {len(names)} distinct runtime file(s) in {run_dir}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--source-dir', type=Path)
    parser.add_argument('--run-dir', type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--prepare', action='store_true')
    mode.add_argument('--verify', action='store_true')
    mode.add_argument('--list', action='store_true')
    args = parser.parse_args()
    try:
        if args.list:
            for name in filenames(args.config):
                print(name)
        elif args.verify:
            if args.run_dir is None: parser.error('--verify requires --run-dir')
            verify(args.config, args.run_dir)
        else:
            source = args.source_dir if args.source_dir is not None else args.config.parent
            if args.check:
                paths = required_sources(args.config, source)
                print(f'[IOFIELDS] Checked {len(paths)} source input(s) in {source}')
            else:
                if args.run_dir is None: parser.error('--prepare requires --run-dir')
                prepare(args.config, source, args.run_dir)
    except (OSError, ValueError) as exc:
        print(f'[FAILED] IOFIELDS: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
