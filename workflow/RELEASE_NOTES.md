# WRF/WPS Workflow — Initial Release (v1.0.0)

> **WRF-System Workflow**
> Developed and maintained by Mohsen Shabani  
> Contact: shabani.mohsen@outlook.com  
> Designed for the CESGA FinisTerrae III (FT3) HPC system, Galicia, Spain.  
> Copyright (c) 2026 Mohsen Shabani  
> License: MIT (`SPDX-License-Identifier: MIT`).


This document describes the delivered functionality of **Version 1.0.0**, the initial release of the WRF/WPS case workflow for CESGA FinisTerrae III (FT3).

All features below belong to the initial v1.0.0 delivery. This document is a release specification, not a change log and does not imply any earlier public version.

## License and citation

Version 1.0.0 is the initial release of the original Workflow software and documentation under the MIT License. See `LICENSE` for the full text, `README.md` for the scope of licensing and third-party materials, and `CITATION.cff` for citation metadata.

## Baseline environment

The workflow is designed around the validated CESGA setup using:

- WRF 4.7.1;
- WPS 4.7.0;
- CESGA environments selectable independently per case/run through `&case / env_name`, with optional separate WPS and WRF selections;
- case execution under `$WRF_RUN_ROOT`;
- Slurm batch execution on CESGA.

## Case/run environment selection

The first v1.0.0 release supports environment names from `select_env.sh` inside
individual case/run configuration files: `env_name`, `wps_env_name`, and
`wrf_env_name`. WPS stages read from their selected WPS environment and
REAL/WRF stages read from their selected WRF environment. The controller
passes resolved files to Slurm and ensures that both environments use the same
`WRF_RUN_ROOT`. The older manual `source ./select_env.sh baseline` workflow
remains available when these fields are omitted. This is a baseline feature,
not a description of a migration from an earlier release.

## Run-local WRF wind inputs

As a baseline v1.0.0 feature, `windfarm_opt` determines whether user turbine
files need to be staged. If any WRF domain uses `windfarm_opt != 0`, all
regular `wind*` files found beside the **editable** case `.nml` are copied
independently to that run's WRF working directory before Slurm submission.
Absent custom files retain WRF installation symlinks wherever applicable.
Runtime linking never replaces a custom regular `wind*` file. On reruns
with no active jobs for the same case/run, changed or removed wind* inputs are
archived (when `archive_previous_outputs=.true.`) and then updated using
atomic file replacement. Old inventories and manually changed run-local files
are preserved for provenance. Identical reruns do not create new turbine
archives; disabling archiving explicitly allows replacement with a warning.
SHA256 inventories track the staged source set. Separate experiment data
should be stored with separate case `.nml` directories, since discovery is
based on the `.nml` parent folder. Nothing is staged when all `windfarm_opt`
values are zero or the parameter is absent. Scientific model/version-specific
file requirements must still be satisfied by the user.

## Turbine input inventory and WRF log evidence

The first v1.0.0 release includes `lib/windfarm_reports.py`, which reports the
name, source/destination, copy or symlink status, and SHA256 of every available
wind* runtime file. The inventory is printed at submission and refreshed
inside REAL/WRF after runtime links are created. Integrity failures stop
runtime stages. Prior input reports are retained alongside archived changed
wind inputs. A distinct post-WRF report extracts existing WRF-emitted
windfarm log messages, without claiming the model read a file when no such
message exists. Optional Fortran source instrumentation is described in
`WRF_WINDFARM_READ_LOGGING.md`, but is not installed by the Workflow package.

## Core workflow

The controller manages the complete sequence:

```text
GEOGRID → UNGRIB → [MOD_LEVS optional] → METGRID → REAL → WRF
```

Enabled stages are submitted with Slurm `afterok` dependencies, so a downstream stage starts only after the previous submitted stage completes successfully.

The user-facing configuration is a namelist-style case file with explicit sections for workflow control, Slurm resources, forcing, shared domain settings, WPS options, and WRF namelist groups.

## Case and run identity

v1.0.0 separates the reusable WPS case from individual WRF experiments:

```text
case_name = WPS-case identity
            (domain geometry + simulation period + forcing definition)

run_name  = WRF-experiment identity
            (for example CTRL, PV, PV_WAKE)
```

A change to the WPS-defining geometry, simulation period, or forcing should use a new `case_name`. Multiple WRF experiments can share one WPS case by using different `run_name` values.

The runtime layout is:

```text
$WRF_RUN_ROOT/
└── <case_name>/
    ├── <case_name>_<run_name>.nml
    ├── <case_name>_WPS/
    ├── <case_name>_WRF_<run_name>/
    └── <case_name>_DRYRUN_<run_name>/   # when dry-run is used
```

Each case/run has one current, fixed-name read-only configuration:

```text
<case_name>_<run_name>.nml
```

The file does not include a timestamp. The user may include a version in
`run_name` (for example `CTRL_4_7_1`), but the controller never adds a
separate WRF-version suffix.

The controller prevents overwriting a saved configuration while any stage
for that **same case/run** is pending or running. A per-case file lock
serializes launch checks and submissions. Slurm comments identify case,
run and stage, including for similarly named cases, and earlier job formats
are recognized. Once the previous run has left the queue, the same
case/run can be submitted again; the previous configuration is archived
(when enabled) before its fixed-name file is replaced. Every batch stage
receives the saved config via `CASE_CONFIG`.

Different `case_name` values run independently. Within the **same** case,
different `run_name` values may run REAL/WRF concurrently using verified
read-only WPS output. Pending/running WPS writers block new readers or
writers, and new WPS writers are blocked by ANY active stage of the case.

## Dynamic WPS/WRF namelist sections and schema validation

Native WRF and WPS namelist variables are validated from versioned schema tables stored beside `config_tool.py`:

```text
workflow/lib/wrf_namelist_variables.csv   # WRF rules with version-aware overrides
workflow/lib/wps_namelist_variables.csv   # WPS rules
```

The validator checks supplied native variables for:

- valid section placement;
- recognized variable name;
- basic value type;
- enumerated allowed values where defined;
- version-specific value-count rules where applicable;
- `max_dom` list length where applicable;
- close-name typo suggestions.

The central rule is:

```text
variable present in case_config
    → validate it
    → write it to the generated native namelist

variable absent in case_config
    → do nothing
    → do not write it
```

The example case files are therefore examples only; they do not define the full set of accepted WRF/WPS variables. New documented native variables can be added through the corresponding CSV schema without changing the generic validation algorithm.

`&case` declares both `wrf_version` and `wps_version`. The validator uses `applies_to` to select release-specific WRF or WPS rules. `max_dom=true` requires exactly one value per domain, while `max_dom=false` is scalar unless the variable is explicitly typed as an `*_array` list. In v1.0.0, `auxinput4_interval` has explicit rules for WRF 4.3.3 (single-valued) and WRF 4.7.1 (`max_dom`). The selected WRF/WPS versions are also included in stage fingerprints so outputs from different version-validation contexts are not silently reused.


Workflow-control sections such as `&case`, `&workflow`, `&slurm`, and `&forcing` are validated separately. `&shared` is cross-validated against the active WPS and WRF schema CSV rules. There is no separate shared-variable registry: normal shared keys must exist in both active schemas. `&wps_time` and `&wrf_time` provide separate windows; WRF dates are mapped to native start/end components, and `wrf_core` remains WPS-only in `&wps_share`.

### Dynamic section mapping for initial v1.0.0

Every user-defined `&wps_<native_section>` and `&wrf_<native_section>`
section is checked against its own CSV schema and active version. All valid
WRF sections are written to `namelist.input`; all valid WPS sections are
written to the generated WPS namelists, with stage-specific generated values
(e.g. forcing prefixes and paths) preserved. A missing option is not added
just because it exists in the CSV; unknown or misplaced parameters are errors.
Arbitrary unprefixed model sections are rejected instead of being ignored.

Example using the optional WPS `mod_levs` namelist group:

```fortran
&wps_mod_levs
 press_pa = 201300, 200100, 100000, 95000,
            90000, 85000, 80000, 1000,
/
```

Its `press_pa` variable is an integer-array entry in
`lib/wps_namelist_variables.csv`. The generator renders it as `&mod_levs`
without changing the supplied levels. The optional `run_mod_levs=.true.`
workflow control invokes `mod_levs.exe` between UNGRIB and METGRID, and
reroutes only the chosen forcing source(s) to distinct `*_MOD` files.
The default `.false.` preserves unfiltered inputs and historical behavior.

Example WRF group mapping: `&wrf_fdda` is validated against the WRF schema
and emitted as `&fdda` in `namelist.input`. Any stage-dependent values derived
by the workflow remain managed by their existing generators.

## Stage control and dependency management

v1.0.0 supports independent enable/disable control for:

```text
GEOGRID
UNGRIB
METGRID
REAL
WRF
```

Enabled stages are chained with Slurm dependencies. Skipped upstream stages are not trusted automatically when downstream work depends on them; their reusable outputs are validated first.

## Configuration fingerprints

Each stage stores a fingerprint derived only from configuration relevant to that stage.

Conceptually:

```text
GEOGRID fingerprint
  domain geometry + geogrid configuration

UNGRIB fingerprint
  forcing timeline + forcing-stream definitions + ungrib options

METGRID fingerprint
  geometry + forcing + metgrid options

REAL fingerprint
  case/run identity + geometry + forcing + WRF namelist configuration

WRF fingerprint
  case/run identity + geometry + forcing + WRF namelist configuration
```

Slurm resource requests are intentionally excluded from scientific-output fingerprints.

WPS fingerprints are independent of `run_name`, which allows multiple WRF experiments to reuse the same verified WPS products. REAL/WRF fingerprints include run identity and WRF configuration.

## Software identity

SUCCESS records store the relevant WPS or WRF installation identity and, when available, its Git commit. Reuse is refused when the software identity no longer matches the output provenance.

## Stage status tracking

Each stage can create:

```text
status/<stage>.RUNNING
status/<stage>.SUCCESS
status/<stage>.FAILED
status/<stage>.CANCELLED
status/<stage>.config
```

The workflow follows the rule:

```text
file exists ≠ output is reusable
```

Reusable output requires verified files, compatible configuration provenance, matching software identity, and a valid SUCCESS record.

## Strict reuse validation

When an upstream stage is skipped but a downstream stage requires its output, v1.0.0 verifies the appropriate dependency:

```text
GEOGRID skipped + METGRID enabled → verify GEOGRID reuse
UNGRIB  skipped + METGRID enabled → verify UNGRIB reuse
METGRID skipped + REAL enabled    → verify METGRID reuse
REAL    skipped + WRF enabled     → verify REAL reuse
```

METGRID reuse includes validation of the complete expected domain/time timeline.

## Existing-output adoption

`adopt_existing_outputs.sh` can register compatible outputs that already exist but do not yet have workflow status records.

Adoption is intentionally strict. It requires compatible configuration provenance and stage-specific output checks before SUCCESS/fingerprint records are created.

For UNGRIB, every exact expected intermediate file is required:

```text
PREFIX:YYYY-MM-DD_HH
```

For WRF, successful adoption requires the WRF completion marker and existing `wrfout` files.

The adoption mechanism is intended for verified pre-existing or externally generated compatible outputs; it should not be used to bypass an uncertain or failed run.

## Output archive and quarantine

v1.0.0 protects existing and partial data in two different ways.

Before an intentional rerun, existing outputs for that stage can be moved to:

```text
CASE/archive/<stage>_<jobid>_<timestamp>/
```

After failure or cancellation, partial outputs can be moved to:

```text
CASE/failed/<stage>_<jobid>_<timestamp>/
```

This avoids stale files being mistaken for new successful outputs and preserves failed products for diagnosis when desired.

The behavior is controlled with workflow options such as:

```fortran
validate_reuse              = .true.,
prevent_duplicate_jobs      = .true.,
quarantine_failed_outputs   = .true.,
archive_previous_outputs    = .true.,
```

## Failure and cancellation recovery

v1.0.0 provides multiple recovery layers:

1. a running stage attempts to trap failure/cancellation and quarantine partial products;
2. controller-side Slurm monitoring can perform recovery when a job enters a failed/cancelled state;
3. the next workflow execution detects orphaned `.RUNNING` records and protects their outputs before a new attempt begins.

A partial stage is therefore not accepted later merely because files remain in the working directory.

## Duplicate-job protection

Before submission, the controller checks Slurm comments for the case, run,
and stage (or parses legacy job names/comments). It blocks duplicate active
case/run submissions, blocks shared WPS writers when any case stage is active,
and blocks REAL/WRF readers while a shared WPS writer is active. The case-local
launch lock and stage-specific checks are retained. Different cases may run
concurrently.

WPS Slurm job names are case-based:

```text
<case_name>_geogrid
<case_name>_ungrib
<case_name>_metgrid
```

REAL/WRF job names include the experiment:

```text
<case_name>_<run_name>_real
<case_name>_<run_name>_wrf
```

Different `run_name` values use independent WRF output directories and may
execute REAL/WRF concurrently after WPS is complete; WPS writers cannot
overlap any stage of the same case. A rerun with the *same* `run_name` becomes
available after its own jobs finish or are cancelled.

## Slurm resource and submission validation

v1.0.0 supports stage-specific Slurm settings, including:

- account;
- QoS;
- partition;
- tasks;
- CPUs per task;
- memory per CPU;
- time limit;
- node count;
- tasks per node.

`sbatch` output is checked before a stage is reported as submitted. Invalid account/QoS/partition submissions stop immediately.

The validator also rejects impossible task layouts such as requesting more MPI tasks than can fit in the declared `nodes × ntasks_per_node` capacity.

## Pending and live-status reporting

The controller reports stage state and Slurm pending reasons, for example:

```text
[PENDING] real job=123456 reason=Resources
[RUNNING] real job=123456 node/reason=...
[OK]      real job=123456 COMPLETED
```

The documentation includes a Slurm queue-inspection command
(with 60-character job names and actual/estimated start times):

```bash
squeue -u $USER -o "%.18i %.60j %.10T %.19S %.12M %.12L %.35R"
```

It documents `%i` (job ID), `%j` (name), `%T` (state), `%S` (start), `%M`
(elapsed), `%L` (time left), and `%R` (pending reason/nodes), along with
`squeue --start -u $USER`, selected-job monitoring, and periodic refresh.
Expected start times for pending jobs are optional scheduler estimates, not
promises. This is a **documentation-only change**: the WRF/WPS workflow scripts,
Slurm submission parameters, and case collision policy have not been modified.

WRF live monitoring supports configured monitoring levels such as `timing` and `full`.

If the interactive controller is interrupted, already submitted Slurm jobs continue unless explicitly cancelled; the controller reports the relevant `scancel` information.

## Dry-run capability

`dry_run.sh` validates and previews a case without submitting Slurm jobs.

It can:

- validate the case configuration;
- inspect forcing matches when UNGRIB is enabled;
- generate preview WPS/WRF namelists;
- display stage fingerprints;
- perform required reuse checks;
- use an experiment-specific dry-run workspace:

```text
<case_name>_DRYRUN_<run_name>
```

## ERA5 multi-stream forcing

v1.0.0 supports explicit independent forcing streams, for example:

```fortran
&forcing
 type = 'ERA5',
 sources = 'PL', 'SFC',
/
```

Separate source definitions can preserve per-source namelists such as:

```text
namelist.ungrib_PL.wps
namelist.ungrib_SFC.wps
namelist.metgrid.wps
```

METGRID `fg_name` is derived from the declared source prefixes. No in-place `sed` modification is required for switching the active UNGRIB source configuration.

## Multi-domain consistency checks

Per-domain parameters are validated against `max_dom` where applicable.

The workflow treats `dx/dy` as single parent-domain spacings and derives child resolution from `parent_grid_ratio` during nesting validation.

## Stage success criteria

Success is determined using executable status, official completion text, and expected output files rather than by file existence alone.

```text
GEOGRID
  marker: Successful completion of program geogrid.exe
  output: geo_em file for every domain

UNGRIB
  marker: Successful completion of ungrib.
  output: expected intermediate PREFIX:* files for every forcing source/time

METGRID
  marker: Successful completion of program metgrid.exe
  output: every expected met_em file for every domain/time

REAL
  marker: SUCCESS COMPLETE REAL_EM INIT
  output: wrfbdy_d01 + wrfinput for every domain

WRF
  marker: SUCCESS COMPLETE WRF
  output: wrfout files
```

Log tails are diagnostic aids after failure; they are not used as the sole success criterion.

## Standard commands

Validate only:

```bash
bash validate_case_config.sh CASE_CONFIG
```

Dry run:

```bash
bash dry_run.sh CASE_CONFIG
```

Submit the workflow:

```bash
./run_case.sh CASE_CONFIG
```

Adopt verified existing outputs:

```bash
bash adopt_existing_outputs.sh CASE_CONFIG geogrid ungrib metgrid
```

## Environment selection

A single environment path is selected by the controller and propagated consistently to all submitted stages. The repository also includes environment-selection support for the configured WRF installations.

## Initial Git baseline

Recommended first official release tag:

```bash
git tag -a v1.0.0 -m "WRF/WPS workflow v1.0.0"
git push origin v1.0.0
```

The v1.0.0 Git tag identifies this baseline; no prior release or migration is implied.

- GEOGRID uses a case-local `WPS_GEOG` symbolic link to the shared `$WPS_GEOG_DIR`, and generated `namelist.wps` files use `geog_data_path = './WPS_GEOG'`. This avoids long-path failures while remaining safe for concurrent cases.

## Script interpreters and executable permissions

Python helper scripts are invoked explicitly with `python3` throughout the
controller, validation, dry-run and Slurm stage scripts. Named environments
are resolved using `bash select_env.sh --path ...` to avoid relying on ZIP
archive preservation of the Unix executable bits on the user-facing shell
entrypoints (`run_case.sh` and related scripts). Extracting this ZIP on CESGA
allows direct `./run_case.sh ...` execution without manual `chmod`.
Internal Python scripts run via `python3` and internal shell scripts via `bash`.
If an intermediate Windows transfer loses modes, re-extract on CESGA or use
`bash run_case.sh ...`.

## Bundled configuration validation

The default case and all full configurations under `cases/` and `examples/` follow the initial-release time schema. `cases/wps-grid.md` retains geometry fragments as a non-runnable reference; the WRF-Solar example is a complete dry-run case. Paths and computing resources must be adapted before actual execution.

Local tests check native namelist generation, time/forcing selection, reuse, and manifest transitions. Full WRF/WPS integration requires the CESGA environment, executables and meteorological data.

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

