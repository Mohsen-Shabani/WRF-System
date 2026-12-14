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
from utilities import wind_deficit_gif

# A function to create folders
def create_folder(path):
    if not os.path.exists(path):
        os.makedirs(path)
        print("Created a folder: " + path) 
    return path

cwd = os.getcwd()
print("Current working directory is: " + cwd)
path_data="/mnt/netapp2/Store_pouro/SIM_CONT_FITCH/"
turbine_coord_file = os.path.join(cwd, "wind_turbines_2023", "windturbines.txt")
farm_name_file = os.path.join(cwd, "wind_turbines_2023", "farmnames.txt")
wrfout_folder = os.path.join(path_data, "")

def deficit_animation(outdir):
    wind_speed_folder = create_folder(os.path.join(path_data,"wind_speed_contours"))
    wind_deficit_gif(
        wd = wrfout_folder,                           # Path containing the wrfout files
        prefix = "wrfout_d02",                        # Prefix for the files to be read. Domain 3 in this case
        field = "Speed",                              # Which field to plot
        start = "01-01-2023, 00:00:00",               # When to start creating contours
        end = "01-02-2023, 00:00:00",
        nc_with="wakes.nc",
        nc_no="no_wakes.nc",
        outdir=outdir,
        outname="Deficit_Velocity",
        vmin=-4, vmax=4,
        zoom=[-14.76239, 8.591553, 48.792812, 59.446945]
    )

outdir="./Deficit_NEW/"
deficit_animation(outdir)
