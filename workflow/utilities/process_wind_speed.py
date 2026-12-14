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
path_data="/mnt/netapp2/Store_pouro/SIM_CONT_FITCH/"
turbine_coord_file = os.path.join(cwd, "wind_turbines_2023", "windturbines.txt")
farm_name_file = os.path.join(cwd, "wind_turbines_2023", "farmnames.txt")
wrfout_folder = os.path.join(path_data, "")

def wake_animation():
    wind_speed_folder = create_folder(os.path.join(path_data,"wind_speed_contours"))
    windspeed_horizontal_contour(
        wd = wrfout_folder,                           # Path containing the wrfout files
        prefix = "wrfout_d02",                        # Prefix for the files to be read. Domain 3 in this case
        field = "Speed",                              # Which field to plot
        start = "01-01-2023, 00:00:00",               # When to start creating contours
        end = "01-02-2023, 00:00:00",                 # When to end creating contours
        altitude = 100.0,                             # Height of the contour plane (in meters)
        zoom = [0.25, 2, 53, 54], # Boundaries of zoom-in on farms [min_lon, max_lon, min_lat, max_lat]
        min_ws = 8,                                   # Minimum wind speed in the contours
        max_ws = 16,                                  # Maximum wind speed in the contours
        outdir = wind_speed_folder,                   # Where to save the images and the animation
        outname = "wakes"              # Name of exported animation file
    )

wake_animation()