# =============================================================================
# WRF-System Workflow
# Developed and maintained by Mohsen Shabani
# Contact: shabani.mohsen@outlook.com
# Designed for the CESGA FinisTerrae III (FT3) HPC system, Galicia, Spain.
#
# Copyright (c) 2026 Mohsen Shabani
# SPDX-License-Identifier: MIT
# =============================================================================

import numpy as np
import os, sys
from utilities import read_all_turbine_power_curves
from utilities import check_turbine_types
from utilities import power_time_series
from utilities import windspeed_horizontal_contour
from utilities import vertical_profiles

# A function to create folders
def create_folder(path):
    if not os.path.exists(path):
        os.makedirs(path)
        print("Created a folder: " + path) 
    return path

cwd = os.getcwd()
print("Current working directory is: " + cwd)
path_data = "/mnt/lustre/scratch/nlsas/home/cesga/mshabani/WRF-System-Storage/RUNS/WTFarm-CSIC-2D/WTFarm-CSIC-2D_WRF_NW01-471-NwSD-FB0-NDG60min-FG0/"

# Define input files and directories
turbine_coord_file = os.path.join(path_data, "windturbines.txt")
farm_name_file = os.path.join(path_data, "farmnames.txt")
wrfout_folder = path_data

# Read all turbine power curves
turbine_curves = read_all_turbine_power_curves(path_data)

# Check turbine types and available power curves
unique_types, turbine_counts = check_turbine_types(turbine_coord_file, turbine_curves)





def serie_1():

    # Create a folder for results
    results_folder = create_folder(os.path.join(path_data,"results"))
    power_time_series(
        wd = wrfout_folder,                   # Path containing wrfout files
        start = "01-06-2023, 00:00:00",       # When to start recording power time series
        end = "01-06-2023, 23:50:00",         # When to end recording power time series
        prefix = "wrfout_d02",                # The prefix of wrfout files
        coords_file = turbine_coord_file,     # The turbines coordinates file
        farmnames_file = farm_name_file,      # Farms' names file
        outdir = results_folder,              # Where to export results
        outname = "power_generation_monthly_JUN"          # Name of exported file
    )

def serie_2():

    # Create a folder for results
    results_folder = create_folder(os.path.join(path_data,"results"))
    power_time_series(
        wd = wrfout_folder,                   # Path containing wrfout files
        start = "01-07-2023, 00:00:00",       # When to start recording power time series
        end = "01-08-2023, 00:00:00",         # When to end recording power time series
        prefix = "wrfout_d02",                # The prefix of wrfout files
        coords_file = turbine_coord_file,     # The turbines coordinates file
        farmnames_file = farm_name_file,      # Farms' names file
        outdir = results_folder,              # Where to export results
        outname = "power_generation_monthly_JUL"          # Name of exported file
    )

def serie_3():

    # Create a folder for results
    results_folder = create_folder(os.path.join(path_data,"results"))
    power_time_series(
        wd = wrfout_folder,                   # Path containing wrfout files
        start = "01-09-2023, 00:00:00",       # When to start recording power time series
        end = "01-10-2023, 00:00:00",         # When to end recording power time series
        prefix = "wrfout_d02",                # The prefix of wrfout files
        coords_file = turbine_coord_file,     # The turbines coordinates file
        farmnames_file = farm_name_file,      # Farms' names file
        outdir = results_folder,              # Where to export results
        outname = "power_generation_monthly_SEP"          # Name of exported file
    )


def serie_4():

    # Create a folder for results
    results_folder = create_folder(os.path.join(path_data,"PostP-results"))
    power_time_series(
        wd = wrfout_folder,                   # Path containing wrfout files
        start = "01-01-2025, 00:00:00",       # When to start recording power time series
        end = "30-01-2025, 00:00:00",         # When to end recording power time series
        prefix = "wrfout_d02",                # The prefix of wrfout files
        coords_file = turbine_coord_file,     # The turbines coordinates file
        farmnames_file = farm_name_file,      # Farms' names file
        outdir = results_folder,              # Where to export results
        outname = "power_generation_monthly_ENE"          # Name of exported file
    )


# serie_1()
#serie_2()
#serie_3()
serie_4()
