# Wind-farm inputs and verification — WRF/WPS Workflow v1.0.0

> **WRF-System Workflow**
> Developed and maintained by Mohsen Shabani  
> Contact: shabani.mohsen@outlook.com  
> Designed for the CESGA FinisTerrae III (FT3) HPC system, Galicia, Spain.  
> Copyright (c) 2026 Mohsen Shabani  
> License: MIT (`SPDX-License-Identifier: MIT`).


This is part of the **first official Workflow v1.0.0 release**. No WRF Fortran
source tree is included in this Workflow ZIP, and **this Workflow does not
modify or recompile WRF automatically**.

## 1. Which wind* files were provided to this run?

The controller creates and prints an inventory immediately before submission:

```text
$WRF_CASE/slurm/turbine_inputs_report.txt
```

It reports the source path, run destination, status, SHA256 and the exact
symlink target (if any). The report is refreshed when the REAL and WRF jobs
install runtime links. Typical status values:

- `RUN_SPECIFIC_COPY`: actual independent file recorded in `.wind_inputs.sha256`.
- `SYMLINK`: points to a file in the selected environment's `WRF_DIR/run`.
- `SYMLINK_PENDING`: default is present in `WRF_DIR/run`, but the runtime
  symlink will only be created once REAL/WRF starts.
- `UNTRACKED_LOCAL_FILE`: regular file present but without workflow provenance.
- `COPY_SHA256_MISMATCH`, `BROKEN_SYMLINK`, `WRONG_SYMLINK_TARGET`: integrity
  failure; the runtime job fails instead of running with altered inputs.

When custom files change between completed runs and archiving is enabled,
`archive/wind_inputs/<timestamp>_<unique-id>/` also preserves the preceding
`turbine_inputs_report.previous.txt` (if present).

**This inventory shows which files are made available; it does not prove
that `wrf.exe` opened the files.** Nor does it validate turbine input format.

## 2. Evidence emitted by the actual WRF executable

After `wrf.exe` exits, the Workflow checks `rsl.error.0000` and `rsl.out.0000`
for actual WRF-emitted wind-farm lines and writes:

```text
$WRF_CASE/logs/wrf/<SLURM_JOB_ID>_windfarm_read_report.txt
```

It does **not** generate `Loaded` or `Initialization completed` messages.
If the WRF source does not emit these diagnostics, the report says
`NOT OBSERVED` and does not infer success or failure of turbine-file reading.
Some official WRF builds already print Fitch-style `WINDFARM Turbine #` or
`WRF loc:` diagnostics. The reader includes these when present.

To search every MPI rank rather than rank 0 only:

```bash
cd "$WRF_CASE"
grep -Ein 'WINDFARM|wind.turbine|WRF loc:' rsl.out.* rsl.error.*
```

## 3. Optional, stronger Fortran-side logging

For a definitive trace of turbine file **opens, reads, and successful
initialization**, edit the actual WRF source used by each environment, then
recompile WRF. Add the messages at the *successful read points*, not before
an `OPEN` or based only on file existence:

```fortran
! Example patterns. Place in the appropriate WRF windfarm initialization
! routine, on the designated monitoring MPI rank after the read succeeds.
CALL wrf_message('[WINDFARM] Loaded windturbines-ll.txt')
WRITE(message,'(A,I0)') '[WINDFARM] Number of turbines = ', actual_nt
CALL wrf_message(TRIM(message))
CALL wrf_message('[WINDFARM] Loaded wind-turbine-1.tbl')
CALL wrf_message('[WINDFARM] Initialization completed')
```

`actual_nt` is a **placeholder** to be replaced with the real turbine count
variable in the selected source file. `message` must be declared sufficiently
long (or use the routine's existing message buffer); the table filename must
be taken from the **actual filename read**, not a hard-coded example. Do not
print the `Initialization completed` message until all required turbine tables
have been read and turbine arrays successfully initialized.

For **official WRF 4.7.1 with `windfarm_opt=2`**, relevant read locations
include `phys/module_wind_mav.F` near the monitoring-rank `windturbines-ll.txt`
reader and the `wind-turbine-<type>.tbl` loop. See the exact tagged source:

https://github.com/wrf-model/WRF/blob/v4.7.1/phys/module_wind_mav.F

For `windfarm_opt=1` investigate `phys/module_wind_fitch.F`. Custom ENE
variants may differ: inspect their source before patching; never apply a
4.7.1-specific edit blindly to a modified WRF 4.3.3 source tree.

**Do not print fictional quantities:** examples showing `85` turbines are
illustrative, not measurements made by the Workflow.

## 4. Reproducibility

The Workflow's report and the WRF-side trace serve different purposes:

| Report | What it proves |
|---|---|
| `turbine_inputs_report.txt` | Exact bytes made available at launch/runtime, their source and integrity |
| `<jobid>_windfarm_read_report.txt` | What the WRF executable itself actually logged |
| Fortran `Loaded` after checked reads | Confirmation the selected build opened/parsed the designated file |
| Comparison of CTRL and windfarm runs | Whether the wind-farm physics changes simulated fields |

Even a successful Fortran read report does not by itself prove the
parameterization produced nonzero momentum or TKE tendencies.
