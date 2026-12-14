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
#path_data="/mnt/netapp2/Store_pouro/SIM_CONT_FITCH/"
turbine_coord_file = os.path.join(cwd, "wind_turbines_2023", "windturbines.txt")
farm_name_file = os.path.join(cwd, "wind_turbines_2023", "farmnames.txt")
#wrfout_folder = os.path.join(path_data, "")

# Añadimos la ruta completa a wrfinput_d02
wrfinput_folder = "/mnt/netapp2/Store_pouro/SIM_CONT_FITCH/"  # misma carpeta donde están los wrfout
wrfinput_file = os.path.join(wrfinput_folder, "wrfinput_d02")

def profile_vertical_SPEEP(lat, lon, max_height, name, outdir):
    print ("Proccesing: Speed")
    vertical_profiles(
        wd = "/mnt/netapp2/Store_pouro/SIM_CONT_FITCH/",                         # Where wrfout files are stored
        prefix = "wrfout_d02",                      # Prefix for the targeted wrfout files (domain 3 here)
        start = "01-06-2023, 00:00:00",             # When to start recording wind speed
        end =   "01-07-2023, 00:00:00",               # When to end recording wind speed
        field = "Speed",                              # Name of field to be plotted
        lat = lat,                                  # Latitude of point of interest
        lon = lon,                                  # Longitude of point of interest
        maxHeight = max_height,                     # Altitude of point of interest
        outdir = outdir,                    # Where to save the generated wind speed
        outname = name+"_Speed" + "_LAT=" + str(lat) + "_LON="+str(lon) + "_MAXH="+str(max_height)         # Name of the saved file
    )

def profile_vertical_DIR(lat, lon, max_height, name, outdir):

     print ("Proccesing: DIR")

     vertical_profiles(
        wd = "/mnt/netapp2/Store_pouro/SIM_CONT_FITCH/",                         # Where wrfout files are stored
        prefix = "wrfout_d02",                      # Prefix for the targeted wrfout files (domain 3 here)
        start = "01-06-2023, 00:00:00",             # When to start recording wind speed
        end =   "01-07-2023, 00:00:00",               # When to end recording wind speed
        field = "DIR",                              # Name of field to be plotted
        lat = lat,                                  # Latitude of point of interest
        lon = lon,                                  # Longitude of point of interest
        maxHeight = max_height,                     # Altitude of point of interest
        outdir = outdir,                    # Where to save the generated wind speed
        outname = name+"_DIR" + "_LAT=" + str(lat) + "_LON="+str(lon) + "_MAXH="+str(max_height)          # Name of the saved file
    )

def profile_vertical_TKE(lat, lon, max_height, name, outdir):
     print ("Proccesing: TKE")
     vertical_profiles(
        wd = "/mnt/netapp2/Store_pouro/SIM_CONT_FITCH/",                         # Where wrfout files are stored
        prefix = "wrfout_d02",                      # Prefix for the targeted wrfout files (domain 3 here)
        start = "01-06-2023, 00:00:00",             # When to start recording wind speed
        end =   "01-07-2023, 00:00:00",               # When to end recording wind speed
        field = "TKE",                              # Name of field to be plotted
        lat = lat,                                  # Latitude of point of interest
        lon = lon,                                  # Longitude of point of interest
        maxHeight = max_height,                     # Altitude of point of interest
        outdir = outdir,                    # Where to save the generated wind speed
        outname = name+"_TKE" + "_LAT=" + str(lat) + "_LON="+str(lon) + "_MAXH="+str(max_height)          # Name of the saved file
    )

def profile_vertical_POTTEMP(lat, lon, max_height, name, outdir):
     print ("Proccesing: POTTEMP")
     vertical_profiles(
        wd = "/mnt/netapp2/Store_pouro/SIM_CONT_FITCH/",                         # Where wrfout files are stored
        prefix = "wrfout_d02",                      # Prefix for the targeted wrfout files (domain 3 here)
        start = "01-06-2023, 00:00:00",             # When to start recording wind speed
        end =   "01-07-2023, 00:00:00",               # When to end recording wind speed
        field = "POTTEMP",                              # Name of field to be plotted
        lat = lat,                                  # Latitude of point of interest
        lon = lon,                                  # Longitude of point of interest
        maxHeight = max_height,                     # Altitude of point of interest
        outdir = outdir,                    # Where to save the generated wind speed
        outname = name+"_POTTEMP" + "_LAT=" + str(lat) + "_LON="+str(lon) + "_MAXH="+str(max_height)          # Name of the saved file
    )

lat = float(sys.argv[3])
lon = float(sys.argv[2])
max_height = 10000
name = str(sys.argv[1])

outdir="PROF_VERT/"

profile_vertical_SPEEP(lat, lon, max_height, name, outdir)
profile_vertical_TKE(lat, lon, max_height,name, outdir)
profile_vertical_POTTEMP(lat, lon, max_height,name, outdir)
profile_vertical_DIR(lat, lon, max_height, name, outdir)

