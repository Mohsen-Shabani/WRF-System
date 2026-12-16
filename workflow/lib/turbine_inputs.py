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

"""Prepare immutable run-specific wind* inputs for WRF Workflow V1.0.

When any &wrf_physics/windfarm_opt is nonzero, use regular wind* files beside
original editable case config. Changes between consecutive completed runs are
archived (when archive_previous_outputs=.true.) before replacement. When no
custom source is provided, installed WRF/run symlinks remain the fallback.
The controller must acquire the case launch lock and reject active jobs before
calling this helper with write access; this module does not query Slurm itself.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config_tool import parse_config, vals  # noqa: E402

MANIFEST = '.wind_inputs.sha256'


def hash_file(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            sha.update(block)
    return sha.hexdigest()


def windfarm_enabled(config: Path) -> bool:
    groups = parse_config(config)
    values = vals(groups, 'wrf_physics', 'windfarm_opt')
    if not values:
        return False
    try:
        return any(int(v) != 0 for v in values)
    except ValueError as exc:
        raise ValueError(f'windfarm_opt must contain integer values, found: {values}') from exc


def archive_enabled(config: Path) -> bool:
    values = vals(parse_config(config), 'workflow', 'archive_previous_outputs')
    if not values:
        return True
    if len(values) != 1:
        raise ValueError('archive_previous_outputs must have one logical value')
    value = values[0].strip().lower()
    if value in ('.true.', 'true', 't', '1', 'yes'):
        return True
    if value in ('.false.', 'false', 'f', '0', 'no'):
        return False
    raise ValueError(f'Invalid archive_previous_outputs value: {values[0]}')


def discover(source_dir: Path) -> dict[str, Path]:
    found = {}
    for path in sorted(source_dir.glob('wind*')):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'Unsafe wind* input (must be a regular file, not a link/directory): {path}')
        if path.stat().st_size <= 0:
            raise ValueError(f'Empty wind* input: {path}')
        found[path.name] = path
    return found


def old_inventory(file: Path) -> dict[str, str] | None:
    if not os.path.lexists(file):
        return None
    if file.is_symlink() or not file.is_file():
        raise ValueError(f'Invalid turbine inventory: {file}')
    result = {}
    for row in file.read_text(encoding='utf-8').splitlines():
        fields = row.split('  ', 1)
        if (len(fields) != 2 or len(fields[0]) != 64 or
                any(c not in '0123456789abcdef' for c in fields[0]) or
                not fields[1].startswith('wind') or '/' in fields[1] or
                fields[1] in result):
            raise ValueError(f'Malformed turbine inventory: {file}')
        result[fields[1]] = fields[0]
    return result


def temp_copy(source: Path, run_dir: Path, expected: str) -> Path:
    fd, name = tempfile.mkstemp(prefix='.windcopy_', dir=run_dir)
    path = Path(name)
    try:
        with os.fdopen(fd, 'wb') as target, source.open('rb') as stream:
            shutil.copyfileobj(stream, target)
        if hash_file(path) != expected:
            raise ValueError(f'Turbine source changed while copying: {source}')
        os.chmod(path, 0o444)
        return path
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def save_manifest(path: Path, hashes: dict[str, str]) -> None:
    fd, name = tempfile.mkstemp(prefix='.windmanifest_', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as target:
            for filename in sorted(hashes):
                target.write(f'{hashes[filename]}  {filename}\n')
        os.replace(name, path)
    finally:
        if os.path.lexists(name):
            os.unlink(name)


def stage_archive(run_dir: Path, to_back_up: set[str], manifest: Path) -> Path | None:
    files = [run_dir / name for name in sorted(to_back_up) if os.path.lexists(run_dir / name)]
    if os.path.lexists(manifest):
        files.append(manifest)
    previous_report = run_dir / 'slurm' / 'turbine_inputs_report.txt'
    if not files:
        return None
    archive_root = run_dir / 'archive' / 'wind_inputs'
    archive_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    dest = Path(tempfile.mkdtemp(prefix=f'{stamp}_', dir=archive_root))
    try:
        for source in files:
            target = dest / source.name
            if source.is_symlink():
                target.symlink_to(os.readlink(source))
            elif source.is_file():
                shutil.copy2(source, target)
            else:
                raise ValueError(f'Unsupported run-specific wind input: {source}')
        if previous_report.is_file() and not previous_report.is_symlink():
            shutil.copy2(previous_report, dest / 'turbine_inputs_report.previous.txt')
    except BaseException:
        shutil.rmtree(dest)
        raise
    return dest


def prepare(config: Path, run_dir: Path, check: bool, source_dir: Path | None = None) -> None:
    if not windfarm_enabled(config):
        print('[TURBINES] windfarm_opt absent or all zero: no custom wind* staging')
        return

    source_dir = source_dir if source_dir is not None else config.parent
    sources = discover(source_dir)
    hashes = {name: hash_file(path) for name, path in sources.items()}
    manifest = run_dir / MANIFEST
    previous = old_inventory(manifest)
    can_archive = archive_enabled(config)

    # Only independent regular files are run-local data. Standard WRF/run
    # symlinks are fallbacks, and replacing a symlink does not overwrite its
    # installation target. Also capture legacy untracked regular wind* files.
    existing = {}
    if run_dir.exists():
        if not run_dir.is_dir() or run_dir.is_symlink():
            raise ValueError(f'Invalid WRF run directory: {run_dir}')
        for path in run_dir.glob('wind*'):
            if path.is_symlink():
                existing[path.name] = ('link', None)
            elif path.is_file():
                existing[path.name] = ('file', hash_file(path))
            else:
                raise ValueError(f'Unexpected run-local wind* path: {path}')

    needs_copy = set()
    for name, checksum in hashes.items():
        kind, saved_hash = existing.get(name, ('missing', None))
        if kind != 'file' or saved_hash != checksum:
            needs_copy.add(name)

    # Remove obsolete custom regular files so missing source names can fall
    # back to installed WRF/run links. Never remove unrelated default links.
    obsolete = {name for name, (kind, _) in existing.items()
                if name not in hashes and kind == 'file'}
    # If an inventory-tracked symlink replaced a former copy, clean it up too.
    obsolete.update(name for name in (previous or {}) if name not in hashes and name in existing)

    changed_inventory = previous is not None and previous != hashes
    damaged_copy = any(name in (previous or {}) and name in needs_copy
                       and existing.get(name, ('', None))[0] == 'file'
                       for name in hashes)
    # Backup independent files being replaced, removed or differing from the
    # recorded inventory (including manual changes). No need to archive
    # standard WRF/run links that have never been run-specific.
    backup_names = {name for name in (previous or {}) if name in existing}
    backup_names.update(name for name in (needs_copy | obsolete)
                        if existing.get(name, ('', None))[0] == 'file')
    archive_needed = changed_inventory or damaged_copy or bool(obsolete) or any(
        existing.get(name, ('', None))[0] == 'file' for name in needs_copy)

    if check:
        print(f'[TURBINES] dry-run: {len(sources)} source wind* file(s) beside {source_dir}')
        print(f'[TURBINES] to copy: {len(needs_copy)}; to remove: {len(obsolete)}; '
              f'archive previous: {archive_needed and can_archive}')
        if archive_needed and not can_archive:
            print('[TURBINES] WARNING: previous wind input(s) will be replaced without archive')
        return

    if not sources and not existing and previous is None:
        print('[TURBINES] no local wind* inputs; installed WRF/run links remain the fallback')
        print('[TURBINES] ensure required turbine-position files exist for the selected WRF scheme')
        return

    run_dir.mkdir(parents=True, exist_ok=True)
    # Prestage and verify all replacements before archiving or altering files.
    pending: dict[str, Path] = {}
    try:
        for name in sorted(needs_copy):
            pending[name] = temp_copy(sources[name], run_dir, hashes[name])
        for name, source in sources.items():
            if hash_file(source) != hashes[name]:
                raise ValueError(f'Turbine source changed during preparation: {source}')

        if archive_needed:
            if can_archive:
                archive = stage_archive(run_dir, backup_names, manifest)
                if archive:
                    print(f'[TURBINES] INPUTS_ARCHIVED: {archive}')
            else:
                print('[TURBINES] WARNING: archive_previous_outputs=.false.; '
                      'replacing previous wind inputs without archive', file=sys.stderr)

        for name in sorted(obsolete):
            (run_dir / name).unlink()
            print(f'[TURBINES] removed obsolete custom input: {name}')
        for name, staged in pending.items():
            os.replace(staged, run_dir / name)
            print(f'[TURBINES] run-specific input: {run_dir / name}')

        # Even identical old files receive a current manifest, so future
        # changes (including removal of a wind* source) can be recognized.
        if hashes:
            save_manifest(manifest, hashes)
        else:
            manifest.unlink(missing_ok=True)
        print(f'[TURBINES] {len(hashes)} custom wind* file(s) ready; '
              'unsupplied files use installed WRF/run links where available')
        if not hashes:
            print('[TURBINES] ensure required turbine-position files exist for the selected WRF scheme')
    finally:
        for staged in pending.values():
            try:
                staged.unlink()
            except FileNotFoundError:
                pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True,
                        help='Validated case config (usually pending snapshot)')
    parser.add_argument('--source-dir', type=Path, help='Directory of original editable .nml')
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    try:
        config = args.config.resolve(strict=True)
        prepare(config, args.run_dir, args.check,
                args.source_dir.resolve(strict=True) if args.source_dir else None)
    except (ValueError, OSError) as exc:
        print(f'[FAILED] TURBINE_INPUTS / {exc}', file=sys.stderr)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
