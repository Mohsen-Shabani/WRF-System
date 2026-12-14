# =============================================================================
# WRF-System Workflow
# Developed and maintained by Mohsen Shabani
# Contact: shabani.mohsen@outlook.com
# Designed for the CESGA FinisTerrae III (FT3) HPC system, Galicia, Spain.
#
# Copyright (c) 2026 Mohsen Shabani
# SPDX-License-Identifier: MIT
# =============================================================================


import os
import glob
import argparse
import csv
import time
import numpy as np
from netCDF4 import Dataset


def main():

    # Command-line arguments
    parser = argparse.ArgumentParser(
        description="Check total wind farm power directly from WRF outputs."
    )

    parser.add_argument(
        "paths",
        nargs="+",
        help="WRF file, wildcard pattern, or directory"
    )

    parser.add_argument(
        "--domain",
        default="d02",
        help="WRF domain (default: d02)"
    )

    parser.add_argument(
        "--nturbines",
        type=int,
        default=404,
        help="Number of turbines (default: 404)"
    )

    parser.add_argument(
        "--rated-power",
        type=float,
        default=15.0,
        help="Rated power per turbine in MW (default: 15)"
    )

    parser.add_argument(
        "--out",
        default=None,
        help="Output directory (default: WRF file directory)"
    )

    args = parser.parse_args()

    if args.nturbines <= 0 or args.rated_power <= 0:
        parser.error("Turbine count and rated power must be positive.")

    # Identify input files
    files = []

    for path in args.paths:

        if os.path.isdir(path):

            files.extend(
                glob.glob(
                    os.path.join(
                        path, f"wrfout_{args.domain}_*"
                    )
                )
            )

        else:

            files.extend(glob.glob(path))

    files = sorted(set(
        os.path.abspath(f)
        for f in files
        if os.path.isfile(f)
    ))

    if not files:
        raise FileNotFoundError("No WRF output files found.")

    # Output directory
    if args.out is None:
        output_dir = os.path.dirname(files[0])
    else:
        output_dir = os.path.abspath(args.out)

    os.makedirs(output_dir, exist_ok=True)

    # Installed capacity
    installed_capacity = (
        args.nturbines * args.rated_power
    )

    total_files = len(files)

    print("\n========== WRF POWER CHECK ==========")
    print(f"Number of files: {total_files}")
    print(f"Number of turbines: {args.nturbines}")
    print(f"Rated power per turbine: {args.rated_power:.2f} MW")
    print(f"Installed capacity: {installed_capacity:.2f} MW")
    print(f"Output directory: {output_dir}")
    print("=====================================\n")

    # Initialize statistics
    maximum_power = -np.inf
    minimum_power = np.inf
    maximum_file = None
    maximum_record = None
    exceedance_count = 0

    records = []

    start_timer = time.perf_counter()

    # Process WRF files
    for counter, file in enumerate(files, start=1):

        with Dataset(file, "r") as nc:

            if "POWER" not in nc.variables:
                raise KeyError(f"POWER not found in {file}")

            var = nc.variables["POWER"]

            units = getattr(var, "units", "Unknown")

            if counter == 1:

                print("Variable:", var.name)
                print("Units:", units)
                print("Dimensions:", var.dimensions)
                print("Shape:", var.shape)
                print("-" * 70)

            # Check units
            if units.strip().lower() not in (
                "w", "watt", "watts"
            ):
                raise ValueError(
                    f"Unexpected POWER units: {units}"
                )

            if var.dimensions != (
                "Time", "south_north", "west_east"
            ):
                raise ValueError(
                    f"Unexpected POWER dimensions: {var.dimensions}"
                )

            # Process every time record in the file
            for it in range(var.shape[0]):

                power = np.ma.asarray(
                    var[it], dtype=np.float64
                )

                if np.ma.count_masked(power) > 0:
                    raise ValueError(
                        f"Masked POWER values in {file}"
                    )

                if not np.all(np.isfinite(power)):
                    raise ValueError(
                        f"Invalid POWER values in {file}"
                    )

                # Direct total power from WRF (W to MW)
                total_power = float(
                    np.sum(power, dtype=np.float64)
                ) / 1e6

                max_cell_power = float(
                    np.max(power)
                ) / 1e6

                min_cell_power = float(
                    np.min(power)
                ) / 1e6

                active_cells = int(
                    np.count_nonzero(power > 0)
                )

                # Power relative to installed capacity
                capacity_percentage = (
                    100.0 * total_power / installed_capacity
                )

                # Check rated capacity
                exceeds_capacity = (
                    total_power > installed_capacity
                )

                if exceeds_capacity:
                    exceedance_count += 1

                # Update statistics
                if total_power > maximum_power:

                    maximum_power = total_power
                    maximum_file = file
                    maximum_record = it

                minimum_power = min(
                    minimum_power, total_power
                )

                # Extract WRF timestamp
                timestamp = os.path.basename(file)

                if "Times" in nc.variables:
                    timestamp = (
                        nc.variables["Times"][it]
                        .tobytes()
                        .decode("ascii")
                        .strip("\x00 ")
                    )

                # Store results
                records.append([
                    timestamp,
                    os.path.basename(file),
                    it,
                    total_power,
                    min_cell_power,
                    max_cell_power,
                    active_cells,
                    capacity_percentage,
                    exceeds_capacity
                ])

                # Progress information
                elapsed = (
                    time.perf_counter() - start_timer
                )

                progress = (
                    100.0 * counter / total_files
                )

                eta = (
                    elapsed / counter
                ) * (total_files - counter)

                flag = (
                    "WARNING: Above rated capacity"
                    if exceeds_capacity else ""
                )

                print(
                    f"[{counter}/{total_files}] "
                    f"{timestamp} | "
                    f"Power: {total_power:.2f} MW | "
                    f"Capacity: {capacity_percentage:.2f}% | "
                    f"Progress: {progress:.2f}% | "
                    f"ETA: {eta / 60:.2f} min | "
                    f"{flag}",
                    flush=True
                )

    if not records:
        raise ValueError("No POWER records were processed.")

    # Export CSV
    output_file = os.path.join(
        output_dir,
        f"check_power_{args.domain}.csv"
    )

    with open(output_file, "w", newline="") as f:

        writer = csv.writer(f)

        writer.writerow([
            "Time",
            "WRF_File",
            "Record_Index",
            "Total_POWER_MW",
            "Min_Cell_POWER_MW",
            "Max_Cell_POWER_MW",
            "Active_Cells",
            "Capacity_Percentage",
            "Exceeds_Rated_Capacity"
        ])

        writer.writerows(records)

    # Final statistics
    total_powers = np.array([
        row[3] for row in records
    ])

    mean_power = np.mean(total_powers)

    elapsed = time.perf_counter() - start_timer

    print("\n========== FINAL SUMMARY ==========")

    print(f"Processed files: {total_files}")
    print(f"Processed records: {len(records)}")

    print(f"Installed capacity: {installed_capacity:.2f} MW")

    print(f"Mean power: {mean_power:.2f} MW")
    print(f"Minimum power: {minimum_power:.2f} MW")
    print(f"Maximum power: {maximum_power:.2f} MW")

    print(
        f"Mean capacity percentage: "
        f"{100 * mean_power / installed_capacity:.2f}%"
    )

    print(
        f"Maximum capacity percentage: "
        f"{100 * maximum_power / installed_capacity:.2f}%"
    )

    print(f"Number of exceedances: {exceedance_count}")

    print(
        f"Exceedance percentage: "
        f"{100 * exceedance_count / len(records):.2f}%"
    )

    print(f"Maximum power file: {maximum_file}")
    print(f"Maximum power record: {maximum_record}")

    print(f"Processing time: {elapsed / 60:.2f} min")

    print(f"Output CSV: {output_file}")

    print("===================================")


if __name__ == "__main__":
    main()
