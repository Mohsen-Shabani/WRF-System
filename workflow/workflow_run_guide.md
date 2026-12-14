# WRF/WPS Workflow on CESGA — Initial Release v1.0.0

> **WRF-System Workflow**
> Developed and maintained by Mohsen Shabani  
> Contact: shabani.mohsen@outlook.com  
> Designed for the CESGA FinisTerrae III (FT3) HPC system, Galicia, Spain.  
> Copyright (c) 2026 Mohsen Shabani  
> License: MIT (`SPDX-License-Identifier: MIT`).


This is the operational guide for the initial v1.0.0 release of the WRF/WPS workflow on CESGA. It describes how to configure, run, reuse, monitor, and recover cases; it is not a record of revisions to earlier releases.

The original Workflow software and documentation are distributed under the MIT License. See `LICENSE`, `README.md` (licensing scope and third-party materials), and `CITATION.cff` (citation).

---

## 1. Recommended Workflow Location

Keep the workflow scripts and configuration files in your **HOME** directory:

```text
~/SRC/WRF-System/workflow/
```

Recommended structure:

```text
workflow/
├── case_config.nml
├── run_case.sh
├── dry_run.sh
├── validate_case_config.sh
├── adopt_existing_outputs.sh
├── README.md
├── RELEASE_NOTES.md
├── workflow_run_guide.md
├── TREE.txt
│
├── lib/
│   ├── config_tool.py
│   ├── common.sh
│   └── environment.sh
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

The workflow files are small and should remain in HOME.

Large runtime files are stored in LUSTRE through the environment variable:

```bash
export WRF_RUN_ROOT="$LUSTRE/WRF-System/RUNS"
```

Therefore:

```text
HOME
└── ~/SRC/WRF-System/workflow
    └── scripts and configuration

LUSTRE
└── $LUSTRE/WRF-System/RUNS
    ├── geo_em.*
    ├── met_em.*
    ├── wrfinput_d0*
    ├── wrfbdy_d01
    └── wrfout_d0*
```

---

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

## Turbine data beside a Case configuration

If **any** `&wrf_physics/windfarm_opt` value is nonzero, the workflow copies
all *regular* files named `wind*` found **beside the original `.nml` file**
into the WRF directory for that run. This is a one-time preparation before
submitting Slurm jobs, rather than a read of the editable config directory
from a pending WRF job. No files are staged if the option is absent or zero
in all domains. For example:

```text
workflow/cases/Galicia_CTRL/
    case_config.nml
    windturbines.txt
    wind-turbine-1.tbl

$WRF_RUN_ROOT/Galicia_WindTurbines_3domains/
    Galicia_WindTurbines_3domains_WRF_CTRL/
        windturbines.txt      # independent copy
        wind-turbine-1.tbl    # independent copy
        .wind_inputs.sha256   # integrity record
```

Missing local files retain the original `$WRF_DIR/run` fallback links *if
available*. This is **not** a substitute for supplying the required
positions file for the selected wind-farm option, `windfarm_ij`, and WRF
version. The helper does not infer which of the copied `wind*` files WRF will
read; the selected WRF code decides that.

**Rerunning the same run with changed turbine files:** wait until all jobs for
that `case_name + run_name` have completed, edit the `wind*` files beside the
editable `.nml`, and submit the same case configuration again. With
`archive_previous_outputs = .true.` (default), earlier independent turbine
files and `.wind_inputs.sha256` are backed up in
`$WRF_CASE/archive/wind_inputs/YYYYMMDDTHHMMSS_<unique-id>/` before replacing
them. Removed source files cause stale run-specific copies to be removed,
allowing installed WRF/run links to take over where available. If input files
are unchanged, no new turbine archive is created. The policy also protects
manual changes to the staged files. When archiving is disabled explicitly,
old turbine inputs are replaced without backup, and a warning is printed.

The case/run launch guard still rejects a second submission while Slurm
reports an earlier REAL/WRF job for that run as pending or running. Turbine
inputs are prepared **before** the new jobs are submitted. This is a fresh
run, not a `restart=.true.` continuation; choose suitable REAL/WRF flags.
**Per-file turbine input report.** The Workflow prints and stores
`$WRF_CASE/slurm/turbine_inputs_report.txt` showing file name, path of the
source file (the adjacent case folder or the selected original `WRF_DIR/run`),
status (`RUN_SPECIFIC_COPY`, `SYMLINK`, `SYMLINK_PENDING`, etc.), actual SHA256,
and symlink target. The report is refreshed after `link_wrf_runtime` runs
inside REAL and WRF. Archived turbine inputs include the earlier report.

**Actual WRF file-read evidence.** After `wrf.exe` completes or fails, check
`$WRF_CASE/logs/wrf/<jobid>_windfarm_read_report.txt`. This only collects
wind-farm lines actually emitted by WRF; `NOT OBSERVED` does not mean the
inputs were ignored. To instrument the true Fortran file reads, follow
`WRF_WINDFARM_READ_LOGGING.md`. This package does not patch or compile WRF.

Do not edit a run's turbine inputs while its jobs are active.

**Avoid accidental reuse:** If multiple case `.nml` files share the same
`workflow/cases/` folder, each active wind-farm run will see the same `wind*`
files. For different turbine datasets, place the `.nml` and `wind*` files
inside separate experiment subfolders. New snapshot files live under the case
output directory and are **not** searched for turbine files.

## 2. Directly Executing the Workflow on CESGA

The initial v1.0.0 ZIP contains the Unix executable permission for `run_case.sh`
and the other user-facing shell scripts. Extract the archive **on CESGA**, using
`unzip` (rather than transferring already-unpacked files from Windows):

```bash
cd ~/SRC/WRF-System/workflow
./run_case.sh cases/your_case.nml
# Or inspect first:
./dry_run.sh cases/your_case.nml
```

The helpers within the workflow are launched through `python3` or `bash`.
They do not need execute permissions. Operating systems require the `x` bit
for `./run_case.sh` itself; no running Bash script can set its own permission
before execution begins. If the mode was lost in transit, extract the ZIP
on Linux again or start with `bash run_case.sh` as a fallback.

```bash
ls -l run_case.sh       # expected: -rwxr-xr-x
bash -n run_case.sh dry_run.sh lib/common.sh
```

The WRF/WPS compiled executables still need normal execution permissions.

## 3. Select the Environment for Each Case/Run

The preferred method is to declare the environment in each `&case` section.
Names must match `select_env.sh` (`baseline`, `misol`, `ENE-WPS`, `ENE-WRF`):

```fortran
&case
 case_name = 'Galicia_WindTurbines_3domains',
 run_name = 'CTRL_4_7_1',
 env_name = 'baseline',
 wrf_version = '4.7.1',
 wps_version = '4.7.0',
/
```

Another configuration file—even with the same `case_name` but a new
`run_name`—may choose `env_name='misol'` or `env_name='ENE-WRF'`.
The chosen environment is **not** inherited from the most recently sourced
login environment. The controller resolves the file and passes it to Slurm.

For a different WPS and WRF build, override each stage family separately:

```fortran
 env_name     = 'ENE-WRF',
 wps_env_name = 'baseline',
 wrf_env_name = 'ENE-WRF',
```

The `wps_env_name` value controls GEOGRID/UNGRIB/METGRID; `wrf_env_name`
controls REAL/WRF. Both environments must use the same `WRF_RUN_ROOT`.
The environment files should supply the relevant WPS_DIR, WPS_GEOG_DIR,
WRF_DIR, and WRF_RUN_ROOT. Version declarations select validation rules,
not executables, so verify that the chosen files match the declared versions.

**Shared WPS warning:** The `<case_name>_WPS` folder is common to all
`run_name` values for that case, even if those runs select different WRF
environments. v1.0.0 permits different runs of the same case to execute REAL/WRF
in parallel if WPS outputs are validated and no WPS stage is active. WPS
stages remain exclusive across the case, and the same case/run may be submitted
again only after its earlier jobs leave the queue. Distinct case names can
also run simultaneously with different environments.

**Legacy/manual selection:** If you omit all `env_name`, `wps_env_name`, and
`wrf_env_name` settings, you may still select the current shell environment:

```bash
cd ~/SRC/WRF-System/workflow
source ./select_env.sh baseline
# or: source ./select_env.sh misol
# or: source ./select_env.sh ENE-WRF
./run_case.sh cases/your_case.nml
```

When named settings exist in the case, they take precedence over `ENV_FILE`
from this shell selection.

---

## 4. Create and Store Case Configurations

Keep actual case configurations in:

```text
~/SRC/WRF-System/workflow/
```

Create the directory if necessary:

```bash
mkdir -p cases
```

Example of moving a case file into the workflow:

```bash
cp ./examples/case_config_ERA5_2domain.nml ./cases/my_case.nml
```

A new case is then referenced as:

```text
cases/case_config_ERA5_Galicia_2domain_20250101_NoPrio.nml
```

---


### `case_name` and `run_name`

`case_name` identifies the WPS case. Change it when the WPS preparation period, forcing definition, or domain/nesting geometry changes. `run_name` identifies a WRF experiment using that WPS case. Physics-only experiments such as `CTRL`, `PV`, and `PV_WAKE` can therefore share one WPS directory while receiving separate WRF directories.

```fortran
&case
 case_name = 'ERA5_Galicia_2domain_20250101',
 run_name  = 'CTRL',
 wrf_version = '4.7.1',
 wps_version = '4.7.0',
/
```

### Native WRF/WPS variables are schema-driven

The example case files do not define the complete set of accepted native variables. The workflow validates supplied native settings from:

```text
lib/wrf_namelist_variables.csv
lib/wps_namelist_variables.csv
```

A variable that is present in `case_config.nml` is validated and then copied to the generated native namelist. A native variable that is absent is not inserted. Unknown names, wrong sections, invalid enumerated values, invalid version-specific value counts, and invalid `max_dom` lengths stop validation before job submission.

For example, `smooth_option` in `&wrf_domains` is accepted when it exists in the WRF schema, even if it is absent from a particular example case. A misspelling such as `smooth_opton` is rejected and a close-name suggestion is printed.

Version-dependent rules use `&case / wrf_version` for WRF and `&case / wps_version` for WPS. `applies_to` in each CSV selects the active rule. `max_dom=true` requires exactly one value per domain. `max_dom=false` is treated as one scalar value unless the schema type is an explicit `*_array` list. The first v1.0.0 WRF-specific rule covers `auxinput4_interval`: one value for WRF 4.3.3 and one value per domain for WRF 4.7.1.


### Adding native WPS/WRF sections (v1.0.0)

Both `&wps_<section>` and `&wrf_<section>` are data-driven. Add a section
only when its native name and variables are present in the corresponding
CSV schema. For instance:

```fortran
&wps_mod_levs
 press_pa = 201300, 200100, 100000, 95000, 90000, 1000,
/

&wrf_fdda
 grid_fdda = 0,
/
```

The first produces `&mod_levs` in generated WPS namelists; the second
produces `&fdda` in `namelist.input`. `grid_fdda` requires one value per
WRF domain, so the single-value example is for `max_dom = 1` only.
The `press_pa` list is validated as integers. Unknown sections or variables
cause validation errors, and omitted variables are not inserted.

**Execution is optional:** `&wps_mod_levs` alone only renders a namelist
section. Set `&workflow / run_mod_levs = .true.` together with
`mod_levs_sources = 'PL'` to launch the extra pressure-filtering stage
between UNGRIB and METGRID. Leave the flag `.false.` to use all original
intermediate inputs; see the optional-stage section below.

### Runtime case layout

For `case_name='MY_CASE'` and `run_name='CTRL'`, the runtime layout is:

```text
$WRF_RUN_ROOT/MY_CASE/
├── MY_CASE_CTRL.nml
├── MY_CASE_WPS/
├── MY_CASE_WRF_CTRL/
├── MY_CASE_DRYRUN_CTRL/       # only when preview files are generated
└── archive/config/          # prior config copies, on reruns with archiving enabled
```

The fixed saved configuration uses exactly:

```text
<case_name>_<run_name>.nml
```

For example, `run_name='CTRL_4_7_1'` produces
`Galicia_WindTurbines_3domains_CTRL_4_7_1.nml`; the WRF version is not
added a second time, and no date or clock time is included in the filename.

Before publishing or overwriting the fixed file, `run_case.sh` checks Slurm
for jobs that conflict with the requested run. The **same** `case_name` and
`run_name` cannot be relaunched while any of its stages are still `PENDING` or
`RUNNING`. A **different** `run_name` of the same `case_name` may launch
REAL/WRF in parallel, if the shared WPS data are already valid and no WPS
stage is queued/running. New GEOGRID/UNGRIB/METGRID work is blocked if ANY
stage of that case is active, to protect the shared WPS directory. A per-case
controller lock prevents two submissions from racing; Slurm job comments
identify case, run and stage, with fallback for older job names/comments.

The previous saved file is copied into the case-local `archive/config/`
directory when `archive_previous_outputs=.true.` and a safe rerun occurs.
A validated new copy then atomically replaces the fixed file. Every submitted
stage receives that fixed file as `CASE_CONFIG`; the original input under
`workflow/cases/` can be edited for future runs after `[SNAPSHOT]` is printed.
Never manually overwrite the saved fixed file while jobs for that **run** are
pending or running. Do not modify the shared WPS files during another run's
REAL/WRF execution.

The WPS and WRF stage status, archive, failed-attempt, and Slurm directories
remain inside their corresponding subdirectories. `dry_run.sh` and
`dry_run=.true.` preview modes do not replace the saved configuration.

## 5. Main Workflow Stages

The workflow follows:

```text
GEOGRID
   ↓
UNGRIB
   ↓
METGRID
   ↓
REAL
   ↓
WRF
```

Each stage is controlled from `&workflow` in the case configuration:

```fortran
&workflow
 run_geogrid = .true.,
 run_ungrib  = .true.,
 run_metgrid = .true.,
 run_real    = .true.,
 run_wrf     = .true.,
 dry_run     = .true.,
 monitor_wrf = .true.,
 monitor_level = 'timing',
 follow_stages = .true.,
/
```

A stage set to `.true.` is executed.

A stage set to `.false.` is reused only if the workflow can verify that compatible successful outputs already exist.

---

## 6. Always Start With a Dry Run

For a new or modified case, first run:

```bash
bash dry_run.sh cases/case_config_ERA5_Galicia_2domain_20250101_NoPrio.nml
```

The dry run:

- validates the case configuration;
- checks per-domain values;
- checks dates and nesting consistency;
- checks forcing definitions and files when UNGRIB is enabled;
- checks reuse compatibility for disabled stages;
- generates preview namelists where possible;
- shows the planned stage sequence;
- does **not** submit Slurm jobs;
- does **not** run WPS, REAL, or WRF.

A successful dry run ends with:

```text
DRY RUN COMPLETED SUCCESSFULLY
```

After the dry run is correct, change in the **case configuration**:

```fortran
dry_run = .false.,
```

Then launch the real workflow with:

```bash
./run_case.sh cases/your_case.nml
```

---

## 7. Reusing Existing Outputs

If some stages were already completed successfully, they do not need to be rerun.

For example:

```fortran
run_geogrid = .false.,
run_ungrib  = .false.,
run_metgrid = .false.,
run_real    = .true.,
run_wrf     = .true.,
```

means:

```text
GEOGRID   → reuse existing valid output
UNGRIB    → reuse existing valid output
METGRID   → reuse existing valid output
REAL      → run
WRF       → run after REAL succeeds
```

The workflow does not trust a file only because it exists.

A reusable stage requires:

```text
successful stage record
+ compatible configuration fingerprint
+ expected output files
= safe reuse
```

---

## 8. Adopting Existing Compatible Outputs

`adopt_existing_outputs.sh` is mainly for outputs created **before** the revised status/fingerprint system existed.

Example:

```bash
bash adopt_existing_outputs.sh \
  cases/case_config_ERA5_Galicia_2domain_20250101_NoPrio.nml \
  geogrid ungrib metgrid
```

The script checks each requested stage independently.

If compatible legacy outputs are found, it registers them as reusable for the current configuration.

For example:

```text
[OK] ADOPT / GEOGRID
[OK] ADOPT / UNGRIB
[OK] ADOPT / METGRID
```

The status directory can then contain:

```text
geogrid.SUCCESS
geogrid.config

ungrib.SUCCESS
ungrib.config

metgrid.SUCCESS
metgrid.config
```

Check with:

```bash
ls "$WRF_RUN_ROOT/ERA5_Galicia_2domain_20250101/ERA5_Galicia_2domain_20250101_WPS/status"
```

The same concept can be used for legacy REAL and WRF outputs:

```bash
bash adopt_existing_outputs.sh \
  cases/your_case.nml \
  real wrf
```

Do not use adoption to force incompatible outputs to become valid. If the stage fingerprint does not match the current case, rerun that stage.

---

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

---

## 9. Stage-Aware Reuse Rules

The workflow intentionally invalidates only the stages affected by a configuration change.

| Change | GEOGRID | UNGRIB | METGRID | REAL | WRF |
|---|---|---|---|---|---|
| WRF dates within unchanged WPS coverage | Reusable | Reusable | Reusable | Invalid | Invalid |
| WPS preparation dates | Reusable | Invalid | Invalid | Invalid | Invalid |
| Domain geometry/resolution | Invalid | Reusable | Invalid | Invalid | Invalid |
| Forcing definition | Reusable | Invalid | Invalid | Invalid | Invalid |
| WRF physics only | Reusable | Reusable | Reusable | Invalid | Invalid |

### Example: only WRF simulation dates changed within WPS coverage

```fortran
run_geogrid = .false.,
run_ungrib  = .false.,
run_metgrid = .false.,
run_real    = .true.,
run_wrf     = .true.,
```

### Example: only WRF physics changed

```fortran
run_geogrid = .false.,
run_ungrib  = .false.,
run_metgrid = .false.,
run_real    = .true.,
run_wrf     = .true.,
```

### Example: domain geometry changed

```fortran
run_geogrid = .true.,
run_ungrib  = .false.,
run_metgrid = .true.,
run_real    = .true.,
run_wrf     = .true.,
```

UNGRIB can remain reusable if forcing dates/data are unchanged because GRIB decoding does not depend on the WRF domain geometry.

---

## 10. Stage Status Files

Successful stages are recorded in `status/`.

For WPS:

```text
$WPS_CASE/status/
├── geogrid.SUCCESS
├── geogrid.config
├── ungrib.SUCCESS
├── ungrib.config
├── metgrid.SUCCESS
└── metgrid.config
```

For WRF:

```text
$WRF_CASE/status/
├── real.SUCCESS
├── real.config
├── wrf.SUCCESS
└── wrf.config
```

Other possible markers include:

```text
stage.RUNNING
stage.FAILED
stage.CANCELLED
```

These prevent incomplete outputs from being mistaken for successful results.

---

## 11. What Happens After a Failure or Cancellation

If a stage fails or is cancelled, its partial outputs should not be silently reused.

For example, if REAL fails:

```text
ERA5_.../ERA5_..._WRF_CTRL/
├── failed/
│   └── real_981xxxx_20260918T.../
│       ├── wrfinput_d01
│       ├── wrfinput_d02
│       ├── wrfbdy_d01
│       ├── rsl.error.*
│       ├── rsl.out.*
│       └── ATTEMPT_STATE
│
└── status/
    ├── real.FAILED
    └── real.config
```

If the job was cancelled, the status can instead be:

```text
real.CANCELLED
```

The workflow preserves failed outputs for diagnosis rather than treating them as valid.

The general rule is:

```text
SUCCESS
    → mark outputs reusable

FAILURE
    → preserve logs
    → quarantine partial outputs
    → mark stage FAILED

CANCEL
    → preserve diagnostics
    → quarantine partial outputs
    → mark stage CANCELLED

SKIPPED
    → verify compatible prior SUCCESS
    → otherwise stop
```

---

## 12. Slurm Dependency Chain

When several stages are enabled, they are submitted using `afterok` dependencies.

Example:

```text
GEOGRID
   ↓ afterok
UNGRIB
   ↓ afterok
METGRID
   ↓ afterok
REAL
   ↓ afterok
WRF
```

If one stage exits unsuccessfully, the following stages do not execute.

Example controller output:

```text
[SUBMITTED] real job=9812738
[SUBMITTED] wrf  job=9812739 afterok:9812738
```

---

## 13. Monitor the Workflow

### Check all your jobs, including expected start time

```bash
squeue -u $USER -o "%.18i %.60j %.10T %.19S %.12M %.12L %.35R"
```

| Format | Column | Meaning |
|---|---|---|
| `%i` | JOBID | Slurm job ID |
| `%j` | NAME | Job name (60-character minimum field width) |
| `%T` | STATE | Job state, for example `PENDING` or `RUNNING` |
| `%S` | START_TIME | Actual start for running jobs; expected start for pending jobs when available |
| `%M` | TIME | Elapsed run time |
| `%L` | TIME_LEFT | Time remaining against the job's requested time limit |
| `%R` | NODELIST(REASON) | Pending reason, or assigned nodes for a running job |

**Important:** `%S` is only an estimate for pending jobs. An estimated time may
be unavailable (for example `N/A`) or change when priorities, dependencies, or
resources change. Slurm normally needs backfill scheduling to provide these
estimates. The `%L` field is **not** a prediction of how much longer WRF needs;
it reflects the configured Slurm walltime limit.

### Check expected starts for pending jobs only

```bash
squeue --start -u $USER
```

### Monitor selected jobs

```bash
squeue -j <job_number1>,<job_number2> -o "%.18i %.60j %.10T %.19S %.12M %.12L %.35R"
```

Example:

```bash
squeue -j 9812738,9812739 -o "%.18i %.60j %.10T %.19S %.12M %.12L %.35R"
```

### Refresh your queue view every 10 seconds

```bash
watch -n 10 'squeue -u $USER -o "%.18i %.60j %.10T %.19S %.12M %.12L %.35R"'
```

Typical states are:

```text
RUNNING
PENDING (Resources)
PENDING (Dependency)
COMPLETED
FAILED
CANCELLED
```

### Inspect the exact pending reason

```bash
scontrol show job <job_number> |  grep -E "JobState|Reason|Partition|NumNodes|NumCPUs"
```

---

## 14. Monitor WRF Output

The controller can monitor WRF automatically using:

```fortran
monitor_wrf = .true.,
monitor_level = 'timing',
```

### Timing mode

```fortran
monitor_level = 'timing',
```

shows a filtered view including lines such as:

```text
Timing for main:
SUCCESS COMPLETE WRF
FATAL
ERROR
CFL
```

### Full mode

```fortran
monitor_level = 'full',
```

shows all new lines from:

```text
rsl.error.0000
```

This changes only terminal monitoring. It does not change the WRF simulation itself.

### Manual monitoring

```bash
tail -f "$WRF_RUN_ROOT/ERA5_Galicia_2domain_20250101/ERA5_Galicia_2domain_20250101_WRF_CTRL/rsl.error.0000"
```

For a successful REAL run, look for:

```text
real_em: SUCCESS COMPLETE REAL_EM INIT
```

For a successful WRF run, look for:

```text
wrf: SUCCESS COMPLETE WRF
```

---

## 15. Cancel Jobs

Cancel one or more jobs with:

```bash
scancel <job_number1> <job_number2>
```

Example:

```bash
scancel 9812738 9812739
```

Confirm that they are gone:

```bash
squeue -j <job_number1>,<job_number2>
```

The workflow treats cancelled runs as incomplete and prevents their partial outputs from being reused as successful results.

---

## 16. Recommended Operating Procedure

For each new case:

```text
1. Choose `env_name` in each `&case` (or use legacy `select_env.sh`).
2. Create or copy a case_config.nml.
3. Modify dates, domains, forcing, physics, and Slurm resources as required.
4. Set dry_run = .true.
5. Run dry_run.sh.
6. Fix any reported configuration/reuse problems.
7. Set dry_run = .false.
8. Run run_case.sh.
9. Monitor Slurm and WRF.
10. Reuse only stages validated by the workflow.
```

Example:

```bash
cd ~/SRC/WRF-System/workflow
# Set env_name in cases/your_case.nml.
# With no env_name, first run: source ./select_env.sh baseline

bash dry_run.sh cases/your_case.nml

# After a successful dry run, set dry_run = .false. in the case file.

./run_case.sh cases/your_case.nml
```

---

## 17. Key Principle

> **A file existing does not automatically mean that it is valid for the current case.**

Reuse is accepted only when the workflow can verify that the previous output is successful and compatible with the current configuration.

This is especially important when changing:

- simulation dates;
- domain geometry;
- domain resolution;
- forcing data;
- WRF physics;
- nesting;
- MISOL/WRF-Solar configuration.


## Shared-variable validation

`&shared` is checked against the same WPS and WRF CSV schemas used for native namelist validation. A normal shared key must exist for both the selected `wps_version` and `wrf_version`; WPS-only keys belong in `&wps_*` and WRF-only keys in `&wrf_*`. `&wps_time` and `&wrf_time` define separate windows; WRF dates map to native components. `dx`/`dy` are single parent-grid values and nested spacing is derived from `parent_grid_ratio`.

## Case-local WPS geography link

The environment must define the real static geography directory through `WPS_GEOG_DIR`. Before GEOGRID runs, the workflow creates a case-local symbolic link:

```text
$WPS_CASE/WPS_GEOG -> $WPS_GEOG_DIR
```

`namelist.wps` uses:

```fortran
geog_data_path = './WPS_GEOG',
```

This keeps the path passed to GEOGRID short and allows several cases to run concurrently without copying the WPS geography database.

## Permissions and direct invocation

v1.0.0 is packaged with `run_case.sh` executable (`0755`), so an archive extracted
on CESGA with `unzip` can run directly:

```bash
cd ~/SRC/WRF-System/workflow
./run_case.sh cases/your_case.nml
```

All internal Python helpers are invoked using `python3`; internal shell
helpers run via `bash` or `source`. They require read access but not `+x`.
If you extracted on Windows first and uploaded loose files, executable mode
might have been lost: re-extract the ZIP directly on CESGA. As an alternative,
`bash run_case.sh cases/your_case.nml` works without the entrypoint's `+x`.
There is no way for a script to self-apply `chmod +x` *before* it starts.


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
