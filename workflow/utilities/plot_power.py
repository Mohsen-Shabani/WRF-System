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
import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

from utilities import read_turbine_coords
from utilities import read_farm_names
from utilities import read_all_turbine_power_curves


# ==================================================
# USER SETTINGS
# ==================================================

path_data = "/mnt/lustre/scratch/nlsas/home/cesga/mshabani/WRF-System-Storage/RUNS/WTFarm-CSIC-2D/WTFarm-CSIC-2D_WRF_NW01-471-NwSD-FB0-NDG60min-FG0/"

path_csv = csv_file = os.path.join(path_data, "PostP-results")
name = "power_generation_monthly_ENE"

csv_name = name + ".csv"

csv_file = os.path.join(path_csv, csv_name)

output_folder = os.path.join(path_csv, name)

dpi = 300

show_rated_power = True

# Show individual rated capacities in the combined plot
show_rated_power_combined = True

# Turbine input files
turbine_coord_file = os.path.join(
    path_data, "windturbines.txt"
)

farm_name_file = os.path.join(
    path_data, "farmnames.txt"
)

# Create output folder
os.makedirs(output_folder, exist_ok=True)

print(f"Input CSV: {csv_file}")
print(f"Output folder: {output_folder}")


# ==================================================
# 1. READ CSV
# ==================================================

if not os.path.isfile(csv_file):
    raise FileNotFoundError(
        f"CSV file not found: {csv_file}"
    )

df = pd.read_csv(csv_file)

# Remove empty columns
df = df.loc[:, ~df.columns.str.startswith("Unnamed")]
df.columns = df.columns.str.strip()

# Identify time and wind farm columns
time_column = df.columns[0]

farm_columns = [
    col for col in df.columns[1:]
    if "(MW)" in col and "total" not in col.lower()
]

if not farm_columns:
    raise ValueError("No wind farm power columns found.")

# Convert to numeric values
df = df.apply(pd.to_numeric, errors="coerce")

df = df.dropna(subset=[time_column])
df = df.sort_values(time_column)

if df.empty:
    raise ValueError("No valid time records found.")

if df[time_column].duplicated().any():
    raise ValueError("Duplicate time records found.")

time = df[time_column].to_numpy()

farm_names = [
    farm.replace("(MW)", "").strip()
    for farm in farm_columns
]

print(f"\nNumber of wind farms: {len(farm_columns)}")
print(f"Number of time records: {len(df)}")


# ==================================================
# 2. READ TURBINE INFORMATION
# ==================================================

turbine_curves = read_all_turbine_power_curves(
    path_data
)

farm_names_input = [
    farm.strip()
    for farm in read_farm_names(farm_name_file)
]

_, _, turbine_types, farm_indices = read_turbine_coords(
    turbine_coord_file
)


# ==================================================
# 3. CALCULATE RATED CAPACITY
# ==================================================

rated_capacity = {
    farm: 0.0 for farm in farm_names_input
}

turbine_count = {
    farm: 0 for farm in farm_names_input
}

for turbine_type, farm_index in zip(
    turbine_types, farm_indices
):

    if not 1 <= farm_index <= len(farm_names_input):
        raise ValueError(
            f"Invalid farm index: {farm_index}"
        )

    if turbine_type not in turbine_curves:
        raise ValueError(
            f"Missing turbine curve for type {turbine_type}"
        )

    farm_name = farm_names_input[farm_index - 1]

    # Convert rated power from W to MW
    turbine_rated_power = (
        turbine_curves[turbine_type]["rated_power"] / 1e6
    )

    rated_capacity[farm_name] += turbine_rated_power

    turbine_count[farm_name] += 1


# Check consistency between CSV and farmnames.txt
for farm in farm_names:

    if farm not in rated_capacity:
        raise ValueError(
            f"Wind farm '{farm}' not found in farmnames.txt"
        )

# Total rated capacity of farms included in the CSV
total_rated_capacity = sum(
    rated_capacity[farm] for farm in farm_names
)

total_turbines = sum(
    turbine_count[farm] for farm in farm_names
)

print("\n========== RATED CAPACITY ==========")

for farm in farm_names:

    print(
        f"{farm:20s} | "
        f"Turbines: {turbine_count[farm]:4d} | "
        f"Rated capacity: {rated_capacity[farm]:10.2f} MW"
    )

print("-" * 65)
print(f"Total turbines: {total_turbines}")
print(f"Total rated capacity: {total_rated_capacity:.2f} MW")
print("====================================\n")


# ==================================================
# 4. COMMON PLOT SETTINGS
# ==================================================

def format_plot(ax, title, ylabel="Power (MW)"):

    ax.set_xlabel("Time (hours)", fontsize=14)

    ax.set_ylabel(ylabel, fontsize=14)

    ax.set_title(title, fontsize=16)

    ax.tick_params(axis="both", labelsize=12)

    ax.grid(
        True,
        linestyle="--",
        alpha=0.3
    )

    ax.set_xlim(time.min(), time.max())

    ax.set_ylim(bottom=0)


def save_plot(fig, filename):

    output_file = os.path.join(
        output_folder, filename
    )

    fig.tight_layout()

    fig.savefig(
        output_file,
        dpi=dpi,
        bbox_inches="tight"
    )

    plt.close(fig)

    print(f"Saved: {output_file}")


# Assign consistent colors to wind farms
cmap = plt.get_cmap("tab20")

farm_colors = {
    farm: cmap(i % cmap.N)
    for i, farm in enumerate(farm_names)
}


# ==================================================
# 5. ALL WIND FARMS IN ONE PLOT
# ==================================================

fig, ax = plt.subplots(figsize=(16, 7))

for farm, farm_name in zip(farm_columns, farm_names):

    color = farm_colors[farm_name]

    ax.plot(
        time,
        df[farm],
        color=color,
        linewidth=1.2,
        label=farm_name
    )

    # Rated capacity of each wind farm
    if show_rated_power and show_rated_power_combined:

        ax.axhline(
            y=rated_capacity[farm_name],
            color=color,
            linestyle="--",
            linewidth=1.0,
            alpha=0.7
        )

format_plot(
    ax,
    "Wind Farm Power Generation"
)

ax.legend(
    loc="upper center",
    bbox_to_anchor=(0.5, -0.15),
    ncol=4,
    fontsize=11,
    frameon=False
)

save_plot(fig, "01_all_wind_farms.png")


# ==================================================
# 6. INDIVIDUAL WIND FARM PLOTS
# ==================================================

for farm, farm_name in zip(farm_columns, farm_names):

    capacity = rated_capacity[farm_name]

    fig, ax = plt.subplots(figsize=(14, 5))

    ax.plot(
        time,
        df[farm],
        color=farm_colors[farm_name],
        linewidth=1.2,
        label="WRF power"
    )

    # Rated capacity
    if show_rated_power:

        ax.axhline(
            y=capacity,
            color="red",
            linestyle="--",
            linewidth=1.5,
            label=f"Rated capacity ({capacity:.1f} MW)"
        )

    format_plot(
        ax,
        f"{farm_name} - Power Generation"
    )

    ax.legend(loc="best")

    safe_name = farm_name.replace(
        " ", "_"
    ).replace("/", "_")

    save_plot(
        fig,
        f"{safe_name}.png"
    )


# ==================================================
# 7. TOTAL POWER GENERATION
# ==================================================

total_power = df[farm_columns].sum(
    axis=1,
    min_count=len(farm_columns)
)

fig, ax = plt.subplots(figsize=(16, 6))

ax.plot(
    time,
    total_power,
    color="black",
    linewidth=1.5,
    label="Total WRF power"
)

if show_rated_power:

    ax.axhline(
        y=total_rated_capacity,
        color="red",
        linestyle="--",
        linewidth=1.5,
        label=(
            f"Total rated capacity "
            f"({total_rated_capacity:.1f} MW)"
        )
    )

format_plot(
    ax,
    "Total Wind Farm Power Generation"
)

ax.legend(loc="best")

save_plot(fig, "02_total_power.png")


# ==================================================
# 8. MEAN POWER VS RATED CAPACITY
# ==================================================

mean_power = df[farm_columns].mean()

capacities = np.array([
    rated_capacity[farm]
    for farm in farm_names
])

x = np.arange(len(farm_names))
width = 0.35

fig, ax = plt.subplots(figsize=(12, 6))

# Mean power bars
bars_mean = ax.bar(
    x - width / 2 if show_rated_power else x,
    mean_power.values,
    width,
    label="Mean WRF power"
)

# Add values above mean power bars
ax.bar_label(
    bars_mean,
    fmt="%.1f",
    padding=4,
    fontsize=10
)

# Rated capacity bars
if show_rated_power:

    bars_rated = ax.bar(
        x + width / 2,
        capacities,
        width,
        label="Rated capacity",
        alpha=0.6
    )

    # Add values above rated capacity bars
    ax.bar_label(
        bars_rated,
        fmt="%.1f",
        padding=4,
        fontsize=10
    )

ax.set_xticks(x)

ax.set_xticklabels(
    farm_names,
    rotation=45,
    ha="right"
)

ax.set_xlabel("Wind farm", fontsize=14)
ax.set_ylabel("Power (MW)", fontsize=14)
ax.set_title("Mean Power vs Rated Capacity", fontsize=16)

ax.grid(axis="y", linestyle="--", alpha=0.3)

# Add extra space above bars for numerical labels
ax.margins(y=0.15)

ax.legend()

save_plot(fig, "03_mean_power.png")


# ==================================================
# 9. CUMULATIVE ENERGY
# ==================================================

def calculate_cumulative_energy(power, time):

    power = np.asarray(power, dtype=float)

    dt = np.diff(time)

    # Trapezoidal integration
    # Power (MW) x Time (h) = Energy (MWh)
    energy = (
        0.5 * (power[1:] + power[:-1]) * dt
    )

    cumulative_energy = np.concatenate(
        ([0.0], np.cumsum(energy))
    )

    # Convert MWh to GWh
    return cumulative_energy / 1000.0


cumulative_energy = calculate_cumulative_energy(
    total_power.to_numpy(),
    time
)

fig, ax = plt.subplots(figsize=(16, 6))

ax.plot(
    time,
    cumulative_energy,
    color="black",
    linewidth=1.5,
    label="WRF cumulative energy"
)

# Maximum theoretical cumulative energy
if show_rated_power:

    theoretical_energy = (
        total_rated_capacity * (time - time[0])
    ) / 1000.0

    ax.plot(
        time,
        theoretical_energy,
        color="red",
        linestyle="--",
        linewidth=1.5,
        label="Maximum theoretical energy"
    )

format_plot(
    ax,
    "Cumulative Energy Production",
    ylabel="Energy (GWh)"
)

ax.legend()

save_plot(fig, "04_cumulative_energy.png")


# ==================================================
# 10. CAPACITY FACTOR TIME SERIES
# ==================================================

fig, ax = plt.subplots(figsize=(16, 7))

for farm, farm_name in zip(farm_columns, farm_names):

    capacity = rated_capacity[farm_name]

    if capacity <= 0:
        continue

    capacity_factor = (
        100.0 * df[farm] / capacity
    )

    ax.plot(
        time,
        capacity_factor,
        color=farm_colors[farm_name],
        linewidth=1.2,
        label=farm_name
    )

if show_rated_power:

    ax.axhline(
        y=100.0,
        color="red",
        linestyle="--",
        linewidth=1.5,
        label="Rated capacity (100%)"
    )

format_plot(
    ax,
    "Wind Farm Power Relative to Rated Capacity",
    ylabel="Capacity factor (%)"
)

ax.legend(
    loc="upper center",
    bbox_to_anchor=(0.5, -0.15),
    ncol=4,
    fontsize=11,
    frameon=False
)

save_plot(fig, "05_capacity_factor.png")


# ==================================================
# 11. MEAN CAPACITY FACTOR
# ==================================================

mean_capacity_factor = np.divide(
    100.0 * mean_power.values,
    capacities,
    out=np.full(len(capacities), np.nan),
    where=capacities > 0
)

fig, ax = plt.subplots(figsize=(12, 6))

ax.bar(
    farm_names,
    mean_capacity_factor
)

if show_rated_power:

    ax.axhline(
        y=100.0,
        color="red",
        linestyle="--",
        linewidth=1.5,
        label="Rated capacity (100%)"
    )

ax.set_xlabel("Wind farm", fontsize=14)

ax.set_ylabel("Mean capacity factor (%)", fontsize=14)

ax.set_title(
    "Mean Capacity Factor by Wind Farm",
    fontsize=16
)

ax.tick_params(axis="x", rotation=45)

ax.grid(
    axis="y",
    linestyle="--",
    alpha=0.3
)

ax.legend() if show_rated_power else None

save_plot(fig, "06_mean_capacity_factor.png")


# ==================================================
# 12. CALCULATE WIND FARM STATISTICS
# ==================================================

statistics = []

print("\n========== WIND FARM STATISTICS ==========")

for farm, farm_name in zip(farm_columns, farm_names):

    capacity = rated_capacity[farm_name]

    power = df[farm]

    mean_value = power.mean()
    max_value = power.max()
    min_value = power.min()

    valid_records = int(power.notna().sum())

    exceedance_count = int(
        (power > capacity).sum()
    )

    exceedance_percentage = (
        100.0 * exceedance_count / valid_records
        if valid_records > 0 else np.nan
    )

    mean_cf = (
        100.0 * mean_value / capacity
        if capacity > 0 else np.nan
    )

    max_cf = (
        100.0 * max_value / capacity
        if capacity > 0 else np.nan
    )

    farm_energy = calculate_cumulative_energy(
        power.to_numpy(),
        time
    )[-1]

    statistics.append({

        "Wind_Farm": farm_name,

        "Number_of_Turbines": turbine_count[farm_name],

        "Rated_Capacity_MW": capacity,

        "Mean_Power_MW": mean_value,

        "Maximum_Power_MW": max_value,

        "Minimum_Power_MW": min_value,

        "Mean_Capacity_Factor_percent": mean_cf,

        "Maximum_Capacity_Factor_percent": max_cf,

        "Total_Energy_GWh": farm_energy,

        "Valid_Records": valid_records,

        "Exceedance_Count": exceedance_count,

        "Exceedance_Percentage": exceedance_percentage

    })

    print(
        f"{farm_name:20s} | "
        f"Rated: {capacity:8.2f} MW | "
        f"Mean: {mean_value:8.2f} MW | "
        f"Max: {max_value:8.2f} MW | "
        f"CF: {mean_cf:6.2f}% | "
        f"Exceedances: {exceedance_count}"
    )


# ==================================================
# 13. ADD TOTAL STATISTICS
# ==================================================

total_exceedance = int(
    (total_power > total_rated_capacity).sum()
)

total_valid_records = int(total_power.notna().sum())

statistics.append({

    "Wind_Farm": "TOTAL",

    "Number_of_Turbines": total_turbines,

    "Rated_Capacity_MW": total_rated_capacity,

    "Mean_Power_MW": total_power.mean(),

    "Maximum_Power_MW": total_power.max(),

    "Minimum_Power_MW": total_power.min(),

    "Mean_Capacity_Factor_percent": (
        100.0 * total_power.mean() / total_rated_capacity
        if total_rated_capacity > 0 else np.nan
    ),

    "Maximum_Capacity_Factor_percent": (
        100.0 * total_power.max() / total_rated_capacity
        if total_rated_capacity > 0 else np.nan
    ),

    "Total_Energy_GWh": cumulative_energy[-1],

    "Valid_Records": total_valid_records,

    "Exceedance_Count": total_exceedance,

    "Exceedance_Percentage": (
        100.0 * total_exceedance / total_valid_records
        if total_valid_records > 0 else np.nan
    )

})


# ==================================================
# 14. EXPORT STATISTICS TO CSV
# ==================================================

statistics_df = pd.DataFrame(statistics)

statistics_file = os.path.join(
    output_folder,
    "wind_farm_statistics.csv"
)

statistics_df.to_csv(
    statistics_file,
    index=False,
    float_format="%.5f"
)

print(f"\nStatistics saved: {statistics_file}")


# ==================================================
# 15. FINAL SUMMARY
# ==================================================

print("\n========== FINAL SUMMARY ==========")

print(f"Number of wind farms: {len(farm_columns)}")

print(f"Total turbines: {total_turbines}")

print(f"Time records: {len(df)}")

print(f"Duration: {time[-1] - time[0]:.2f} hours")

print(f"Total rated capacity: {total_rated_capacity:.2f} MW")

print(f"Mean total power: {total_power.mean():.2f} MW")

print(f"Maximum total power: {total_power.max():.2f} MW")

print(f"Minimum total power: {total_power.min():.2f} MW")

print(f"Total energy: {cumulative_energy[-1]:.2f} GWh")

if total_rated_capacity > 0:

    print(
        f"Mean capacity factor: "
        f"{100 * total_power.mean() / total_rated_capacity:.2f}%"
    )

    print(
        f"Maximum capacity factor: "
        f"{100 * total_power.max() / total_rated_capacity:.2f}%"
    )

print(f"Number of capacity exceedances: {total_exceedance}")

print(f"Output folder: {output_folder}")

print("===================================")

print("All plots generated successfully.")
