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

"""Utilities for the WRF/WPS case workflow.

The user-facing case_config.nml is namelist-like, but it is intentionally a
workflow configuration file, not a file read directly by WRF or WPS.

Commands:
  validate CONFIG
  get CONFIG SECTION KEY [DEFAULT]
  list CONFIG SECTION KEY
  sources CONFIG
  generate-geogrid CONFIG OUTPUT WPS_GEOG_DIR WPS_DIR
  generate-ungrib CONFIG SOURCE OUTPUT
  generate-mod-levs CONFIG OUTPUT
  generate-metgrid CONFIG OUTPUT WPS_DIR
  generate-wrf CONFIG MET_EM_FILE OUTPUT
  plan CONFIG
  fingerprint CONFIG STAGE
  fingerprint-data CONFIG STAGE
  expected-count CONFIG [wps|wrf] [DOMAIN]
  expected-times CONFIG [wps|wrf] [DOMAIN]
  forcing-files CONFIG SOURCE
"""

from __future__ import annotations

import re
import shlex
import csv
import difflib
import subprocess
import sys
import hashlib
import json
import os
import glob
from collections import OrderedDict
from datetime import datetime, timedelta
from pathlib import Path



SCHEMA_DIR = Path(__file__).resolve().parent
WRF_SCHEMA_FILE = SCHEMA_DIR / "wrf_namelist_variables.csv"
WPS_SCHEMA_FILE = SCHEMA_DIR / "wps_namelist_variables.csv"

# Workflow-only sections remain strict and are not passed to WRF/WPS.
#
# ``&shared`` is intentionally NOT maintained as a hard-coded allow-list here.
# Shared variables are validated dynamically against the existing WPS and WRF
# schema CSV files. A normal shared variable must exist in both schemas for the
# selected WPS/WRF versions. Time windows are workflow-owned sections.
INTERNAL_KEYS = {
    "wps_time": {"start_date", "end_date", "interval_seconds"},
    "wrf_time": {"start_date", "end_date"},
    "case": {"case_name", "run_name", "wrf_version", "wps_version", "env_name", "wps_env_name", "wrf_env_name"},
    "workflow": {
        "run_geogrid", "run_ungrib", "run_mod_levs", "run_metgrid", "run_real", "run_wrf",
        "mod_levs_sources",
        "dry_run", "geogrid_source_dir", "monitor_wrf", "monitor_level",
        "follow_stages", "validate_reuse", "prevent_duplicate_jobs",
        "quarantine_failed_outputs", "archive_previous_outputs",
    },
    "slurm": {
        "account", "qos", "partition",
        *{f"{stage}_{suffix}" for stage in ("geogrid", "ungrib", "mod_levs", "metgrid", "real", "wrf")
          for suffix in ("ntasks", "cpus_per_task", "mem_per_cpu", "time", "nodes",
                         "ntasks_per_node", "array")},
    },
    "forcing": {"type", "forcing_dir", "sources"},
}

def load_schema(path: Path):
    """Load schema rows, preserving version-specific duplicates.

    A variable may have more than one rule when its namelist behavior differs
    between WRF or WPS releases. ``applies_to`` determines which rule is active
    for the selected model version. Blank/``all`` applies_to rows are fallbacks.
    """
    rules = {}
    sections = set()
    with path.open(newline='') as f:
        for row in csv.DictReader(f):
            section = row['section'].strip().lower()
            variable = row['variable'].strip().lower()
            sections.add(section)
            rules.setdefault((section, variable), []).append(row)
    return rules, sections


def select_schema_rule(candidates, target_version: str | None):
    """Choose the best schema rule for target_version.

    Exact ``applies_to`` matches take precedence over a generic blank/``all``
    rule.  ``applies_to`` may contain multiple versions separated by ``|``.
    """
    if not candidates:
        return None
    target = (target_version or '').strip().lower().lstrip('v')
    fallback = None
    for row in candidates:
        scope = (row.get('applies_to') or '').strip()
        if not scope or scope.lower() in ('all', '*'):
            if fallback is None:
                fallback = row
            continue
        versions = {v.strip().lower().lstrip('v') for v in scope.split('|') if v.strip()}
        if target and target in versions:
            return row
    return fallback


def _value_type_ok(value: str, kind: str) -> bool:
    kind = (kind or 'any').strip().lower()
    if kind in ('', 'any', 'raw'):
        return True
    v = unquote(value.strip())
    if kind == 'logical':
        return v.lower() in ('.true.', 'true', 't', 'yes', '1', '.false.', 'false', 'f', 'no', '0')
    if kind == 'integer':
        return re.fullmatch(r'[+-]?\d+', v) is not None
    if kind == 'real':
        return re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eEdD][+-]?\d+)?', v) is not None
    if kind == 'string':
        q = value.strip()
        return len(q) >= 2 and q[0] == q[-1] and q[0] in ("'", '"')
    if kind.endswith('_array'):
        base = kind[:-6]
        return all(_value_type_ok(x, base) for x in split_values(value))
    return True


def _rules_for_variable(rules, variable, target_version):
    """Return active schema rules for variable across native sections."""
    out = []
    for (section, name), candidates in rules.items():
        if name != variable:
            continue
        rule = select_schema_rule(candidates, target_version)
        if rule is not None:
            out.append((section, rule))
    return out


def _validate_values_against_rule(r, label, display_section, key, raw_value, rule,
                                  max_dom, enforce_count=True):
    """Apply one CSV schema rule to a supplied value."""
    values = split_values(raw_value)
    kind = rule.get('type', 'any')
    for v in values:
        if not _value_type_ok(v, kind):
            r.fail(label, 'TYPE',
                   f"&{display_section} / {key}: value {v!r} does not match type {kind}.")

    allowed = [x for x in (rule.get('allowed_values') or '').split('|') if x != '']
    if allowed:
        normalized_allowed = {x.lower() for x in allowed}
        bad = [unquote(v) for v in values if unquote(v).lower() not in normalized_allowed]
        if bad:
            r.fail(label, 'ALLOWED_VALUE',
                   f"&{display_section} / {key}: invalid value(s) {', '.join(bad)}. "
                   f"Allowed: {' | '.join(allowed)}")

    if enforce_count:
        is_max_dom = str(rule.get('max_dom', '')).strip().lower() == 'true'
        is_array_type = (kind or '').strip().lower().endswith('_array')
        if is_max_dom:
            if max_dom and len(values) != max_dom:
                r.fail(label, 'DOMAIN_COUNT',
                       f"&{display_section} / {key}: expected {max_dom} value(s) because this is a max_dom variable; "
                       f"found {len(values)}.")
        elif not is_array_type and len(values) != 1:
            r.fail(label, 'VALUE_COUNT',
                   f"&{display_section} / {key}: expected exactly 1 value because max_dom=false; "
                   f"found {len(values)}.")

    if str(rule.get('deprecated', '')).strip().lower() == 'true':
        r.warn(label, 'DEPRECATED', f"&{display_section} / {key} is marked deprecated in the schema.")


def validate_shared_group(groups, r, max_dom, wrf_rules, wps_rules,
                          wrf_version=None, wps_version=None):
    """Validate &shared from the same native WRF/WPS schema CSVs.

    Normal shared variables are accepted only when an active rule exists for the
    same variable name in BOTH schemas. Values are checked against both rules.
    The shared representation has its own domain-count checks later in validate(),
    so native max_dom cardinality is not re-applied here (important for normalized
    fields such as dx/dy).

    The separate workflow time sections are validated by validate_time_windows().
    """
    assignments = groups.get('shared', {})
    for key, raw_value in assignments.items():
        if key in ('start_date', 'end_date', 'interval_seconds'):
            continue
        wps_matches = _rules_for_variable(wps_rules, key, wps_version)
        wrf_matches = _rules_for_variable(wrf_rules, key, wrf_version)

        if not wps_matches or not wrf_matches:
            missing = []
            if not wps_matches:
                missing.append(f"WPS {wps_version}")
            if not wrf_matches:
                missing.append(f"WRF {wrf_version}")
            r.fail('SHARED', 'NOT_COMMON',
                   f"&shared / {key}: variable is not common to the active WPS and WRF schemas "
                   f"(missing from {', '.join(missing)}). Put WPS-only variables in &wps_* "
                   f"and WRF-only variables in &wrf_*.")
            continue

        # A normal shared variable must also have compatible single/max_dom
        # semantics in both native schemas. This makes the CSVs, rather than a
        # hard-coded workflow list, authoritative for shared cardinality.
        wps_flags = {str(rule.get('max_dom', '')).strip().lower() == 'true' for _, rule in wps_matches}
        wrf_flags = {str(rule.get('max_dom', '')).strip().lower() == 'true' for _, rule in wrf_matches}
        if len(wps_flags) != 1 or len(wrf_flags) != 1 or wps_flags != wrf_flags:
            r.fail('SHARED', 'INCOMPATIBLE_SCHEMA',
                   f"&shared / {key}: WPS and WRF schema rules disagree on single/max_dom behavior.")
            continue

        # Validate type/allowed/deprecation against every active rule, but apply
        # the shared value-count rule only once because both schemas agree.
        first = True
        for _, rule in wps_matches:
            _validate_values_against_rule(r, 'SHARED/WPS', 'shared', key, raw_value,
                                          rule, max_dom, enforce_count=first)
            first = False
        for _, rule in wrf_matches:
            _validate_values_against_rule(r, 'SHARED/WRF', 'shared', key, raw_value,
                                          rule, max_dom, enforce_count=False)

def validate_schema_groups(groups, r, max_dom, wrf_version=None, wps_version=None):
    wrf_rules, wrf_sections = load_schema(WRF_SCHEMA_FILE)
    wps_rules, wps_sections = load_schema(WPS_SCHEMA_FILE)

    validate_shared_group(groups, r, max_dom, wrf_rules, wps_rules,
                          wrf_version, wps_version)

    # Strict workflow-owned sections. forcing_<SOURCE> is dynamic but its keys are strict.
    for section, assignments in groups.items():
        if section == 'shared':
            # Validated below by cross-checking the WPS and WRF schema CSVs.
            continue
        if section in INTERNAL_KEYS:
            unknown = [k for k in assignments if k not in INTERNAL_KEYS[section]]
            for key in unknown:
                suggestion = difflib.get_close_matches(key, sorted(INTERNAL_KEYS[section]), n=1, cutoff=0.72)
                hint = f" Did you mean {suggestion[0]!r}?" if suggestion else ''
                r.fail('CONFIG', 'UNKNOWN_VARIABLE', f"&{section} / {key}: unsupported workflow variable.{hint}")
        elif section.startswith('forcing_'):
            allowed = {'prefix', 'file_pattern', 'vtable', 'forcing_dir'}
            for key in assignments:
                if key not in allowed:
                    suggestion = difflib.get_close_matches(key, sorted(allowed), n=1, cutoff=0.72)
                    hint = f" Did you mean {suggestion[0]!r}?" if suggestion else ''
                    r.fail('FORCING', 'UNKNOWN_VARIABLE', f"&{section} / {key}: unsupported forcing variable.{hint}")

    # No unrecognised sections may disappear silently from a case configuration.
    for section in groups:
        if (section != 'shared' and section not in INTERNAL_KEYS
                and not section.startswith(('forcing_', 'wps_', 'wrf_'))):
            r.fail('CONFIG', 'UNKNOWN_SECTION',
                   f"&{section}: unsupported configuration section. "
                   "Use &wps_<native_section> or &wrf_<native_section> for model options.")

    # Data-driven native WPS/WRF groups. Prefixes in case_config map to native names.
    for prefix, rules, sections, label in (
        ('wps_', wps_rules, wps_sections, 'WPS'),
        ('wrf_', wrf_rules, wrf_sections, 'WRF'),
    ):
        all_names = sorted({var for (_, var) in rules})
        for config_section, assignments in groups.items():
            if config_section in INTERNAL_KEYS or not config_section.startswith(prefix):
                continue
            native_section = config_section[len(prefix):]
            if native_section not in sections:
                suggestion = difflib.get_close_matches(native_section, sorted(sections), n=1, cutoff=0.72)
                hint = f" Did you mean &{prefix}{suggestion[0]}?" if suggestion else ''
                r.fail(label, 'UNKNOWN_SECTION',
                       f"&{config_section} does not map to a documented {label} namelist section.{hint}")
                continue
            for key, raw_value in assignments.items():
                candidates = rules.get((native_section, key))
                target_version = wrf_version if label == 'WRF' else wps_version
                rule = select_schema_rule(candidates, target_version)
                if candidates and rule is None:
                    scopes = sorted({(row.get('applies_to') or '').strip() for row in candidates if (row.get('applies_to') or '').strip()})
                    r.fail(label, 'VERSION_UNSUPPORTED',
                           f"&{config_section} / {key}: no schema rule applies to {label} {target_version}. "
                           f"Available version rule(s): {', '.join(scopes) or 'none'}.")
                    continue
                if rule is None:
                    # Distinguish wrong section from completely unknown variable.
                    possible_sections = sorted(sec for (sec, var) in rules if var == key)
                    if possible_sections:
                        expected = ', '.join(f"&{prefix}{sec}" for sec in possible_sections)
                        r.fail(label, 'WRONG_SECTION',
                               f"&{config_section} / {key}: valid {label} variable, but not in this section. "
                               f"Expected section(s): {expected}")
                    else:
                        local_names = sorted(var for (sec, var) in rules if sec == native_section)
                        suggestion = difflib.get_close_matches(key, local_names or all_names, n=1, cutoff=0.72)
                        hint = f" Did you mean {suggestion[0]!r}?" if suggestion else ''
                        r.fail(label, 'UNKNOWN_VARIABLE',
                               f"&{config_section} / {key}: unknown {label} namelist variable.{hint}")
                    continue

                values = split_values(raw_value)
                kind = rule.get('type', 'any')
                for v in values:
                    if not _value_type_ok(v, kind):
                        r.fail(label, 'TYPE',
                               f"&{config_section} / {key}: value {v!r} does not match type {kind}.")

                allowed = [x for x in (rule.get('allowed_values') or '').split('|') if x != '']
                if allowed:
                    normalized_allowed = {x.lower() for x in allowed}
                    bad = [unquote(v) for v in values if unquote(v).lower() not in normalized_allowed]
                    if bad:
                        r.fail(label, 'ALLOWED_VALUE',
                               f"&{config_section} / {key}: invalid value(s) {', '.join(bad)}. "
                               f"Allowed: {' | '.join(allowed)}")

                is_max_dom = str(rule.get('max_dom', '')).strip().lower() == 'true'
                is_array_type = (kind or '').strip().lower().endswith('_array')
                if is_max_dom:
                    if max_dom and len(values) != max_dom:
                        r.fail(label, 'DOMAIN_COUNT',
                               f"&{config_section} / {key}: expected {max_dom} value(s) because this is a max_dom variable; "
                               f"found {len(values)}.")
                elif not is_array_type and len(values) != 1:
                    # Non-max_dom scalar variables are single-valued. Variables
                    # that legitimately carry arbitrary lists must use an *_array
                    # schema type (for example real_array or string_array).
                    r.fail(label, 'VALUE_COUNT',
                           f"&{config_section} / {key}: expected exactly 1 value because max_dom=false; "
                           f"found {len(values)}.")

                if str(rule.get('deprecated', '')).strip().lower() == 'true':
                    r.warn(label, 'DEPRECATED', f"&{config_section} / {key} is marked deprecated in the schema.")

# -----------------------------------------------------------------------------
# Parsing
# -----------------------------------------------------------------------------

def strip_comments(text: str) -> str:
    out_lines = []
    for line in text.splitlines():
        out = []
        quote = None
        i = 0
        while i < len(line):
            ch = line[i]
            if quote:
                out.append(ch)
                if ch == quote:
                    if i + 1 < len(line) and line[i + 1] == quote:
                        out.append(line[i + 1])
                        i += 1
                    else:
                        quote = None
            else:
                if ch in ("'", '"'):
                    quote = ch
                    out.append(ch)
                elif ch == '!':
                    break
                else:
                    out.append(ch)
            i += 1
        out_lines.append(''.join(out))
    return '\n'.join(out_lines)


def split_values(raw: str) -> list[str]:
    vals, buf = [], []
    quote = None
    i = 0
    while i < len(raw):
        ch = raw[i]
        if quote:
            buf.append(ch)
            if ch == quote:
                if i + 1 < len(raw) and raw[i + 1] == quote:
                    buf.append(raw[i + 1])
                    i += 1
                else:
                    quote = None
        else:
            if ch in ("'", '"'):
                quote = ch
                buf.append(ch)
            elif ch == ',':
                value = ''.join(buf).strip()
                if value:
                    vals.append(value)
                buf = []
            else:
                buf.append(ch)
        i += 1
    value = ''.join(buf).strip()
    if value:
        vals.append(value)
    return vals


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def parse_config(path: str | Path) -> OrderedDict[str, OrderedDict[str, str]]:
    path = Path(path)
    text = strip_comments(path.read_text())
    groups: OrderedDict[str, OrderedDict[str, str]] = OrderedDict()
    current_name = None
    current_lines: list[str] = []

    for lineno, line in enumerate(text.splitlines(), 1):
        m = re.match(r'^\s*&([A-Za-z_][A-Za-z0-9_]*)\s*$', line)
        if m:
            if current_name is not None:
                raise ValueError(
                    f"line {lineno}: section &{m.group(1)} starts before "
                    f"&{current_name} is closed with '/'"
                )
            current_name = m.group(1).lower()
            if current_name in groups:
                raise ValueError(f"line {lineno}: duplicate section &{current_name}")
            current_lines = []
            continue

        if current_name is not None and re.match(r'^\s*/\s*$', line):
            body = '\n'.join(current_lines)
            assignments: OrderedDict[str, str] = OrderedDict()
            matches = list(re.finditer(r'(?m)^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=', body))
            for i, match in enumerate(matches):
                key = match.group(1).lower()
                if key in assignments:
                    raise ValueError(f"duplicate parameter {key} in &{current_name}")
                start = match.end()
                end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
                raw = body[start:end].strip()
                raw = re.sub(r'[\s,]+$', '', raw)
                assignments[key] = raw
            groups[current_name] = assignments
            current_name = None
            current_lines = []
            continue

        if current_name is not None:
            current_lines.append(line)
        elif line.strip():
            raise ValueError(f"line {lineno}: text outside a section: {line.strip()}")

    if current_name is not None:
        raise ValueError(f"section &{current_name} is not closed with '/'")
    return groups


def raw(groups, section, key, default=None):
    return groups.get(section.lower(), {}).get(key.lower(), default)


def vals(groups, section, key) -> list[str]:
    value = raw(groups, section, key)
    return split_values(value) if value is not None else []


def scalar(groups, section, key, default=None):
    value = raw(groups, section, key)
    if value is None:
        return default
    values = split_values(value)
    if not values:
        return default
    return unquote(values[0])


def logical(groups, section, key, default=False) -> bool:
    value = scalar(groups, section, key, None)
    if value is None:
        return default
    low = value.lower()
    if low in ('.true.', 'true', 't', 'yes', '1'):
        return True
    if low in ('.false.', 'false', 'f', 'no', '0'):
        return False
    raise ValueError(f"&{section} {key} has invalid logical value {value!r}")


def quote_fortran(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def render_group(name: str, assignments: OrderedDict[str, str]) -> str:
    lines = [f"&{name}"]
    width = max((len(k) for k in assignments), default=0)
    for key, value in assignments.items():
        # Preserve multi-line user values without creating duplicate commas.
        parts = value.splitlines() or ['']
        if len(parts) == 1:
            lines.append(f" {key.ljust(width)} = {parts[0].strip()},")
        else:
            first = parts[0].strip()
            lines.append(f" {key.ljust(width)} = {first}")
            for p in parts[1:-1]:
                lines.append(f" {' ' * width}   {p.strip()}")
            last = parts[-1].strip().rstrip(',')
            lines.append(f" {' ' * width}   {last},")
    lines.append('/')
    return '\n'.join(lines)


# -----------------------------------------------------------------------------
# Validation helpers
# -----------------------------------------------------------------------------

class Reporter:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.ok_count = 0

    def ok(self, stage, step, msg=''):
        self.ok_count += 1
        print(f"[OK] {stage} / {step}")
        if msg:
            for line in str(msg).splitlines():
                print(f"     {line}")

    def warn(self, stage, step, msg):
        self.warnings.append((stage, step, msg))
        print(f"[WARNING] {stage} / {step}")
        for line in str(msg).splitlines():
            print(f"          {line}")

    def fail(self, stage, step, msg):
        self.errors.append((stage, step, msg))
        print(f"[FAILED] {stage} / {step}")
        for line in str(msg).splitlines():
            print(f"         {line}")


def validate(groups, config_path=None) -> int:
    r = Reporter()
    print('=' * 72)
    print('WRF/WPS CASE CONFIGURATION VALIDATION')
    print('=' * 72)
    if config_path:
        print(f"Config: {Path(config_path).resolve()}")
    print()

    # Required administrative groups.
    for section in ('case', 'workflow', 'shared', 'wps_time', 'wrf_time'):
        if section not in groups:
            r.fail('CONFIG', 'REQUIRED_SECTION', f"Missing required section &{section}")
        else:
            r.ok('CONFIG', 'SECTION', f"&{section}")

    if 'case' in groups:
        for key in ('case_name', 'run_name'):
            value = scalar(groups, 'case', key)
            if not value:
                r.fail('CONFIG', 'REQUIRED_PARAMETER', f'&case requires {key}')
            elif re.fullmatch(r'[A-Za-z0-9_.-]+', value) is None:
                r.fail('CONFIG', 'IDENTIFIER',
                       f'&case / {key}: {value!r} contains unsupported characters. '
                       'Use only letters, numbers, underscore, hyphen, and period.')
            else:
                r.ok('CONFIG', 'IDENTIFIER', f'{key} = {value}')

        # Validate environment names dynamically using select_env.sh.
        # select_env.sh is the single source of truth for environment names.

        selector = Path(__file__).resolve().parent.parent / 'select_env.sh'

        for key in ('env_name', 'wps_env_name', 'wrf_env_name'):
            if raw(groups, 'case', key) is not None:
                value = scalar(groups, 'case', key, '')

                try:
                    result = subprocess.run(
                        ['bash', str(selector), '--path', value],
                        capture_output=True,
                        text=True,
                        check=False
                    )
                except OSError as exc:
                    r.fail('CONFIG', 'ENVIRONMENT',
                        f'Cannot execute environment selector: {exc}')
                    continue

                if result.returncode != 0 or not result.stdout.strip():
                    r.fail('CONFIG', 'ENVIRONMENT',
                        f'&case / {key}: unknown or unresolved environment {value!r}. '
                        f'Check select_env.sh. {result.stderr.strip()}')
                else:
                    r.ok('CONFIG', 'ENVIRONMENT',
                        f'{key} = {value}')

        wrf_version = scalar(groups, 'case', 'wrf_version', '')
        if not wrf_version:
            r.fail('CONFIG', 'REQUIRED_PARAMETER', '&case requires wrf_version for version-aware WRF validation')
        elif re.fullmatch(r'v?\d+\.\d+(?:\.\d+)?', wrf_version, re.IGNORECASE) is None:
            r.fail('CONFIG', 'WRF_VERSION',
                   f'&case / wrf_version: {wrf_version!r} must look like 4.7.1 or 4.3.3')
        else:
            r.ok('CONFIG', 'WRF_VERSION', f'wrf_version = {wrf_version}')

        wps_version = scalar(groups, 'case', 'wps_version', '')
        if not wps_version:
            r.fail('CONFIG', 'REQUIRED_PARAMETER', '&case requires wps_version for version-aware WPS validation')
        elif re.fullmatch(r'v?\d+\.\d+(?:\.\d+)?', wps_version, re.IGNORECASE) is None:
            r.fail('CONFIG', 'WPS_VERSION',
                   f'&case / wps_version: {wps_version!r} must look like 4.7.0 or 4.2')
        else:
            r.ok('CONFIG', 'WPS_VERSION', f'wps_version = {wps_version}')
    else:
        wrf_version = ''
        wps_version = ''

    # Workflow logical values.
    workflow_keys = ('run_geogrid', 'run_ungrib', 'run_mod_levs', 'run_metgrid', 'run_real', 'run_wrf',
                     'dry_run', 'monitor_wrf', 'follow_stages', 'validate_reuse',
                     'prevent_duplicate_jobs', 'quarantine_failed_outputs',
                     'archive_previous_outputs')
    for key in workflow_keys:
        if raw(groups, 'workflow', key) is not None:
            try:
                logical(groups, 'workflow', key)
                r.ok('WORKFLOW', 'LOGICAL', f"{key} = {raw(groups, 'workflow', key)}")
            except ValueError as exc:
                r.fail('WORKFLOW', 'LOGICAL', str(exc))

    try:
        run_geogrid = logical(groups, 'workflow', 'run_geogrid', True)
        run_ungrib = logical(groups, 'workflow', 'run_ungrib', True)
        run_mod_levs = logical(groups, 'workflow', 'run_mod_levs', False)
        run_metgrid = logical(groups, 'workflow', 'run_metgrid', True)
        run_real = logical(groups, 'workflow', 'run_real', True)
        run_wrf = logical(groups, 'workflow', 'run_wrf', True)
    except ValueError:
        run_geogrid = run_ungrib = run_metgrid = run_real = run_wrf = True
        run_mod_levs = False

    # mod_levs is a separate, optional stage operating on WPS intermediate files.
    # Using a source ID (not the filesystem prefix) avoids ambiguity when ERA5
    # sources are configured with custom prefixes.
    if run_mod_levs:
        declared_sources = forcing_sources(groups)
        selected = mod_levs_sources(groups)
        if not selected:
            r.fail('MOD_LEVS', 'SOURCES',
                   'run_mod_levs=.true. requires &workflow / mod_levs_sources (e.g. PL).')
        if len(set(selected)) != len(selected):
            r.fail('MOD_LEVS', 'DUPLICATE_SOURCE', 'mod_levs_sources contains repeated source IDs')
        for source in selected:
            if source not in declared_sources:
                r.fail('MOD_LEVS', 'SOURCE_ID',
                       f'{source!r} is not in &forcing / sources: {declared_sources}')
        pressure_values = vals(groups, 'wps_mod_levs', 'press_pa')
        if not pressure_values:
            r.fail('MOD_LEVS', 'PRESS_PA',
                   'run_mod_levs=.true. requires &wps_mod_levs / press_pa.')
        elif len({v.strip() for v in pressure_values}) != len(pressure_values):
            r.fail('MOD_LEVS', 'DUPLICATE_PRESSURE', 'press_pa contains duplicate levels')
        else:
            r.ok('MOD_LEVS', 'PRESS_PA', f'{len(pressure_values)} requested level IDs')
        if not run_metgrid:
            r.fail('MOD_LEVS', 'STAGE_CHAIN',
                   'run_mod_levs=.true. requires run_metgrid=.true. to consume the processed inputs.')
        all_prefixes = [scalar(groups, source_group(s), 'prefix') for s in declared_sources]
        modified = [f'{scalar(groups, source_group(s), "prefix")}_MOD'
                    for s in selected if s in declared_sources]
        if any(not re.fullmatch(r'[A-Za-z0-9_.-]+', pre or '') for pre in all_prefixes):
            r.fail('MOD_LEVS', 'PREFIX', 'All forcing prefixes must be filename-safe')
        if len(set(all_prefixes + modified)) != len(all_prefixes + modified):
            r.fail('MOD_LEVS', 'PREFIX_COLLISION',
                   'Derived *_MOD prefixes must not collide with original or other modified prefixes.')
        n_tasks = scalar(groups, 'slurm', 'mod_levs_ntasks', '1')
        if n_tasks != '1':
            r.fail('MOD_LEVS', 'SERIAL', 'mod_levs.exe is serial: set mod_levs_ntasks = 1.')
    elif raw(groups, 'workflow', 'mod_levs_sources') is not None:
        # Allow keeping a selected source in a reusable config when disabled.
        declared_sources = forcing_sources(groups)
        for source in mod_levs_sources(groups):
            if source not in declared_sources:
                r.fail('MOD_LEVS', 'SOURCE_ID',
                       f'{source!r} is not in &forcing / sources: {declared_sources}')

    # Safety/recovery behavior is explicit in the user config. These are workflow
    # controls, not scientific defaults, but requiring them avoids hidden behavior.
    for key in ('validate_reuse', 'prevent_duplicate_jobs',
                'quarantine_failed_outputs', 'archive_previous_outputs'):
        if raw(groups, 'workflow', key) is None:
            r.fail('WORKFLOW', 'REQUIRED_SAFETY_OPTION',
                   f"Missing &workflow / {key}. Set it explicitly to .true. or .false.")

    monitor_level = scalar(groups, 'workflow', 'monitor_level', 'timing')
    if monitor_level not in ('timing', 'full'):
        r.fail('WORKFLOW', 'MONITOR_LEVEL',
               f"monitor_level must be 'timing' or 'full'; found {monitor_level!r}")

    # Slurm shape checks. Catch impossible requests such as one node, 46 total
    # tasks, but only four tasks allowed on that node.
    for stage in ('geogrid', 'ungrib', 'metgrid', 'real', 'wrf'):
        n_raw = scalar(groups, 'slurm', f'{stage}_nodes', '')
        t_raw = scalar(groups, 'slurm', f'{stage}_ntasks', '')
        p_raw = scalar(groups, 'slurm', f'{stage}_ntasks_per_node', '')
        if n_raw and t_raw and p_raw:
            try:
                nodes = int(n_raw); ntasks = int(t_raw); ntpn = int(p_raw)
                if nodes < 1 or ntasks < 1 or ntpn < 1:
                    raise ValueError
                if nodes * ntpn < ntasks:
                    r.fail('SLURM', 'TASK_LAYOUT',
                           f"{stage}: nodes({nodes}) * ntasks_per_node({ntpn}) "
                           f"= {nodes*ntpn}, smaller than ntasks({ntasks}).")
                else:
                    r.ok('SLURM', 'TASK_LAYOUT',
                         f"{stage}: capacity {nodes*ntpn} task slot(s) for {ntasks} task(s)")
            except ValueError:
                r.fail('SLURM', 'TASK_LAYOUT',
                       f"{stage}: nodes/ntasks/ntasks_per_node must be positive integers")

    # Shared required values.
    required_shared = (
        'max_dom',
        'parent_id', 'parent_grid_ratio', 'i_parent_start', 'j_parent_start',
        'e_we', 'e_sn', 'dx', 'dy'
    )
    if 'shared' in groups:
        for key in required_shared:
            if raw(groups, 'shared', key) is None:
                r.fail('CONFIG', 'REQUIRED_PARAMETER',
                       f"Missing required shared parameter: {key}")

    max_dom = None
    try:
        max_dom = int(scalar(groups, 'shared', 'max_dom'))
        if max_dom < 1:
            raise ValueError
        r.ok('CONFIG', 'MAX_DOM', f"max_dom = {max_dom}")
    except Exception:
        r.fail('CONFIG', 'MAX_DOM', 'max_dom must be a positive integer')

    # Output-stream I/O field file names must refer to run-local simple files.
    # The source files are checked separately using the ORIGINAL editable .nml
    # location, since this validator may run against a temporary snapshot.
    for v in vals(groups, 'wrf_time_control', 'iofields_filename'):
        name = unquote(v)
        reserved = {'namelist.input', 'namelist.input.generated',
                    'real.exe', 'wrf.exe', 'ndown.exe', 'tc.exe',
                    '.iofields_inputs.sha256'}
        if (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', name)
                or '..' in name or name in reserved
                or name.startswith(('wrfout', 'wrfinput', 'wrfbdy', 'wrfrst', 'rsl.'))):
            r.fail('IOFIELDS', 'FILENAME',
                   f'&wrf_time_control / iofields_filename: unsafe name {name!r}; '
                   'specify a plain filename next to the editable case configuration.')

    # Validate all user-supplied native WPS/WRF variables from versioned CSV schemas.
    # Variables absent from case_config are not added and are not validated.
    validate_schema_groups(groups, r, max_dom, wrf_version, wps_version)

    # Strict per-domain shared arrays.
    if max_dom:
        for key in ('parent_id', 'parent_grid_ratio',
                    'i_parent_start', 'j_parent_start', 'e_we', 'e_sn'):
            count = len(vals(groups, 'shared', key))
            if count != max_dom:
                r.fail('CONFIG', 'DOMAIN_COUNT',
                       f"&shared / {key}: expected {max_dom} value(s), found {count}.\n"
                       f"value = {raw(groups, 'shared', key, '<missing>')}")
            else:
                r.ok('CONFIG', 'DOMAIN_COUNT', f"&shared / {key}: {count} value(s)")

        # Workflow-owned time windows; do not allow native groups to override them.
        try:
            validate_time_windows(groups)
            r.ok('CONFIG', 'TIME_WINDOWS', 'WRF dates lie on the WPS timeline (UTC).')
        except (ValueError, TypeError, IndexError) as exc:
            r.fail('CONFIG', 'TIME_WINDOWS', str(exc))
        for key in ('start_date', 'end_date', 'interval_seconds'):
            if raw(groups, 'shared', key) is not None:
                r.fail('CONFIG', 'TIME_WINDOWS', f'Move &shared / {key} to &wps_time or &wrf_time.')

        # Nesting consistency. dx/dy are native single-entry variables in both
        # WPS and WRF; child spacing is derived from parent_grid_ratio. shared
        # parent_id follows the WPS convention (d01 parent_id=1); the WRF
        # generator converts d01 to 0.
        try:
            pids = [int(unquote(x)) for x in vals(groups, 'shared', 'parent_id')]
            ratios = [int(unquote(x)) for x in vals(groups, 'shared', 'parent_grid_ratio')]
            dx0 = float(scalar(groups, 'shared', 'dx'))
            dy0 = float(scalar(groups, 'shared', 'dy'))
            if len(pids) == len(ratios) == max_dom:
                if pids[0] != 1:
                    r.fail('CONFIG', 'PARENT_ID',
                           'For &shared use WPS convention: d01 parent_id must be 1. '
                           'The WRF generator converts d01 to parent_id=0 automatically.')
                else:
                    r.ok('CONFIG', 'PARENT_ID',
                         'd01 parent_id=1 (WRF output will derive d01 parent_id=0)')
                if ratios[0] != 1:
                    r.fail('CONFIG', 'NESTING', 'd01 parent_grid_ratio must be 1')

                derived_dx = [dx0] + [None] * (max_dom - 1)
                derived_dy = [dy0] + [None] * (max_dom - 1)
                for i in range(1, max_dom):
                    domain = i + 1
                    pid = pids[i]
                    if not (1 <= pid < domain):
                        r.fail('CONFIG', 'PARENT_ID',
                               f"d{domain:02d}: parent_id={pid} must refer to an earlier domain")
                        continue
                    ratio = ratios[i]
                    if ratio <= 1:
                        r.fail('CONFIG', 'NESTING',
                               f"d{domain:02d}: parent_grid_ratio must be > 1")
                        continue
                    p = pid - 1
                    if derived_dx[p] is None or derived_dy[p] is None:
                        continue
                    derived_dx[i] = derived_dx[p] / ratio
                    derived_dy[i] = derived_dy[p] / ratio
                    r.ok('CONFIG', 'GRID_SPACING',
                         f"d{domain:02d}: derived dx={derived_dx[i]:g} m, dy={derived_dy[i]:g} m "
                         f"from d{pid:02d} / {ratio}")
        except (ValueError, TypeError) as exc:
            r.fail('CONFIG', 'NESTING', f"Could not parse nesting numbers: {exc}")

    # WPS geogrid required fields when geogrid is enabled.
    if run_geogrid:
        if 'wps_geogrid' not in groups:
            r.fail('GEOGRID', 'CONFIG', 'run_geogrid=.true. requires &wps_geogrid')
        else:
            for key in ('geog_data_res', 'map_proj', 'ref_lat', 'ref_lon',
                        'truelat1', 'truelat2', 'stand_lon'):
                if raw(groups, 'wps_geogrid', key) is None:
                    r.fail('GEOGRID', 'CONFIG', f"Missing &wps_geogrid parameter: {key}")

    # Derived/reserved keys must not be manually duplicated.
    reserved = {
        'wps_share': ('max_dom', 'start_date', 'end_date', 'interval_seconds', 'start_year', 'start_month', 'start_day', 'start_hour', 'start_minute', 'start_second', 'end_year', 'end_month', 'end_day', 'end_hour', 'end_minute', 'end_second'),
        'wps_ungrib': ('prefix',),
        'wps_metgrid': ('fg_name',),
        'wrf_time_control': ('run_days', 'run_hours', 'run_minutes', 'run_seconds',
                             'start_year', 'start_month', 'start_day', 'start_hour',
                             'start_minute', 'start_second', 'end_year', 'end_month',
                             'end_day', 'end_hour', 'end_minute', 'end_second',
                             'interval_seconds'),
        'wrf_domains': ('max_dom', 'e_we', 'e_sn', 'dx', 'dy', 'parent_id',
                        'parent_grid_ratio', 'i_parent_start', 'j_parent_start',
                        'num_metgrid_levels', 'num_metgrid_soil_levels'),
    }
    for section, keys in reserved.items():
        for key in keys:
            if raw(groups, section, key) is not None:
                r.fail('CONFIG', 'DUPLICATE_SOURCE_OF_TRUTH',
                       f"Do not set &{section} / {key} directly; it is derived from "
                       f"&shared, &forcing, dates, or met_em metadata.")

    # Forcing streams.
    if run_ungrib:
        if 'forcing' not in groups:
            r.fail('FORCING', 'CONFIG', 'run_ungrib=.true. requires &forcing')
        else:
            source_values = [unquote(x) for x in vals(groups, 'forcing', 'sources')]
            if not source_values:
                r.fail('FORCING', 'SOURCES', '&forcing requires sources')
            else:
                r.ok('FORCING', 'SOURCES', 'Declared: ' + ', '.join(source_values))
                common_dir = scalar(groups, 'forcing', 'forcing_dir')
                prefixes = OrderedDict()
                for source in source_values:
                    sec = f"forcing_{source}".lower()
                    if sec not in groups:
                        r.fail('FORCING', 'SOURCE_SECTION',
                               f"Source {source!r} requires section &forcing_{source}")
                        continue
                    for key in ('prefix', 'file_pattern', 'vtable'):
                        if raw(groups, sec, key) is None:
                            r.fail('FORCING', 'SOURCE_CONFIG',
                                   f"&forcing_{source} requires {key}")
                    if not scalar(groups, sec, 'forcing_dir') and not common_dir:
                        r.fail('FORCING', 'SOURCE_CONFIG',
                               f"&forcing_{source} needs forcing_dir, or set it once in &forcing")
                    prefix = scalar(groups, sec, 'prefix')
                    if prefix:
                        if prefix in prefixes:
                            r.fail('FORCING', 'PREFIX_UNIQUE',
                                   f"Duplicate prefix {prefix!r} in {prefixes[prefix]} and {source}")
                        else:
                            prefixes[prefix] = source
                            r.ok('FORCING', 'PREFIX_UNIQUE', f"{source}: prefix={prefix!r}")
                if len(prefixes) == len(source_values):
                    r.ok('FORCING', 'DERIVED_FG_NAME',
                         'fg_name = ' + ', '.join(quote_fortran(x) for x in prefixes))

    # WRF config presence.
    if run_real or run_wrf:
        for section in ('wrf_time_control', 'wrf_domains', 'wrf_physics',
                        'wrf_dynamics', 'wrf_bdy_control'):
            if section not in groups:
                r.fail('WRF', 'CONFIG', f"WRF stage requires &{section}")
        if 'wrf_domains' in groups:
            for key in ('time_step', 'e_vert', 'p_top_requested', 'parent_time_step_ratio'):
                if raw(groups, 'wrf_domains', key) is None:
                    r.fail('WRF', 'CONFIG', f"Missing &wrf_domains parameter: {key}")
        if 'wrf_physics' in groups:
            physics_suite = raw(groups, 'wrf_physics', 'physics_suite')
            explicit_core = all(raw(groups, 'wrf_physics', k) is not None for k in (
                'mp_physics', 'ra_lw_physics', 'ra_sw_physics', 'sf_sfclay_physics',
                'sf_surface_physics', 'bl_pbl_physics', 'cu_physics'))
            if physics_suite is None and not explicit_core:
                r.fail('WRF', 'PHYSICS',
                       'Provide physics_suite or explicitly provide the core physics schemes '
                       '(mp, LW/SW radiation, surface layer, land surface, PBL, cumulus).')

    # Dry-run state.
    try:
        if logical(groups, 'workflow', 'dry_run', False):
            r.ok('WORKFLOW', 'DRY_RUN', 'dry_run = .true.; no jobs will be submitted')
    except ValueError:
        pass

    print()
    print('=' * 72)
    print('VALIDATION SUMMARY')
    print('=' * 72)
    print(f"Successful checks : {r.ok_count}")
    print(f"Warnings          : {len(r.warnings)}")
    print(f"Errors            : {len(r.errors)}")
    if r.errors:
        print('\nRESULT: FAILED')
        print('No WPS/WRF stage should be submitted.')
        print('\nFailed checks:')
        for stage, step, msg in r.errors:
            print(f"  - {stage} / {step}: {msg.splitlines()[0]}")
        print('=' * 72)
        return 1
    print('\nRESULT: CONFIGURATION VALID')
    print('=' * 72)
    return 0


# -----------------------------------------------------------------------------
# Generation
# -----------------------------------------------------------------------------

def ordered_from_section(groups, section):
    return OrderedDict(groups.get(section, OrderedDict()))


def build_wps_share(groups, include_io_geogrid=False):
    out = OrderedDict()
    out['wrf_core'] = raw(groups, 'wps_share', 'wrf_core', "'ARW'")
    out['max_dom'] = raw(groups, 'shared', 'max_dom')
    starts, ends = time_window(groups, 'wps')
    out['start_date'] = ', '.join(quote_fortran(x.strftime(TIME_FORMAT)) for x in starts)
    out['end_date'] = ', '.join(quote_fortran(x.strftime(TIME_FORMAT)) for x in ends)
    out['interval_seconds'] = raw(groups, 'wps_time', 'interval_seconds')
    for key, value in groups.get('wps_share', {}).items():
        out[key] = value
    return out


def build_geogrid(groups, wps_geog_dir, wps_dir):
    out = OrderedDict()
    for key in ('parent_id', 'parent_grid_ratio', 'i_parent_start', 'j_parent_start',
                'e_we', 'e_sn'):
        out[key] = raw(groups, 'shared', key)
    # WPS takes parent-domain dx/dy; nested spacing follows parent_grid_ratio.
    out['dx'] = vals(groups, 'shared', 'dx')[0]
    out['dy'] = vals(groups, 'shared', 'dy')[0]
    for key, value in groups.get('wps_geogrid', {}).items():
        out[key] = value
    out['geog_data_path'] = "'./WPS_GEOG'"
    out['opt_geogrid_tbl_path'] = quote_fortran(str(Path(wps_dir) / 'geogrid'))
    return out


def forcing_sources(groups):
    return [unquote(x) for x in vals(groups, 'forcing', 'sources')]


def source_group(source: str) -> str:
    return f"forcing_{source}".lower()


def build_ungrib(groups, source):
    out = ordered_from_section(groups, 'wps_ungrib')
    prefix = scalar(groups, source_group(source), 'prefix')
    out['prefix'] = quote_fortran(prefix)
    return out


def mod_levs_sources(groups):
    return [unquote(x) for x in vals(groups, 'workflow', 'mod_levs_sources')]


def metgrid_prefix_for_source(groups, source):
    prefix = scalar(groups, source_group(source), 'prefix')
    if logical(groups, 'workflow', 'run_mod_levs', False) and source in mod_levs_sources(groups):
        return prefix + '_MOD'
    return prefix


def write_wps_mod_levs(groups, output):
    write_wps_namelist(groups, output, [
        ('share', build_wps_share(groups)),
        ('mod_levs', ordered_from_section(groups, 'wps_mod_levs')),
    ])


def build_metgrid(groups, wps_dir):
    out = OrderedDict()
    prefixes = [metgrid_prefix_for_source(groups, s) for s in forcing_sources(groups)]
    out['fg_name'] = ', '.join(quote_fortran(x) for x in prefixes)
    for key, value in groups.get('wps_metgrid', {}).items():
        out[key] = value
    out['opt_metgrid_tbl_path'] = quote_fortran(str(Path(wps_dir) / 'metgrid'))
    return out


def write_wps_namelist(groups, output, standard_sections):
    """Write WPS groups with the same dynamic prefix mapping as WRF.

    Stage-specific standard groups retain their derived values (forcing prefixes,
    paths, and shared geometry). Every other validated ``&wps_*`` group is
    preserved without hard-coding section names in the renderer. Merely writing
    ``&mod_levs`` does not execute the optional ``mod_levs.exe`` utility.
    """
    sections = list(standard_sections)
    present = {name for name, _ in sections}
    for name, assignments in groups.items():
        if name.startswith('wps_') and name != 'wps_time':
            native = name[len('wps_'):]
            if native not in present:
                sections.append((native, OrderedDict(assignments)))
                present.add(native)
    Path(output).write_text(
        '\n\n'.join(render_group(name, values) for name, values in sections) + '\n'
    )


def write_wps_geogrid(groups, output, wps_geog_dir, wps_dir):
    write_wps_namelist(groups, output, [
        ('share', build_wps_share(groups)),
        ('geogrid', build_geogrid(groups, wps_geog_dir, wps_dir)),
    ])


def write_wps_ungrib(groups, source, output):
    write_wps_namelist(groups, output, [
        ('share', build_wps_share(groups)),
        ('ungrib', build_ungrib(groups, source)),
    ])


def write_wps_metgrid(groups, output, wps_dir, wps_geog_dir=None):
    sections = [('share', build_wps_share(groups))]
    if wps_geog_dir is not None:
        sections.append(('geogrid', build_geogrid(groups, wps_geog_dir, wps_dir)))
    sections.append(('metgrid', build_metgrid(groups, wps_dir)))
    write_wps_namelist(groups, output, sections)


def read_met_em_dimensions(path):
    proc = subprocess.run(['ncdump', '-h', str(path)], text=True, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ncdump failed for {path}: {proc.stderr.strip()}")
    header = proc.stdout
    m1 = re.search(r'\bnum_metgrid_levels\s*=\s*(\d+)\s*;', header)
    m2 = re.search(r'\bnum_st_layers\s*=\s*(\d+)\s*;', header)
    if not m1 or not m2:
        raise RuntimeError('Could not find num_metgrid_levels and num_st_layers in met_em header')
    return int(m1.group(1)), int(m2.group(1))


def repeat_value(value, n):
    return ', '.join([str(value)] * n)


def derive_wrf_time(groups):
    max_dom = int(scalar(groups, 'shared', 'max_dom'))
    starts, ends = time_window(groups, 'wrf')
    delta = ends[0] - starts[0]
    total = int(delta.total_seconds())
    run_days, rem = divmod(total, 86400)
    run_hours, rem = divmod(rem, 3600)
    run_minutes, run_seconds = divmod(rem, 60)

    out = OrderedDict()
    out['run_days'] = str(run_days)
    out['run_hours'] = str(run_hours)
    out['run_minutes'] = str(run_minutes)
    out['run_seconds'] = str(run_seconds)
    mapping = (
        ('start_year', lambda d: d.year), ('start_month', lambda d: d.month),
        ('start_day', lambda d: d.day), ('start_hour', lambda d: d.hour),
        ('start_minute', lambda d: d.minute), ('start_second', lambda d: d.second),
        ('end_year', lambda d: d.year), ('end_month', lambda d: d.month),
        ('end_day', lambda d: d.day), ('end_hour', lambda d: d.hour),
        ('end_minute', lambda d: d.minute), ('end_second', lambda d: d.second),
    )
    for key, getter in mapping:
        dates = starts if key.startswith('start_') else ends
        out[key] = ', '.join(f"{getter(d):02d}" if 'year' not in key else str(getter(d)) for d in dates)
    out['interval_seconds'] = raw(groups, 'wps_time', 'interval_seconds')
    return out


def derive_wrf_domains(groups, met_em):
    out = OrderedDict()
    max_dom = int(scalar(groups, 'shared', 'max_dom'))
    nlev, nsoil = read_met_em_dimensions(met_em)
    out['max_dom'] = raw(groups, 'shared', 'max_dom')
    for key in ('e_we', 'e_sn'):
        out[key] = raw(groups, 'shared', key)
    # WRF parent_id uses 0 for d01, while shared config follows WPS convention (1).
    pids = [unquote(x) for x in vals(groups, 'shared', 'parent_id')]
    pids[0] = '0'
    out['parent_id'] = ', '.join(pids)
    for key in ('i_parent_start', 'j_parent_start', 'parent_grid_ratio', 'dx', 'dy'):
        out[key] = raw(groups, 'shared', key)
    out['num_metgrid_levels'] = str(nlev)
    out['num_metgrid_soil_levels'] = str(nsoil)
    for key, value in groups.get('wrf_domains', {}).items():
        out[key] = value
    return out, nlev, nsoil


def write_wrf(groups, met_em, output):
    sections: list[tuple[str, OrderedDict[str, str]]] = []

    tc = derive_wrf_time(groups)
    for key, value in groups.get('wrf_time_control', {}).items():
        tc[key] = value
    sections.append(('time_control', tc))

    domains, nlev, nsoil = derive_wrf_domains(groups, met_em)
    sections.append(('domains', domains))

    # Any wrf_* group maps directly to the native WRF group name, except groups
    # already handled above.
    handled = {'wrf_time_control', 'wrf_domains', 'wrf_time'}
    for section, assignments in groups.items():
        if section.startswith('wrf_') and section not in handled:
            native = section[len('wrf_'):]
            sections.append((native, OrderedDict(assignments)))

    text = '\n\n'.join(render_group(name, assignments) for name, assignments in sections) + '\n'
    Path(output).write_text(text)
    return nlev, nsoil




# -----------------------------------------------------------------------------
# Stage fingerprints and expected forcing times
# -----------------------------------------------------------------------------

def _selected_section(groups, section, keys=None):
    src = groups.get(section, OrderedDict())
    if keys is None:
        return OrderedDict((k, src[k]) for k in src)
    return OrderedDict((k, src[k]) for k in keys if k in src)


def stage_fingerprint_payload(groups, stage):
    """Return the configuration subset that materially defines a stage.

    Slurm resource settings and workflow run/skip switches are intentionally
    excluded: changing queue resources does not invalidate scientific outputs.
    """
    stage = stage.lower()
    shared_geo_keys = (
        'max_dom', 'parent_id', 'parent_grid_ratio', 'i_parent_start',
        'j_parent_start', 'e_we', 'e_sn', 'dx', 'dy'
    )

    payload = OrderedDict()
    if stage in ('geogrid', 'ungrib', 'mod_levs', 'metgrid', 'real', 'wrf'):
        payload['wps_identity'] = OrderedDict((
            ('wps_version', scalar(groups, 'case', 'wps_version', '')),
        ))

    if stage in ('geogrid', 'metgrid', 'real', 'wrf'):
        payload['shared_geometry'] = _selected_section(groups, 'shared', shared_geo_keys)
        payload['wps_share'] = _selected_section(groups, 'wps_share')
        payload['wps_geogrid'] = _selected_section(groups, 'wps_geogrid')

    if stage in ('ungrib', 'mod_levs', 'metgrid', 'real', 'wrf'):
        starts, ends = time_window(groups, 'wps')
        payload['wps_time'] = OrderedDict((('start_date', starts[0].strftime(TIME_FORMAT)), ('end_date', ends[0].strftime(TIME_FORMAT)), ('interval_seconds', int(scalar(groups, 'wps_time', 'interval_seconds')))))
        payload['forcing'] = _selected_section(groups, 'forcing')
        for source in forcing_sources(groups):
            sec = source_group(source)
            payload[sec] = _selected_section(groups, sec)
        payload['wps_ungrib'] = _selected_section(groups, 'wps_ungrib')

    if stage in ('mod_levs', 'metgrid', 'real', 'wrf'):
        # The enable flag itself changes the stream consumed by METGRID.
        # Keep the pre-existing disabled fingerprints unchanged for compatibility.
        if stage == 'mod_levs' or logical(groups, 'workflow', 'run_mod_levs', False):
            payload['mod_levs_controls'] = OrderedDict((
                ('run_mod_levs', logical(groups, 'workflow', 'run_mod_levs', False)),
                ('mod_levs_sources', mod_levs_sources(groups)),
            ))
        if stage == 'mod_levs':
            payload['wps_mod_levs'] = _selected_section(groups, 'wps_mod_levs')

    if stage in ('metgrid', 'real', 'wrf'):
        payload['wps_metgrid'] = _selected_section(groups, 'wps_metgrid')

    if stage in ('real', 'wrf'):
        payload['run_identity'] = OrderedDict((
            ('case_name', scalar(groups, 'case', 'case_name', '')),
            ('run_name', scalar(groups, 'case', 'run_name', '')),
            ('wrf_version', scalar(groups, 'case', 'wrf_version', '')),
        ))
        # Conservative by design: any WRF namelist change invalidates a reused
        # REAL result. This may rerun REAL more often, but never silently reuses
        # initial/boundary files after a materially different WRF configuration.
        for section, assignments in groups.items():
            if section.startswith('wrf_'):
                payload[section] = OrderedDict(assignments)
        # Hash staged runtime input content so changing remove_vars.txt (even
        # without changing its name) invalidates existing REAL/WRF records.
        # Controller uses editable source for preflight, staged copy thereafter.
        input_dir = os.environ.get('IOFIELDS_INPUT_DIR')
        if input_dir and vals(groups, 'wrf_time_control', 'iofields_filename'):
            fingerprints = OrderedDict()
            for value in vals(groups, 'wrf_time_control', 'iofields_filename'):
                filename = unquote(value)
                if filename in fingerprints:
                    continue
                path = Path(input_dir) / filename
                if not path.is_file() or path.is_symlink() or not path.stat().st_size:
                    raise ValueError(f'Cannot fingerprint iofields file: {path}')
                sha = hashlib.sha256()
                with path.open('rb') as src:
                    for block in iter(lambda: src.read(1024 * 1024), b''):
                        sha.update(block)
                fingerprints[filename] = sha.hexdigest()
            payload['iofields_sha256'] = fingerprints

    # Retain extra WPS groups in provenance fingerprints for downstream stages.
    # The pressure selector does not affect raw UNGRIB or GEOGRID outputs.
    if stage in ('mod_levs', 'metgrid', 'real', 'wrf'):
        standard_wps = {'wps_share', 'wps_geogrid', 'wps_ungrib', 'wps_metgrid', 'wps_time'}
        for section, assignments in groups.items():
            if section.startswith('wps_') and section not in standard_wps:
                payload[section] = OrderedDict(assignments)

    if stage not in ('geogrid', 'ungrib', 'mod_levs', 'metgrid', 'real', 'wrf'):
        raise ValueError(f'Unknown stage for fingerprint: {stage}')
    return payload


def stage_fingerprint_data(groups, stage):
    payload = stage_fingerprint_payload(groups, stage)
    return json.dumps(payload, indent=2, sort_keys=False) + '\n'


def stage_fingerprint(groups, stage):
    data = json.dumps(stage_fingerprint_payload(groups, stage),
                      sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(data).hexdigest()


TIME_FORMAT = '%Y-%m-%d_%H:%M:%S'


def time_window(groups, kind):
    n = int(scalar(groups, 'shared', 'max_dom'))
    if n < 1:
        raise ValueError('max_dom must be positive')
    result = []
    for key in ('start_date', 'end_date'):
        dates = [unquote(x) for x in vals(groups, kind + '_time', key)]
        if len(dates) == 1:
            dates *= n
        if len(dates) != n:
            raise ValueError(f'&{kind}_time / {key}: supply one date or {n} dates')
        parsed = [datetime.strptime(x, TIME_FORMAT) for x in dates]
        if any(d.strftime(TIME_FORMAT) != x for d, x in zip(parsed, dates)):
            raise ValueError(f'&{kind}_time / {key}: use YYYY-MM-DD_HH:MM:SS')
        result.append(parsed)
    return result


def validate_time_windows(groups):
    ws, we = time_window(groups, 'wps')
    rs, re_ = time_window(groups, 'wrf')
    interval = int(scalar(groups, 'wps_time', 'interval_seconds'))
    if len(vals(groups, 'wps_time', 'interval_seconds')) != 1 or interval <= 0 or interval % 3600:
        raise ValueError('WPS interval_seconds must be a positive whole-hour interval (intermediate file naming).')
    if len(set(ws)) != 1 or len(set(we)) != 1:
        raise ValueError('WPS must prepare one common timeline for all domains.')
    if we[0] < ws[0] or ws[0].minute or ws[0].second or (we[0]-ws[0]).total_seconds() % interval:
        raise ValueError('WPS dates must define a nonnegative, hourly aligned forcing timeline.')
    for i, (start, end) in enumerate(zip(rs, re_), 1):
        if not (ws[0] <= start <= end <= we[0]):
            raise ValueError(f'WRF d{i:02d} time window is outside WPS coverage or reversed.')
        if any((dt-ws[0]).total_seconds() % interval for dt in (start, end)):
            raise ValueError(f'WRF d{i:02d} start/end must fall on WPS forcing timestamps.')
        if not (rs[0] <= start <= end <= re_[0]):
            raise ValueError(f'WRF d{i:02d} time window must be inside d01.')
        if i > 1:
            parent = int(unquote(vals(groups, 'shared', 'parent_id')[i-1])) - 1
            if not (0 <= parent < i-1 and rs[parent] <= start <= end <= re_[parent]):
                raise ValueError(f'WRF d{i:02d} time window must be inside its parent.')


def expected_times(groups, kind='wps', domain=None):
    if kind not in ('wps', 'wrf'):
        raise ValueError('Timeline must be wps or wrf')
    validate_time_windows(groups)
    starts, ends = time_window(groups, kind)
    interval = int(scalar(groups, 'wps_time', 'interval_seconds'))
    if domain is None:
        start, end = min(starts), max(ends)
    else:
        if not 1 <= domain <= len(starts):
            raise ValueError('Invalid domain number')
        start, end = starts[domain-1], ends[domain-1]
    return [start + timedelta(seconds=i*interval)
            for i in range(int((end-start).total_seconds())//interval + 1)]


def forcing_files(groups, source):
    """Resolve calendar templates or literal/glob patterns; no shell expansion."""
    if source not in forcing_sources(groups):
        raise ValueError(f'Unknown forcing source: {source}')
    sec = source_group(source)
    directory = scalar(groups, sec, 'forcing_dir', scalar(groups, 'forcing', 'forcing_dir', ''))
    pattern = scalar(groups, sec, 'file_pattern', '')
    if not directory or not pattern:
        raise ValueError(f'{source}: forcing_dir and file_pattern are required')
    if not Path(directory).is_absolute() or Path(pattern).is_absolute():
        raise ValueError(f'{source}: use an absolute forcing_dir and a relative file_pattern')
    full = str(Path(directory) / pattern)
    tokens = set(re.findall(r'\{([^{}]+)\}', full))
    if tokens - {'YYYY', 'MM', 'DD'} or re.search(r'[{}]', re.sub(r'\{(?:YYYY|MM|DD)\}', '', full)):
        raise ValueError(f'{source}: unsupported date template: {full}')
    if tokens:
        starts, ends = time_window(groups, 'wps')
        validate_time_windows(groups)
        day = min(starts).date(); last = max(ends).date()
        patterns = []
        while day <= last:
            rendered = full.replace('{YYYY}', f'{day.year:04d}').replace('{MM}', f'{day.month:02d}').replace('{DD}', f'{day.day:02d}')
            if not patterns or patterns[-1] != rendered:
                patterns.append(rendered)
            day += timedelta(days=1)
    else:
        patterns = [full]
    files = set()
    for pat in dict.fromkeys(patterns):
        matches = [Path(x) for x in glob.glob(pat) if Path(x).is_file() and Path(x).stat().st_size > 0]
        if not matches:
            raise ValueError(f'{source}: no nonempty forcing file matches {pat}')
        files.update(str(x.absolute()) for x in matches)
    return sorted(files)

# -----------------------------------------------------------------------------
# CLI
# -----------------------------------------------------------------------------

def usage():
    print(__doc__.strip())


def main(argv):
    if len(argv) < 3:
        usage(); return 2
    cmd, config = argv[1], argv[2]
    try:
        groups = parse_config(config)
    except Exception as exc:
        print(f"CONFIG PARSE ERROR: {exc}", file=sys.stderr)
        return 1

    try:
        if cmd == 'validate':
            return validate(groups, config)
        if cmd == 'get':
            if len(argv) < 5:
                return 2
            default = argv[5] if len(argv) > 5 else ''
            value = scalar(groups, argv[3], argv[4], default)
            print(value if value is not None else '')
            return 0
        if cmd == 'raw':
            if len(argv) < 5:
                return 2
            print(raw(groups, argv[3], argv[4], '') or '')
            return 0
        if cmd == 'list':
            if len(argv) < 5:
                return 2
            for v in vals(groups, argv[3], argv[4]):
                print(unquote(v))
            return 0
        if cmd == 'sources':
            for s in forcing_sources(groups):
                print(s)
            return 0
        if cmd == 'generate-geogrid':
            if len(argv) != 6:
                return 2
            write_wps_geogrid(groups, argv[3], argv[4], argv[5])
            return 0
        if cmd == 'generate-ungrib':
            if len(argv) != 5:
                return 2
            write_wps_ungrib(groups, argv[3], argv[4])
            return 0
        if cmd == 'generate-mod-levs':
            if len(argv) != 4:
                return 2
            write_wps_mod_levs(groups, argv[3])
            return 0
        if cmd == 'generate-metgrid':
            if len(argv) not in (5, 6):
                return 2
            geog = argv[5] if len(argv) == 6 else None
            write_wps_metgrid(groups, argv[3], argv[4], geog)
            return 0
        if cmd == 'generate-wrf':
            if len(argv) != 5:
                return 2
            nlev, nsoil = write_wrf(groups, argv[3], argv[4])
            print(f"num_metgrid_levels={nlev}")
            print(f"num_metgrid_soil_levels={nsoil}")
            return 0
        if cmd == 'fingerprint':
            if len(argv) != 4:
                return 2
            print(stage_fingerprint(groups, argv[3]))
            return 0
        if cmd == 'fingerprint-data':
            if len(argv) != 4:
                return 2
            print(stage_fingerprint_data(groups, argv[3]), end='')
            return 0
        if cmd == 'forcing-files':
            if len(argv) != 4:
                return 2
            for path in forcing_files(groups, argv[3]):
                print(path)
            return 0
        if cmd == 'expected-count':
            print(len(expected_times(groups, argv[3] if len(argv)>3 else 'wps', int(argv[4]) if len(argv)>4 else None)))
            return 0
        if cmd == 'expected-times':
            for dt in expected_times(groups, argv[3] if len(argv)>3 else 'wps', int(argv[4]) if len(argv)>4 else None):
                print(dt.strftime('%Y-%m-%d_%H:%M:%S'))
            return 0
        if cmd == 'plan':
            print(f"case_name={scalar(groups, 'case', 'case_name', '')}")
            print(f"run_name={scalar(groups, 'case', 'run_name', '')}")
            print(f"dry_run={scalar(groups, 'workflow', 'dry_run', '.false.')}")
            for key in ('run_geogrid', 'run_ungrib', 'run_mod_levs', 'run_metgrid', 'run_real', 'run_wrf',
                        'monitor_wrf', 'monitor_level'):
                print(f"{key}={scalar(groups, 'workflow', key, '')}")
            print('sources=' + ','.join(forcing_sources(groups)))
            return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    usage(); return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
