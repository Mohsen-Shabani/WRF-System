# WRF/WPS Case Workflow for CESGA FT3 — Initial Release v1.0.0

> **WRF-System Workflow**
> Developed and maintained by Mohsen Shabani  
> Contact: shabani.mohsen@outlook.com  
> Designed for the CESGA FinisTerrae III (FT3) HPC system, Galicia, Spain.  
> Copyright (c) 2026 Mohsen Shabani  
> License: MIT (`SPDX-License-Identifier: MIT`).


This repository contains the **first official release (v1.0.0)** of the WRF/WPS case workflow for CESGA FinisTerrae III (FT3), designed for WRF 4.7.1 and WPS 4.7.0. v1.0.0 is the baseline release and includes the complete workflow capability set documented below: namelist-style case configuration, schema-driven WRF/WPS validation, case/run separation, stage-aware execution, Slurm dependency management, output validation, reuse protection, provenance tracking, status records, recovery support, safe reruns, archiving/quarantine, dry-run inspection, and existing-output adoption.

## Version

This is the initial release, v1.0.0. The original Workflow software and documentation are released under the MIT License (see `LICENSE`). See `CITATION.cff` for citation metadata. WRF/WPS and CESGA environments are external prerequisites. Local regression checks do not constitute an end-to-end CESGA model validation.

## License and third-party material

Copyright (c) 2026 Mohsen Shabani. The MIT License applies to the original Workflow software and documentation for which the copyright holder has licensing rights. WRF, WPS, their installation files, ERA5 data, third-party libraries, and other external material retain their own terms and attribution requirements. Included research input data (such as turbine locations and power curves) and reference metadata are not assigned a new license by this notice; verify their provenance and redistribution permissions before public distribution. Existing third-party notices must be retained. Use `CITATION.cff` to cite the Workflow in scientific work.

Current baseline release:

```text
v1.0.0
```

Recommended Git tag:

```bash
git tag -a v1.0.0 -m "WRF/WPS workflow v1.0.0"
git push origin v1.0.0
```


## Independent WPS and WRF periods

Both time sections are workflow configuration, not native model namelist sections. Use UTC with `YYYY-MM-DD_HH:MM:SS`. The WPS interval is shared with REAL/WRF and must be a positive whole-hour interval (the WPS intermediate-file names use hours). A single start/end value is broadcast to all domains; an explicit list of `max_dom` dates is also accepted. All WPS domains use the same timeline; WRF nested windows must lie within their parent and within the WPS timeline. Each WRF endpoint must coincide with a WPS forcing timestamp.

```fortran
&wps_time
 start_date = '2025-01-01_00:00:00',
 end_date = '2025-02-01_00:00:00',
 interval_seconds = 3600,
/

&wrf_time
 start_date = '2025-01-01_00:00:00',
 end_date = '2025-01-11_00:00:00',
/
```

Keep `&shared` for domain geometry. WPS receives its own start/end arrays and interval; REAL/WRF receive the WRF start/end components, run duration and the common forcing interval. Neither `&wps_time` nor `&wrf_time` is passed as a native `&time` section. Do not duplicate these values in `&shared`, `&wps_share` or `&wrf_time_control`.

For the example above, a full-month WPS case contains 745 hourly timestamps per domain, including the first hour of February. REAL links only the 241 hourly files required for a ten-day simulation per domain. Keep the same `case_name`, WPS time, geometry, forcing, and WPS options; choose a different `run_name` for a new experiment. Use:

```fortran
&workflow
 run_geogrid = .false.,
 run_ungrib = .false.,
 run_mod_levs = .false.,
 run_metgrid = .false.,
 run_real = .true.,
 run_wrf = .true.,
 validate_reuse = .true.,
 ! Keep the other required workflow safety options in your full case.
/
```

The controller checks the successful METGRID record, its unchanged WPS fingerprint/software identity, and every required `met_em` file in the requested WRF subset. The WPS fingerprints do not depend on the WRF time or run name. REAL/WRF fingerprints do depend on them. The original forcing files are not accessed by this reuse preflight or dry-run. Forcing metadata must remain in the configuration so provenance can be matched. Changing the WPS preparation interval/period itself requires a compatible WPS case or rerunning the affected stages. A new WRF period requires REAL again unless compatible initial/boundary data already exist. No automatic WRF restart or table management is performed.

`examples/case_config_ERA5_2domain.nml` and `examples/case_config_ERA5_reuse_10days.nml` illustrate the same WPS case and two WRF experiments. The examples start in dry-run mode; first configure real directories and execute the full WPS case, then use the subset example. Draft-development artifacts with older fingerprints/time layouts are not automatically trusted as initial-release outputs; rerun WPS or use the documented adoption process only with verified, matching first-release provenance.

## Automatic forcing selection

File selection is based on the **WPS** window, including both endpoints. Use an absolute `forcing_dir` and a relative `file_pattern`. Date tokens are supported in either field. For daily ERA5 data:

```fortran
&forcing
 type = 'ERA5',
 forcing_dir = '/mnt/netapp1/RES_THOR_EE/ERA5_DATA/{YYYY}/',
 sources = 'PL', 'SFC',
/
&forcing_PL
 prefix = 'PL',
 file_pattern = 'ERA5_pl_{YYYY}-{MM}-{DD}.grib',
 vtable = 'Vtable.ERA-interim.pl',
/
&forcing_SFC
 prefix = 'SFC',
 file_pattern = 'ERA5_sf_{YYYY}-{MM}-{DD}.grib',
 vtable = 'Vtable.ERA-interim.pl',
/
```

| Pattern | Selection |
|---|---|
| `ERA5_pl_{YYYY}-{MM}-{DD}.grib` | Daily files |
| `ERA5_pl_{YYYY}-{MM}.grib` | Monthly files |
| `ERA5_pl_{YYYY}.grib` | Yearly files |
| `ERA5_pl_2025-01-??.grib` | Standard glob |
| `ERA5_pl_202[5-6]-??-??.grib` | Standard glob in the selected directory |
| `ERA5_pl_2025-01-01.grib` | Literal file |

Date templates expand using the calendar (including leap years, month/year changes), and repeated matches are deduplicated and sorted. Every rendered template must match at least one nonempty regular file. Literal/glob patterns without date tokens select existing matching files; they do not prove calendar coverage. A day-pattern for January ending at February 1 must include that endpoint's file. The resolver does not inspect GRIB messages; exact intermediate timestamps are checked after UNGRIB and again before METGRID. Use appropriate Vtables, file naming and data contents for each source (GFS globs remain supported). Shell brace expansion, comma-separated pattern lists and arbitrary regular expressions are not part of this interface. The controller checks files before submission when UNGRIB is enabled; dry-run and UNGRIB use the same resolver.

Inspect file selection and time counts without running the model:

```bash
python3 lib/config_tool.py forcing-files examples/case_config_ERA5_2domain.nml PL
python3 lib/config_tool.py expected-count examples/case_config_ERA5_reuse_10days.nml wps
python3 lib/config_tool.py expected-count examples/case_config_ERA5_reuse_10days.nml wrf
```

## Run manifest and provenance

Each actual launch creates a JSON manifest at `$WRF_CASE/logs/manifests/run_manifest_<UTC>_<PID>.json`. `$WRF_CASE/run_manifest.json` points to the latest launch. Previous manifests are retained. The immutable configuration text and SHA256, declared model versions, Git commits where available, environment file paths and hashes, time windows, case/run IDs, requested stage fingerprints and configurations, existing SUCCESS records for reused stages, job IDs, loaded modules, stage timestamps and outcomes are recorded. UNGRIB records the selected GRIB paths, sizes, modification times, and Vtable SHA256; its inventory is also saved in WPS status for later runs. GRIB contents are not hashed, and the manifest does not replace scientific validation or SUCCESS records. The actual stage status markers remain authoritative.

A lock and atomic JSON writes protect updates by the controller and batch jobs. `SUCCESS` means all enabled stages reported success, not merely that jobs were submitted. `REUSED` means a skipped required dependency passed the controller's checks; `UNVERIFIED_REUSE` indicates explicitly disabled reuse validation. `BLOCKED` indicates a failed upstream dependency, not necessarily a Slurm cancellation. For jobs cancelled before they start or killed without a shell trap, status may remain submitted/running if the controller is not monitoring; consult `squeue`, `sacct`, logs and stage records. Manifest updates that fail emit warnings rather than changing the scientific model result. Dry-run creates no launch manifest.

## Main design

The user edits one namelist-style workflow file, for example:

```text
cases/case_config_ERA5_Galicia_2domain_20250101_NoPrio.nml
```

The controller then manages:

```text
GEOGRID → UNGRIB → [MOD_LEVS optional] → METGRID → REAL → WRF
```

Enabled stages are submitted with Slurm `afterok` dependencies. A downstream stage can only start after the previous submitted stage exits successfully.

## Directory tree

```text
workflow/
├── case_config.nml
├── run_case.sh
├── dry_run.sh
├── validate_case_config.sh
├── adopt_existing_outputs.sh
├── select_env.sh
├── README.md
├── workflow_run_guide.md
├── WRF_WINDFARM_READ_LOGGING.md
├── RELEASE_NOTES.md
├── TREE.txt
│
├── lib/
│   ├── config_tool.py
│   ├── common.sh
│   ├── environment.sh
│   ├── turbine_inputs.py
│   ├── iofields_inputs.py
│   ├── windfarm_reports.py
│   ├── wrf_namelist_variables.csv
│   └── wps_namelist_variables.csv
│
├── steps/
│   ├── 01_geogrid.sbatch
│   ├── 02_ungrib.sbatch
│   ├── 02b_mod_levs.sbatch
│   ├── 03_metgrid.sbatch
│   ├── 04_real.sbatch
│   └── 05_wrf.sbatch
│
├── cases/
│   ├── WTFarmsGal_3D.nml
│   ├── case_config_ERA5_Galicia_2domain_20250101_NoPrio.nml
│   └── case_config_ERA5_Galicia_2domain_20250101_Prio.nml
│
├── tests/
│   ├── test_collision_policy.py
│   ├── test_time_forcing_manifest.py
│   ├── test_interpreter_permissions.py
│   ├── test_turbine_inputs.py
│   └── test_windfarm_reports.py
│
└── examples/
    ├── case_config_ERA5_2domain.nml
    ├── case_config_ERA5_reuse_10days.nml
    └── case_config_WRF_Solar.nml
```


## Automatic WRF I/O-field text files (initial v1.0.0 capability)

The workflow supports WRF's native `&time_control / iofields_filename` through
`&wrf_time_control` in the editable case `.nml`. For **two domains** sharing one
I/O specification file, use:

```fortran
&wrf_time_control
 iofields_filename = 'remove_vars.txt', 'remove_vars.txt',
/
```

Place `remove_vars.txt` **next to the editable case `.nml`**, not in WRF source
`main/`, installed `WRF/run/`, or next to the compiled `wrf.exe`:

```text
workflow/cases/MyExperiment/
  case_config.nml
  remove_vars.txt       # editable source

$WRF_RUN_ROOT/<case_name>/<case_name>_WRF_<run_name>/
  namelist.input
  remove_vars.txt       # independent checked copy (created by workflow)
  .iofields_inputs.sha256
```

On launch, the controller resolves the unique names from `iofields_filename`,
checks that every source file is nonempty and regular, and copies it to the
run-specific `WRF_CASE` directory before Slurm submission. When two domains
refer to the same file, only one physical copy is needed. The native
`iofields_filename` assignments are preserved in generated `namelist.input`.
The files are checked again before `real.exe` and `wrf.exe`. Invalid names,
missing files, checksum mismatches and unsafe paths stop execution with
explicit errors; dry-run checks availability but does not copy files.

The run-local copies are protected from runtime `WRF/run` symlink creation.
Modified files are staged atomically; prior copies and inventory are archived
under `$WRF_CASE/archive/iofields_inputs/` if
`archive_previous_outputs = .true.`. Unchanged reruns do not create new
archives. File contents are included in REAL/WRF stage fingerprints, so a
changed `remove_vars.txt` cannot accidentally satisfy old stage reuse records.
Only plain filenames (no directory separators or `..`) are accepted; keep
per-experiment files beside each experiment `.nml`.

Without `iofields_filename` the staging feature is completely inactive and
ordinary WRF defaults are unchanged. **Do not use this variable to list
output files**: `remove_vars.txt` itself must contain valid WRF I/O field
commands (e.g., `-:h:0:RAINC,RAINNC` for selected history fields).

## Run-specific turbine files (first v1.0.0 release)

The controller reads `&wrf_physics / windfarm_opt` from the **validated
launch configuration** (its temporary immutable snapshot). If the parameter is absent or zero on every domain,
there is no custom wind-file staging. If **any** domain has a nonzero
`windfarm_opt`, the controller discovers **all regular files whose names
start with `wind`** in the **same directory as that `.nml`**.

Example:

```text
workflow/cases/galicia_ctrl/
├── Galicia_WindTurbines_3domains.nml
├── windturbines.txt
├── windturbines-ll.txt         # optional; only if this WRF build uses it
├── windturbines-ij.txt         # optional; only if this WRF build uses it
├── wind-turbine-1.tbl
└── wind-turbine-3.tbl
```

If the model is enabled, each matching file is copied as an independent
regular file into `$WRF_CASE` **before Slurm submission**, with a SHA256
inventory stored in `$WRF_CASE/.wind_inputs.sha256`. The REAL/WRF stage's
runtime linking keeps independent files instead of replacing them with links.
Files **not supplied beside the case configuration** retain normal fallback
symbolic links from the selected `$WRF_DIR/run` where those files exist.
The fallback does **not** create missing files and does not guarantee that
WRF has all required turbine positions; choose the correct locations file
and turbine tables for the selected WRF source / `windfarm_ij` / scheme.

Rerunning the same `case_name + run_name` with identical sources keeps the
existing files without creating an archive. After **all jobs belonging to that
run** have finished, the same run can be submitted again with updated wind*
inputs. When `archive_previous_outputs = .true.` (the default), the controller
backs up the previous run-specific files and `.wind_inputs.sha256` under:

```text
$WRF_CASE/archive/wind_inputs/YYYYMMDDTHHMMSS_<unique-id>/
```

It then atomically replaces changed files, updates the inventory, and removes
old run-specific files no longer supplied beside the editable case config.
Unsupplied files revert to the normal `$WRF_DIR/run` symbolic-link fallback
(where available). Manually changed run-local copies and old untracked regular
wind* files are also archived before replacement/removal. The controller
checks for active Slurm jobs **before** these changes; a second submission
of an active case/run remains blocked even if a source file changed.

If `archive_previous_outputs = .false.`, previous custom turbine files can be
replaced **without** an archive, with an explicit warning. Leave the option
`.true.` to preserve the scientific inputs used by previous runs. The archive
is input provenance, not a WRF restart: a new WRF run still needs suitable
`run_real`/`run_wrf` flags and compatible WPS/REAL outputs. No separate
configuration variable is needed for turbine-file archiving.

### Wind-farm input trace and actual WRF logging (v1.0.0)

`lib/windfarm_reports.py` prints a per-file inventory during submission and
again in the `REAL`/`WRF` Slurm stage after runtime symlink installation. The
report is saved to `$WRF_CASE/slurm/turbine_inputs_report.txt`. It records
filename, original case or WRF installation source, final run destination,
`RUN_SPECIFIC_COPY`/`SYMLINK`/other status, and SHA256. Broken links and
modified staged files cause the stage to fail safely. A dry run previews the
intended copies without writing files.

After WRF exits, the job creates a **separate**, truthful log-evidence report:
`$WRF_CASE/logs/wrf/<jobid>_windfarm_read_report.txt`. The report only
quotes wind-farm messages actually emitted by WRF in rank-0 RSL logs. It never
claims `Loaded` or `Initialization completed` unless WRF printed those words.
Adding definitive `[WINDFARM]` read diagnostics requires editing/recompiling
the selected WRF Fortran sources; no WRF executable or source is modified by
this Workflow package. See `WRF_WINDFARM_READ_LOGGING.md`.

**Scope warning:** All configs in the **same directory** see the same `wind*`
inputs when windfarm is enabled. For experiments with different turbine data,
put each `.nml` and its associated `wind*` files into separate directories,
or a shared file set will be copied into multiple runs. The source files are
read next to the original `cases/` configuration, **not** from the snapshot
under `$WRF_RUN_ROOT`.

This functionality is included in the initial v1.0.0 release.

## Data-driven WRF/WPS namelist validation

Native namelist variables are validated from versioned CSV schema tables rather than from the example case files:

```text
lib/wrf_namelist_variables.csv   # WRF rules, including version-specific overrides
lib/wps_namelist_variables.csv   # WPS rules
```

The case file keeps the workflow prefixes (`&wrf_physics`, `&wps_geogrid`, etc.). The validator maps them to the corresponding native namelist sections (`&physics`, `&geogrid`, etc.). A supplied variable must exist in the correct section of the matching schema. Unknown variables, variables in the wrong section, invalid enumerated values, invalid basic types, invalid value counts, and invalid `max_dom` lengths are rejected before Slurm submission. Version-specific WRF and WPS rules are selected by `wrf_version` and `wps_version` declared in `&case`. Close spelling matches are shown as suggestions.

The central rule is:

```text
variable present in case_config
    -> validate it
    -> copy it to the generated native namelist

variable absent in case_config
    -> do nothing
    -> do not write it
```

Therefore the example files are examples only; they are not the authority for which native WRF/WPS variables are allowed. New documented variables are added by updating the corresponding CSV row rather than changing the validation algorithm. Workflow-control sections such as `&case`, `&workflow`, `&slurm`, and `&forcing` are validated by workflow rules. `&shared` is validated against the same WPS and WRF schema CSVs: a normal shared variable must exist in both active schemas for the selected `wps_version` and `wrf_version`.

### Dynamic WPS and WRF section generation

The same prefix rule applies to both families:

```text
&wps_mod_levs  ->  &mod_levs     in generated WPS namelists
&wrf_fdda      ->  &fdda         in generated namelist.input
```

All prefixed native sections must be registered in their matching CSV and
validated against the selected WPS/WRF version. The generators emit every
validated section, without a fixed list limiting optional native groups.
The usual WPS stage-specific groups (`share`, `geogrid`, `ungrib`, `metgrid`)
retain their existing derived fields. A model option absent from the user
configuration is not inserted merely because it appears in the CSV.

`&wps_mod_levs / press_pa` is supported as an `integer_array` input.
The optional `run_mod_levs = .true.` workflow control adds a real
`mod_levs.exe` stage between UNGRIB and METGRID, while disabled cases retain
the original intermediate files. See the optional-stage section below.

Unsupported sections and misspelled variables fail validation rather than
being ignored.

### Shared variables

There is no separate shared-variable CSV and no hard-coded allowed-variable list for `&shared`. For each normal key in `&shared`, the validator looks up the same variable name in both `lib/wps_namelist_variables.csv` and `lib/wrf_namelist_variables.csv`. The variable is accepted only when an active rule exists in both schemas for the selected WPS and WRF versions, and the supplied value satisfies both definitions. A WPS-only variable therefore belongs in `&wps_*`, and a WRF-only variable belongs in `&wrf_*`.

`&wps_time` and `&wrf_time` hold separate date windows. WPS receives `start_date`/`end_date`; WRF receives the corresponding native start/end components. `wrf_core` is WPS-only and belongs in `&wps_share`. `dx` and `dy` are single parent-domain spacings; nested spacing is derived from `parent_grid_ratio`.


## Case and run identity

`case_name` identifies one WPS case: domain geometry, WPS preparation period, and forcing definition. If those WPS-defining inputs change, create a new `case_name`. `run_name` identifies a WRF experiment that uses that case, such as `CTRL`, `PV`, or `PV_WAKE`. Multiple `run_name` values can therefore reuse the same `<case_name>_WPS` directory while keeping independent WRF outputs.

```fortran
&case
 case_name = 'Galicia_ERA5_20250101',
 run_name  = 'CTRL',
 wrf_version = '4.7.1',
 wps_version = '4.7.0',
/
```

A repeated execution with the same `case_name` and `run_name` returns to the same WRF workspace, where the workflow's existing archive/recovery protections apply. A different `run_name` creates a different WRF workspace.

### Fixed-name configuration for each case and run

For each `case_name` and `run_name`, `run_case.sh` maintains one read-only
configuration file at:

```text
$WRF_RUN_ROOT/<case_name>/<case_name>_<run_name>.nml
```

The name contains neither a timestamp nor an automatically generated version
suffix. For example, `run_name='CTRL_4_7_1'` produces
`Galicia_WindTurbines_3domains_CTRL_4_7_1.nml` when the case is
`Galicia_WindTurbines_3domains`.

At launch, the controller validates a private copy, checks the active Slurm
jobs for conflicts with **this run** and with **shared WPS writers**, and
atomically publishes the file. Every submitted Slurm job receives the saved
path in `CASE_CONFIG`; no stage reads the editable input in `workflow/cases/`
after submission. A per-case `flock` lock serializes submissions to avoid a
check/submit race. Job comments identify the exact case, run, and stage;
existing v1.0.0 job names/comments are recognized for pending-job checks.

**Parallel runs:** Different `run_name` values of the same `case_name` may run
REAL/WRF concurrently while using the *same validated, unchanged* WPS results.
A new GEOGRID/UNGRIB/METGRID writer is forbidden while ANY Slurm stage of its
case is pending/running. Conversely, no REAL/WRF reader may start while shared
WPS jobs are pending/running. Cases with different `case_name` values are
independent.

**Safe rerun:** The *same* `case_name + run_name` cannot be submitted while
any of its jobs remain pending/running, but can be submitted again after they
have left the queue. The previous fixed configuration is archived under
`<case_name>/archive/config/` when `archive_previous_outputs=.true.`; its
fixed-name file is then replaced. Stage outputs use existing
archive/quarantine protection. Date/time is reserved for archive paths,
not the current configuration filename.

The editable `workflow/cases/*.nml` file may be changed **after the controller
has printed `[SNAPSHOT]`**. Avoid editing it during initial validation.
Do not manually alter the saved fixed-name configuration while Slurm jobs for
that case are active. The direct `dry_run.sh` command and `dry_run=.true.`
mode do not replace the saved file or submit jobs.

`wrf_version` and `wps_version` control version-aware schema validation; they do not change `WRF_DIR`/`WPS_DIR` or select executables. The environment still determines which installations are run. In each CSV, `applies_to` selects the active release-specific rule. `max_dom=true` means one value is required per domain; `max_dom=false` means a scalar rule unless the schema type is an explicit `*_array` list type. For example, `auxinput4_interval` is single-valued for WRF 4.3.3 and a `max_dom` variable for WRF 4.7.1.


## Environment selection per case and run

Each `&case` configuration may name its own environment from `select_env.sh`:

```fortran
&case
 case_name   = 'Galicia_WindTurbines_3domains',
 run_name    = 'CTRL_4_7_1',
 env_name    = 'baseline',
 wrf_version = '4.7.1',
 wps_version = '4.7.0',
/
```

`env_name` accepts `baseline`, `misol`, `ENE-WPS`, and `ENE-WRF`—the
names already defined in `select_env.sh`. This setting belongs to the saved
`<case_name>_<run_name>.nml` and **takes precedence** over a previous
`source ./select_env.sh ...` in the login shell. Separate cases and separate
runs can therefore use different WRF installations without changing a
shared global environment variable. No environment suffix is automatically
added to the snapshot filename.

For combinations such as WPS from a recent build with WRF from ENE, give
stage-specific overrides:

```fortran
&case
 case_name    = 'Galicia_WindTurbines_3domains',
 run_name     = 'CTRL_4_3_3',
 env_name     = 'ENE-WRF',
 wps_env_name = 'baseline',
 wrf_env_name = 'ENE-WRF',
 wrf_version  = '4.3.3',
 wps_version  = '4.7.0',
/
```

`wps_env_name` is used by `GEOGRID`, `UNGRIB`, and `METGRID`;
`wrf_env_name` is used by `REAL` and `WRF`. Either override is optional and
defaults to `env_name`. Every Slurm job receives the resolved **absolute**
WPS and WRF environment-file paths and loads its own stage's environment.
Both environments must define the same `WRF_RUN_ROOT`. The controller checks
this before submission and maintains the selected WPS/WRF executable paths
separately for software-identity/reuse checks. A different `run_name` gets a
different WRF output directory; **WPS remains shared within one `case_name`**.
The active-case Slurm guard therefore serializes such runs, even when their
WRF environment differs. To run them simultaneously, use distinct
`case_name` values.

If all three selectors are omitted from `&case`, the workflow keeps the legacy
behavior: use the `ENV_FILE` chosen in the shell using `source ./select_env.sh baseline`
(or another configured selection). The environment is then exported
to Slurm. `wrf_version` and `wps_version` remain declaration/validation
settings, not automatic installation selectors; make sure their values match
the actual selected executables.


## Workflow safety controls

Full case configs include:

```fortran
&workflow
 ...
 validate_reuse = .true.,
 prevent_duplicate_jobs = .true.,
 quarantine_failed_outputs = .true.,
 archive_previous_outputs = .true.,
/
```

These are workflow/recovery settings, not scientific WRF defaults.

### `validate_reuse`

When an upstream stage is set to `.false.` but a downstream stage needs its output, the workflow does not simply assume the files are valid.

Example:

```fortran
run_geogrid = .false.,
run_ungrib  = .false.,
run_metgrid = .false.,
run_real    = .true.,
run_wrf     = .true.,
```

Before submitting REAL, the controller requires a valid `metgrid.SUCCESS` record, a matching configuration fingerprint, matching WPS software identity, and every expected `met_em` file for every domain/time.

The dependency checks are:

```text
GEOGRID skipped + METGRID enabled → verify GEOGRID reuse
UNGRIB  skipped + METGRID enabled → verify UNGRIB reuse
METGRID skipped + REAL enabled    → verify METGRID reuse
REAL    skipped + WRF enabled     → verify REAL reuse
```

A skipped final stage does not require old output merely because it is skipped. For example, `run_wrf=.false.` is valid when the intention is to stop after REAL.

### `prevent_duplicate_jobs`

Before replacing the fixed configuration or submitting work, `run_case.sh`
checks Slurm for active stages. The same case/run cannot be launched a second
time while any stage is active (including `PENDING`). Distinct run names may
run REAL/WRF together as read-only users of verified WPS output. An active
WPS writer blocks all other submissions for that case; launching new WPS work
while another stage of the case is active is also blocked. A per-case `flock`
serializes controller submissions, and stage-specific duplicate checks remain.

Once the first run leaves the Slurm queue, its same-name rerun is allowed;
old output and configuration are archived according to workflow settings.

The collision policy can be checked without CESGA using a small simulated
Slurm queue (17 scenarios covering same-run conflicts, independent REAL/WRF,
exclusive WPS writes, older job naming, and similarly named cases):

```bash
python3 tests/test_collision_policy.py
```

This is a logic-level test; it does not run WPS or WRF, and actual CESGA job
submission should still be validated before production use.

### `quarantine_failed_outputs`

If a stage fails or is cancelled, partial outputs are moved under:

```text
CASE/failed/<stage>_<jobid>_<timestamp>/
```

rather than being silently left in the main working directory.

Examples:

```text
WPS_CASE/failed/metgrid_123456_.../
WRF_CASE/failed/real_123457_.../
WRF_CASE/failed/wrf_123458_.../
```

WRF partial `wrfout` files are preserved there for diagnosis rather than blindly deleted.

### `archive_previous_outputs`

When a stage is intentionally rerun, existing outputs belonging to that same stage are moved first to:

```text
CASE/archive/<stage>_<jobid>_<timestamp>/
```

This prevents stale files from making a new verification pass incorrectly and avoids immediately destroying previous results.

For large WRF production cases, archives can consume substantial storage. If you explicitly prefer deletion instead of preservation, set:

```fortran
archive_previous_outputs = .false.,
```

## Stage status records

Successful stages create records such as:

```text
WPS_CASE/status/geogrid.SUCCESS
WPS_CASE/status/ungrib.SUCCESS
WPS_CASE/status/metgrid.SUCCESS
WRF_CASE/status/real.SUCCESS
WRF_CASE/status/wrf.SUCCESS
```

Each stage also stores:

```text
status/<stage>.config
```

which contains the relevant configuration subset used for the stage fingerprint.

During execution a stage creates:

```text
status/<stage>.RUNNING
```

A failed or cancelled attempt becomes:

```text
status/<stage>.FAILED
```

or:

```text
status/<stage>.CANCELLED
```

The workflow therefore follows the rule:

```text
file exists ≠ output is reusable
```

Reusable output requires both verified files and a matching SUCCESS record.

## Configuration fingerprints

The workflow hashes only configuration relevant to each stage.

Conceptually:

```text
GEOGRID fingerprint
  domain geometry + WPS geogrid configuration

UNGRIB fingerprint
  forcing timeline + forcing stream definitions + ungrib options

METGRID fingerprint
  geometry + forcing + metgrid options

REAL fingerprint
  geometry + forcing + all WRF namelist configuration

WRF fingerprint
  geometry + forcing + all WRF namelist configuration
```

Slurm CPU/memory/time requests are intentionally not part of scientific output fingerprints. Changing `real_ntasks` does not invalidate existing METGRID output.

If a reused stage was generated using a different relevant configuration, the controller prints a configuration diff and refuses to continue until that stage is rerun.

## Software identity

SUCCESS records also store the WPS or WRF directory and, when the directory is a Git repository, its Git commit. A skipped stage will not be silently reused after the corresponding software identity changes.

## Adopting existing outputs

Outputs created outside this workflow, or before its status-tracking system was used, do not have `.SUCCESS` files. They are intentionally not trusted automatically.

If existing outputs were successfully generated with a configuration compatible with the current case, they can be explicitly adopted once.

For an ERA5 case where GEOGRID, UNGRIB, and METGRID outputs already exist and can be verified:

```bash
bash adopt_existing_outputs.sh \
  cases/case_config_ERA5_Galicia_2domain_20250101_NoPrio.nml \
  geogrid ungrib metgrid
```

The adoption command verifies stage provenance and expected outputs before creating the workflow SUCCESS record and configuration fingerprint.

If REAL was also completed successfully and its files are present:

```bash
bash adopt_existing_outputs.sh CASE_CONFIG real
```

WRF adoption is stricter: it requires `rsl.error.0000` containing `SUCCESS COMPLETE WRF` and existing `wrfout` files.

Do not use adoption to bypass an uncertain, incompatible, or failed run. Rerun that stage instead.

## Cancellation recovery

There are three protection layers:

1. The running stage tries to trap failure/cancellation and quarantine its partial products.
2. While `run_case.sh` is monitoring, a Slurm `FAILED/CANCELLED/TIMEOUT/PREEMPTED` state triggers controller-side quarantine as a second protection.
3. If the controller was closed and a batch shell was killed before cleanup, the next attempt detects the orphaned `.RUNNING` marker and quarantines those outputs before starting again.

So an interrupted stage is never accepted later merely because some output files exist.

## Pending status reporting

The controller reports queue state changes, including reasons:

```text
[PENDING] real job=123456 reason=Resources
[RUNNING] real job=123456 node/reason=ilk-234
[OK]      real job=123456 COMPLETED
```

For a detailed view of your Slurm queue (including the actual or estimated
start time), run this command in a CESGA terminal:

```bash
squeue -u $USER -o "%.18i %.60j %.10T %.19S %.12M %.12L %.35R"
```

Columns: `%i` = Job ID, `%j` = job name, `%T` = state, `%S` = actual/expected
start time, `%M` = elapsed time, `%L` = time remaining to the job's time limit,
and `%R` = pending reason (or assigned nodes for running jobs).

For pending jobs only, you may also run `squeue --start -u $USER` to check the
expected start order. Estimates are available only when supported by the
cluster's scheduling configuration (normally backfill), may be unavailable,
and can change at any time; they are **not a guaranteed start time**.

WRF live monitoring remains controlled by:

```fortran
monitor_wrf = .true.,
monitor_level = 'timing',
```

`timing` shows selected timing/error lines; `full` shows all new `rsl.error.0000` lines.

If you stop the controller with Ctrl+C, it explicitly reports that already-submitted Slurm jobs continue running and prints the `scancel` command needed to cancel them.

## Safer Slurm submission

`sbatch` output is checked before a stage is labelled `[SUBMITTED]`. A rejected account/QOS/partition request stops the workflow immediately.

Optional partition configuration is supported:

```fortran
&slurm
 account = 'cesga',
 qos = '',
 partition = 'short',
 ...
/
```

If `partition` is omitted, Slurm may use the account/default partition behavior.

The validator also catches impossible task layouts such as:

```text
nodes = 1
ntasks = 46
ntasks_per_node = 4
```

because one node with four allowed tasks cannot host 46 requested tasks.

## Multi-domain validation

Per-domain parameters continue to be validated against `max_dom`.

For example, with:

```fortran
max_dom = 2,
```

this is valid:

```fortran
cu_physics = 3, 0,
```

while a one-value or three-value list is rejected when the parameter is defined as per-domain by this workflow.

Parent `dx/dy` are single-entry values. The workflow derives nested grid spacing from `parent_grid_ratio` and reports the resulting child resolution during validation.

## ERA5 multi-stream forcing

The explicit PL/SFC design supports date templates:

```fortran
&forcing
 type = 'ERA5',
 forcing_dir = '/path/to/ERA5/{YYYY}',
 sources = 'PL', 'SFC',
/

&forcing_PL
 prefix = 'PL',
 file_pattern = 'ERA5_pl_{YYYY}-{MM}-{DD}.grib',
 vtable = 'Vtable.ERA-interim.pl',
/

&forcing_SFC
 prefix = 'SFC',
 file_pattern = 'ERA5_sf_{YYYY}-{MM}-{DD}.grib',
 vtable = 'Vtable.ERA-interim.pl',
/
```

The workflow preserves separate namelists:

```text
namelist.ungrib_PL.wps
namelist.ungrib_SFC.wps
namelist.metgrid.wps
```

and derives:

```fortran
fg_name = 'PL', 'SFC',
```

No in-place `sed` modification is used.

## Success criteria

Each stage uses executable exit status, official success text, and expected files.

```text
GEOGRID
  marker: Successful completion of program geogrid.exe
  output: one geo_em file for every domain

UNGRIB
  marker: Successful completion of ungrib.
  output: intermediate PREFIX:* files for every source

METGRID
  marker: Successful completion of program metgrid.exe
  output: every expected met_em file for every domain/time

REAL
  marker: SUCCESS COMPLETE REAL_EM INIT
  output: wrfbdy_d01 + wrfinput for every domain

WRF
  marker: SUCCESS COMPLETE WRF
  output: wrfout for every domain
```

`tail -n 30` is only diagnostic after failure; it is never used as the success criterion.

## Standard use

Validate syntax/configuration only:

```bash
bash validate_case_config.sh CASE_CONFIG
```

Dry run:

```bash
bash dry_run.sh CASE_CONFIG
```

Real run:

```bash
./run_case.sh CASE_CONFIG
```

A dry run generates preview namelists, checks forcing matches only when UNGRIB is enabled, prints stage fingerprints, and performs required reuse checks without submitting Slurm jobs.

## Typical reuse examples

Different WRF dates within the unchanged WPS period can reuse the same `case_name` with a new `run_name`. Changing the WPS preparation dates may require a new `case_name`. If the domain geometry is unchanged, GEOGRID output may still be reused explicitly from the previous case through `geogrid_source_dir`:

```fortran
run_geogrid = .false.,
run_ungrib  = .true.,
run_metgrid = .true.,
run_real    = .true.,
run_wrf     = .true.,
```

Same WPS case, new WRF experiment (`run_name` changes):

```fortran
run_geogrid = .false.,
run_ungrib  = .false.,
run_metgrid = .false.,
run_real    = .true.,
run_wrf     = .true.,
```

Only rerun WRF from already verified REAL output:

```fortran
run_geogrid = .false.,
run_ungrib  = .false.,
run_metgrid = .false.,
run_real    = .false.,
run_wrf     = .true.,
```

The last case is accepted only when `real.SUCCESS`, its fingerprint, software identity, and required WRF input files all match.

## Generated case directory

Each `case_name` creates one top-level runtime directory. WPS and WRF work are kept inside it, and the exact submitted configuration is preserved once at the case root:

```text
$WRF_RUN_ROOT/
└── <case_name>/
    ├── <case_name>_<run_name>.nml
    ├── <case_name>_WPS/
    │   ├── geo_em.*
    │   ├── <PREFIX>:*
    │   ├── met_em.*
    │   ├── status/
    │   ├── archive/
    │   ├── failed/
    │   └── slurm/
    └── <case_name>_WRF_<run_name>/
        ├── namelist.input
        ├── wrfinput_d0*
        ├── wrfbdy_d01
        ├── wrfout_d0*
        ├── status/
        ├── archive/
        ├── failed/
        ├── logs/
        └── slurm/
```

At runtime the controller defines:

```bash
CASE_ROOT="$WRF_RUN_ROOT/$case_name"
WPS_CASE="$CASE_ROOT/${case_name}_WPS"
WRF_CASE="$CASE_ROOT/${case_name}_WRF_${run_name}"
```

This keeps the complete simulation together for inspection, transfer, archiving, and provenance tracking. Dry-run previews are written under `<case_name>/<case_name>_DRYRUN_<run_name>/`.


## Strict adoption provenance

`adopt_existing_outputs.sh` refuses to register incompatible outputs under a changed case/run. For each stage it requires a compatible saved case/run configuration, located either at the fixed-name case-root path, in the archived configuration directories, or in an older supported legacy snapshot. Its stage fingerprint must match and its modification time must predate the outputs being adopted. The UNGRIB reuse/adoption check also requires every exact expected `PREFIX:YYYY-MM-DD_HH` intermediate file, not merely the same number of files. Changing WPS dates, WRF dates, domain geometry, forcing definitions, or relevant WRF settings invalidates only the affected stage fingerprints and therefore forces affected stages to rerun instead of blindly adopting output.

### Case-local WPS geography link

GEOGRID uses a short, case-local symbolic link instead of the full static-geography path. The permanent geography database remains defined by `WPS_GEOG_DIR` in the sourced CESGA environment, while each WPS case creates:

```text
<case_name>_WPS/WPS_GEOG -> $WPS_GEOG_DIR
```

Generated `namelist.wps` files therefore use `geog_data_path = './WPS_GEOG'`. This avoids fixed-length path problems in WPS and is safe for concurrent cases because each case owns its own link while all cases read the same static geography database.

## Direct launch on CESGA: `./run_case.sh`

The initial v1.0.0 release ZIP records Unix executable permissions for the shell
entrypoints (`run_case.sh`, `dry_run.sh`, `validate_case_config.sh`,
`adopt_existing_outputs.sh`, and `select_env.sh`). **Extract the ZIP on the
Linux/CESGA host using `unzip`** so these mode bits are restored. Then run:

```bash
cd ~/SRC/WRF-System/workflow
./validate_case_config.sh cases/your_case.nml
./dry_run.sh cases/your_case.nml
./run_case.sh cases/your_case.nml
```

No manual `chmod +x` should be needed when extracting the supplied ZIP directly
on CESGA. Internal Python helpers are invoked with `python3`, and internal
shell scripts are invoked with `bash`; they do not require execute permission.

An operating-system limitation still applies: **`./run_case.sh` cannot start
if its executable bit was stripped during transfer** (for example, unpacking
on Windows and copying extracted files). A script cannot repair its own
permissions before it begins running. In that case, re-extract the original
ZIP directly on CESGA, or use `bash run_case.sh` as a fallback.

Check with `ls -l run_case.sh` (look for `x` in `-rwxr-xr-x`). WRF and WPS
executables must retain their normal operating-system execution permissions.
Do not add `chmod` commands to jobs running on Slurm compute nodes.


## Optional WPS `mod_levs.exe` stage (initial v1.0.0 capability)

Use the original source ID from `&forcing / sources` (e.g. `PL`), **not**
its intermediate `prefix`. The tool runs after UNGRIB and before METGRID.
The default is disabled, so existing cases continue unchanged.

```fortran
&forcing
 type = 'ERA5',
 sources = 'PL', 'SFC',
/
&workflow
 run_geogrid = .true.,
 run_ungrib = .true.,
 run_mod_levs = .true.,
 mod_levs_sources = 'PL',
 run_metgrid = .true.,
 ! ...keep other mandatory workflow safety settings...
/
&wps_mod_levs
 press_pa = 201300, 200100, 100000, 95000, 90000,
            85000, 80000, 75000, 70000, 65000, 60000,
            55000, 50000, 45000, 40000, 35000, 30000,
            25000, 20000, 15000, 10000, 5000, 1000,
/
```

When enabled, for example `PL:2025-01-01_00` is read unchanged, and
`PL_MOD:2025-01-01_00` is written (actual prefix comes from `&forcing_PL / prefix`).
METGRID automatically switches only the selected source(s) to `*_MOD`;
unselected sources such as `SFC` keep their original prefixes. The step uses
`$WPS_DIR/util/mod_levs.exe`, with a fallback to `$WPS_DIR/mod_levs.exe`.
It is a serial step (`mod_levs_ntasks=1`), with Slurm dependency and stage
fingerprint/status/archival handling. If the program is missing, the stage
fails explicitly. Raw intermediate files are never overwritten.

Disable with `run_mod_levs = .false.`; this switches METGRID to unfiltered
original sources. The `&wps_mod_levs` section alone only creates namelist
contents and never launches the tool. This utility **removes** levels;
`press_pa` must match real `xlvl` values in the intermediate files. Levels
required for initialization or boundary conditions must not be removed.

To preview the generated `namelist.mod_levs.wps` and METGRID `fg_name`, run
`./dry_run.sh CASE_CONFIG`; dry run does not run the executable or modify
intermediate data.
