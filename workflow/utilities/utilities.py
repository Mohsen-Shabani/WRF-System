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
import math
# import matplotlib
import matplotlib.pyplot as plt
import os
from netCDF4 import Dataset	
from wrf import to_np, getvar, latlon_coords, interplevel, destagger, tk
from wrf import ll_to_xy
import cartopy.crs as crs
import cartopy.feature as cfeature
import imageio
import time as timer
import glob
import re

class timeInstant:
    year = int
    month = int
    day = int
    hour = int
    min = int
    sec = int

    def __init__(self,*args):
        if len(args) > 1:
            self.year = int(args[0])
            self.month = int(args[1])
            self.day = int(args[2])
            self.hour = int(args[3])
            self.min = int(args[4])
            self.sec = int(args[5])
        else:
            splitdata = splitline(args[0],",")
            time1 = splitline(splitdata[0],"-")
            time2 = splitline(splitdata[1],":")
            self.year = int(time1[2])
            self.month = int(time1[1])
            self.day = int(time1[0])
            self.hour = int(time2[0])
            self.min = int(time2[1])
            self.sec = int(time2[2])

    def __sub__(self, other):
        return daysApart(self, other) * 24 + \
               self.hour - other.hour + \
               (self.min - other.min) / 60.0 + \
               (self.sec - other.sec) / 3600.0

    def __gt__(self, other):
        if self.year != other.year: return self.year > other.year
        elif self.month != other.month: return self.month > other.month 
        elif self.day != other.day: return self.day > other.day 
        elif self.hour != other.hour: return self.hour > other.hour 
        elif self.min != other.min: return self.min > other.min 
        elif self.sec != other.sec: return self.sec > other.sec 
        elif self.month != other.month: return self.month > other.month 
        else: return False

    def __lt__(self, other):
        if self.year != other.year: return self.year < other.year
        elif self.month != other.month: return self.month < other.month 
        elif self.day != other.day: return self.day < other.day 
        elif self.hour != other.hour: return self.hour < other.hour 
        elif self.min != other.min: return self.min < other.min 
        elif self.sec != other.sec: return self.sec < other.sec 
        elif self.month != other.month: return self.month < other.month 
        else: return False

    def __eq__(self, other):
        return (self.year == other.year and
                self.month == other.month and
                self.day == other.day and
                self.hour == other.hour and
                self.min == other.min and
                self.sec == other.sec)

    def copy(self):
        return timeInstant(self.year,self.month,self.day,self.hour,self.min,self.sec)

    def after(self, year=0, month=0, day=0, hour=0, min=0, sec=0):
        other = self.copy()
        other.year += year
        other.month += month
        other.day += day
        other.hour += hour
        other.min += min
        other.sec += sec 
        return other

    def addDay(self):
        self.day += 1
        dpm = daysPerMonth(self.month, self.year)
        if self.day > dpm:
            # increment month and adjust day
            self.month += 1
            self.day -= dpm

        if self.month > 12:
            # increment year and adjust month
            self.year += 1
            self.month -= 12
            
def startIdentifier():
    return "Start"

def endIdentifier():
    return "End"

class timeInterval:
    start = timeInstant
    end = timeInstant
    name = ""

    def __init__(self,name,start,end):
        self.name = name
        self.start = timeInstant(start)
        self.end = timeInstant(end)

    def within(self,instant):
        #return (self.start < instant < self.end) or (self.start == instant) or (self.end == instant)
        return (self.start < instant < self.end) or (self.end == instant) 

    def copy(self):
        return timeInterval(self.start,self.end,self.name)

def daysApart(ins1, ins2):
    if ins1 < ins2:
        small = ins1.copy()
        big = ins2.copy()
        s = -1
    else:
        small = ins2.copy()
        big = ins1.copy()
        s = 1
    small.hour = 0
    small.min = 0
    small.sec = 0
    big.hour = 0
    big.min = 0
    big.sec = 0
    ndays = 0

    while small < big:
        ndays += 1
        small.addDay()
    return ndays * s   

def singleFrameTurbineFieldStats(file, stored_ijk, field, wf_indices, num_windfarms):

    blank = -1000000
    windFarmPowerCells = [[] for k in range(num_windfarms)]
    mins = []
    maxs = []
    avgs = []
    stds = []
    tots = []

    singlePowerField = to_np(getvar(Dataset(file), field))
    
    if len(stored_ijk) == 0:
        if singlePowerField.ndim == 2:
            for i in range(singlePowerField.shape[0]):
                for j in range(singlePowerField.shape[1]):
                    if singlePowerField[i,j] == blank: continue
                    stored_ijk.append([i,j])
        elif singlePowerField.ndim == 3:
            for k in range(singlePowerField.shape[0]):
                filledFloor = False
                for i in range(singlePowerField.shape[1]):
                    for j in range(singlePowerField.shape[2]):
                        if singlePowerField[k,i,j] == blank: continue
                        stored_ijk.append([i,j,k])
                        filledFloor = True
                # break whenever you face a whole z level with zeros
                if not filledFloor: break

    for ijk in stored_ijk:
        i = ijk[0]
        j = ijk[1]
        if singlePowerField.ndim == 2: val = singlePowerField[i,j]
        elif singlePowerField.ndim == 3:
            k = ijk[2]
            val = singlePowerField[k,i,j]

        if val < 0: wfIndex = wf_indices[int(abs(val)) - 1] - 1
        else: windFarmPowerCells[wfIndex].append(val)
    
    for k in range(num_windfarms):
        if len(windFarmPowerCells[k]) == 0:
            mins.append(0)
            maxs.append(0)
            avgs.append(0)
            stds.append(0)
            tots.append(0)
        else:
            mins.append(np.min(windFarmPowerCells[k]))
            maxs.append(np.max(windFarmPowerCells[k]))
            avgs.append(np.mean(windFarmPowerCells[k]))
            stds.append(np.std(windFarmPowerCells[k]))
            tots.append(np.sum(windFarmPowerCells[k]))

    return mins, maxs, avgs, stds, tots, stored_ijk, windFarmPowerCells

#def listFiles(wd):
#    return [wd + "/" + f for f in os.listdir(wd) if os.path.isfile(os.path.join(wd, f))]

def listFiles(wd):
    list_files = [wd + "/" + f for f in os.listdir(wd) if os.path.isfile(os.path.join(wd, f))]
    list_files.sort()
    return list_files

def filename(file):
    return splitline(file, "/")[-1]

def select(files, base):
    selected = []
    for file in files:
        try: splitname = splitline(filename(file),"_")
        except: continue
        if len(splitname) == 1: continue
        if splitname[0] + "_" + splitname[1] == base: selected.append(file)
    return selected

def selectTimeFrames(files, interval):
    return [file for file in files if interval.within(wrfoutToTimeInstance(filename(file)))]

def wrfoutToTimeInstance(file):
    splitname = splitline(file,"_")
    time1 = splitline(splitname[-2], "-")
    time2 = splitline(splitname[-1], ":")
    return timeInstant(int(time1[0]), int(time1[1]), int(time1[2]),
                    int(time2[0]), int(time2[1]), int(time2[2]))
    
def fileToHour(file, start):

    s1 = splitline(splitline(file,"/")[-1], "_")
    s2 = splitline(s1[-2], "-")
    return timeInstant(s2[2] + "-" + s2[1] + "-" + s2[0] + ", " + s1[-1]) - start

def zStagFields():
    return [qvTransportName(), qsName(), qbName(), qdName()]

def turbinePowerFieldname():
    return "power".upper()

def turbineSpeedFieldname():
    return "turbineWS".upper()

def powerfieldName():
    return "power".upper()

def q2BudgetFields():
    return [qvTransportName(), qsName(), qbName(), qdName(), qtName()]

def qvTransportName():
    return "qwt".upper()

def qsName():
    return "qshear".upper()

def qbName():
    return "qbuoy".upper()

def qdName():
    return "qdiss".upper()

def qtName():
    return "qtend".upper()

def uname():
    return "ua"

def vname():
    return "va"

def speed10Name():
    return "SPEED10"

def speedName():
    return "Speed"

def tkename():
    return "TKE"

def tiname():
    return "TI"

def qkeName():
    return "QKE"

def directionName():
    return "DIR"

def wrfinputfilename():
    return "wrfinputFile"

def tempName():
    return "Temp"

def TperturbName():
    return "T"

def pressureName():
    return "P"

def basePressureName():
    return "PB"

def maskName():
    return "XLAND"

def mtendName():
    return "MTEND"

def utendname():
    return "UTEND"

def vtendname():
    return "VTEND"

def t2Name():
    return "T2"
    
def gravity():
    return 9.81
    
def qvname():
    return "QVAPOR"

def qcloudname():
    return "QCLOUD"

def densityname():
    return "DENSITY"
    
def potTempName():
    return "POTTEMP"

def rmolname():
    return "RMOL"

def moname():
    return "MO"
    
def richardson_name():
    return "RICHARDSON"
    
def sstname():
    return "SST"
    
def qshearname():
    return "QSHEAR"

def qbuoyname():
    return "QBUOY"

def qdissname():
    return "QDISS"

def qwtname():
    return "QWT"

def pblhname():
    return "PBLH"

def vertical_gradient(field, zfield):
    f2 = np.zeros_like(field)
    for i in range(field.shape[1]):
        for j in range(field.shape[2]):
            f2[:,i,j] = np.gradient(field[:,i,j],zfield[:,i,j])
    return f2

def fieldExtract(file, field, wrfInputFile = None, min_i=None, max_i=None, min_j=None, max_j=None):
    
    clip = (min_i is not None) and (max_i is not None) and (min_j is not None) and (max_j is not None)

    if field in zStagFields():
        data = to_np(destagger(getvar(Dataset(file), field), 0))
    elif field == speed10Name():
        data = np.sqrt(fieldExtract(file=file, field="U10",min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)**2 
                       + fieldExtract(file=file, field="V10",min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)**2
                       )
        clip = False
    elif field == speedName():
        data = np.sqrt(fieldExtract(file=file, field=uname(),min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)**2 
                       + fieldExtract(file=file, field=vname(), min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)**2
                    )
        clip = False
    elif field == mtendName():
        data = np.sqrt(fieldExtract(file=file, field=utendname(), min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)**2 +
                       fieldExtract(file=file, field=vtendname(), min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)**2)
        clip = False
    elif field == tempName():
        tp = fieldExtract(file=file, field=TperturbName(),min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)
        pp = fieldExtract(file=file, field=pressureName(),min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)
        pb = fieldExtract(file=file, field=basePressureName(),min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)
        data = to_np(tk(pp+pb,tp+300.0))-273.15
        clip = False
    elif field == t2Name():
        data = to_np(getvar(Dataset(file), field)) - 273.15
    elif field == tkename():
        data = fieldExtract(file=file, field=qkeName(),min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j) / 2.0
        clip = False
    elif field == tiname():
        tke = fieldExtract(file=file, field=qkeName(),min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j) / 2.0
        speed = np.sqrt(fieldExtract(file=file, field=uname(),min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)**2 
                       + fieldExtract(file=file, field=vname(), min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)**2
                    )
        data = np.divide(np.sqrt(np.multiply(tke,2/3.0)), speed)
        clip = False
    elif field == directionName():
        u = fieldExtract(file=file, field=uname(),min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)
        v = fieldExtract(file=file, field=vname(),min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)

#        if wrfInputFile is None:
        # <-- usa aquí tu path absoluto
 #           wrfInputFile = "/mnt/netapp2/Store_pouro/SIM_CONT_FITCH/wrfinput_d02"

        #wrfInputFile = 'wrfinput_d02'
 #       cosalpha = Dataset(wrfInputFile).variables["COSALPHA"][0]
 #       sinalpha = Dataset(wrfInputFile).variables["SINALPHA"][0]
        cosalpha = Dataset(file).variables["COSALPHA"][0]
        sinalpha = Dataset(file).variables["SINALPHA"][0]
  
        ue = u.copy()
        ve = v.copy()
        for k in range(u.shape[0]):
            ue[k,:,:] = u[k,:,:] * cosalpha + v[k,:,:] * sinalpha
            ve[k,:,:] = v[k,:,:] * cosalpha - u[k,:,:] * sinalpha
        data = np.arctan2(ve, ue) * 180.0/np.pi + 180
        clip = False
    elif field == potTempName():
        data = fieldExtract(file=file, field=TperturbName(), min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j) + 300.0 - 273.15
        clip = False
    elif field == densityname():
        r = 287.04
        p = (
            fieldExtract(file=file, field=pressureName(),min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)
            + fieldExtract(file=file, field=basePressureName(),min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)
            )
        t = fieldExtract(file=file, field=tempName(), min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j) + 273.15
        qv = fieldExtract(file=file, field=qvname(), min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)
        #qc = fieldExtract(file, qcloudname())
        tv = np.multiply(t, 1 + 0.609 * qv)
        data = np.divide(p, r * tv)
        clip = False
    elif field == richardson_name():
        z = fieldExtract(file=file, field="z", min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)
        ugrad = vertical_gradient(fieldExtract(file=file, field=uname(), min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j), z)
        vgrad = vertical_gradient(fieldExtract(file=file, field=vname(), min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j), z)
        tv = np.multiply(
            fieldExtract(file=file, field=tempName(), min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j) + 273.15,
            1 + 0.609 * fieldExtract(file=file, field=qvname(), min_i=min_i, max_i=max_i, min_j=min_j, max_j=max_j)
            )
        tvgrad = vertical_gradient(tv, z)
        data = np.divide(
            np.multiply(np.divide(gravity(), tv),tvgrad),
            (np.multiply(ugrad,ugrad) + np.multiply(vgrad,vgrad))
                        )
        clip = False
    else:
        try:
            data = to_np(getvar(Dataset(file), field))
        except:
            print("Unkown field " + field)
            exit()
        
    if clip:
        if data.ndim == 2:
            return data[min_j:max_j+1, min_i:max_i+1]
        elif data.ndim == 3:
            return data[:, min_j:max_j+1, min_i:max_i+1]
    else:
        return data

def fieldUnitNetCDF(field):
    if field in [speedName(), uname(), vname(), speed10Name(), turbineSpeedFieldname()]: return "m/s"
    elif field in [t2Name(), tempName(), sstname(), potTempName()]: return "degC"
    elif field in [qtName(),qshearname(),qbuoyname(),qdissname(),qwtname(), tkename(), qkeName()]: return "m2 s-2" 
    elif field in [mtendName(), utendname(), vtendname()]: return "m s-2" 
    elif field in [powerfieldName(), turbinePowerFieldname()]: return "Watt"
    elif field in [pblhname(), moname()]: return "m"
    elif field == rmolname(): return "m-1"
    elif field in [densityname()]: return "kg/m3"
    else: return "-"

def point_time_series(wd, prefix, start, end, field, lat, lon, altitude, outdir, outname):
    duration = timeInterval("duration", start, end) 
    files = selectTimeFrames(select(listFiles(wd), prefix), duration)
    
    lats, lons, z = loadGrid(files[0])
    ic, jc  = closestCell(lat, lon, lats, lons)
    z_vertical = np.array(horizontalInterpolation(z, lat, lon, lats, lons, ic, jc))
    
    # vertical interpolation weights
    kn = (np.abs(np.array(z_vertical)-altitude)).argmin()
    if z_vertical[kn] > altitude:
        ib = kn-1
        ia = kn
        wb = (z_vertical[ia] - altitude) / (z_vertical[ia] - z_vertical[ib])
    elif z_vertical[kn] < altitude:
        ib = kn
        ia = kn+1
        wb = (z_vertical[ia] - altitude) / (z_vertical[ia] - z_vertical[ib])
    else:
        ib = kn
        wb = 1
    
    time = []
    data = []
    for file in files:
        print("Processing " + filename(file))
        time.append(fileToHour(file, duration.start))
        field_var = fieldExtract(file, field)
        vertical_profile = np.array(horizontalInterpolation(field_var, lat, lon, lats, lons, ic, jc))
        data.append(vertical_profile[ib]*wb + vertical_profile[ib+1]*(1-wb))
    
    indices = np.array(time).argsort()
    timeSorted = [time[ind] for ind in indices]
    dataSorted = [data[ind] for ind in indices]

    # export csv
    outfile = open(os.path.join(outdir, outname + ".csv"), "w")
    outfile.write("Time," + field + ",\n")
    for k in range(len(timeSorted)):
        outfile.write(str(round(timeSorted[k],3)) + "," + str(round(dataSorted[k],3)) + ",\n")
    outfile.close()
    
    fig = plt.figure(figsize=(6,4))
    ax = plt.axes()
    ax.plot(timeSorted, dataSorted, c = "k", marker='o', markersize = 7, markerfacecolor = "white", markeredgecolor = "k") 
    ax.set_ylabel(field + " [" + fieldUnitNetCDF(field) + "]")
    ax.set_xlabel("Time [hr]")
    return fig

def power_time_series(
    wd, start, end, prefix,
    coords_file, farmnames_file,
    outdir, outname
):

    farm_names = read_farm_names(farmnames_file)

    duration = timeInterval("duration", start, end)

    files = selectTimeFrames(
        select(listFiles(wd), prefix), duration
    )

    if len(files) == 0:
        raise ValueError("No WRF output files found.")

    # Identify wind farm grid cells only once
    farm_cells = get_windfarm_cells(
        files[0],
        coords_file,
        len(farm_names)
    )

    print("\nWind farm grid cells:", flush=True)

    for farm, cells in zip(farm_names, farm_cells):
        print(f"{farm}: {len(cells)} cells", flush=True)

    time = []
    data = []

    total_files = len(files)
    start_timer = timer.time()

    print(
        f"\nTotal files to process: {total_files}",
        flush=True
    )

    for counter, file in enumerate(files, start=1):

        print(
            f"Processing [{counter}/{total_files}] "
            f"{filename(file)}",
            flush=True
        )

        time.append(
            fileToHour(file, duration.start)
        )

        totals = singleFramePowerStats(
            file, farm_cells
        )

        data.append(totals)

        elapsed = timer.time() - start_timer

        percentage = 100.0 * counter / total_files

        remaining = (
            elapsed / counter
        ) * (total_files - counter)

        print(
            f"Progress: {percentage:.2f}% | "
            f"Elapsed: {elapsed / 60:.2f} min | "
            f"ETA: {remaining / 60:.2f} min",
            flush=True
        )

    # Sort results by time
    indices = np.argsort(time)

    timeSorted = [time[i] for i in indices]
    dataSorted = [data[i] for i in indices]

    # Export CSV
    output_file = os.path.join(
        outdir, outname + ".csv"
    )

    with open(output_file, "w") as outfile:

        header = "Time,"

        for farm in farm_names:
            header += farm + " (MW),"

        outfile.write(header + "\n")

        for k in range(len(timeSorted)):

            line = str(round(timeSorted[k], 5)) + ","

            for power in dataSorted[k]:

                line += str(
                    round(power / 1e6, 5)
                ) + ","

            outfile.write(line + "\n")

    print("\nProcessing completed successfully.")
    print("Output file: " + output_file)
    
def vertical_profiles_OLD_NOFIG(wd, prefix, start, end, field, lat, lon, maxHeight, outdir, outname):
    duration = timeInterval("duration", start, end) 
    files = selectTimeFrames(select(listFiles(wd), prefix), duration)
    
    lats, lons, z = loadGrid(files[0])
    ic, jc  = closestCell(lat, lon, lats, lons)
    z_vertical = np.array(horizontalInterpolation(z, lat, lon, lats, lons, ic, jc))
    kmax = (np.abs(np.array(z_vertical) - maxHeight)).argmin() + 1
    zprofile = z_vertical[:kmax]
    
    time = []
    data = []
    time_avg_profile = 0
    for file in files:
        print("Processing " + filename(file))
        time.append(fileToHour(file, duration.start))
        field_var = fieldExtract(file, field)
        profile = np.array(horizontalInterpolation(field_var, lat, lon, lats, lons, ic, jc))[:kmax]
        data.append(profile)
        time_avg_profile += profile
    
    indices = np.array(time).argsort()
    timeSorted = [time[ind] for ind in indices]
    dataSorted = [data[ind] for ind in indices]
    time_avg_profile /= len(files)
    
    # export csv
    outfile = open(os.path.join(outdir,outname + ".csv"), "w")
    line = "z[m], time average,"
    for t in timeSorted: line += "t=" + str(round(t,2)) + ","
    outfile.write(line + "\n")
    for j in range(len(zprofile)):
        line = str(round(zprofile[j],2)) + "," + str(round(time_avg_profile[j],2)) + ","
        for d in dataSorted: line += str(round(d[j],2)) + ","
        outfile.write(line + "\n")
    outfile.close()
    
    fig = plt.figure(figsize=(6,4))
    ax = plt.axes()
    ax.plot(time_avg_profile, zprofile, c = "k", marker='o', markersize = 5, markerfacecolor = "white", markeredgecolor = "k") 
    ax.set_xlabel(field + " [" + fieldUnitNetCDF(field) + "]")
    ax.set_ylabel("z [m]")
    return fig
    
def vertical_profiles(wd, prefix, start, end, field, lat, lon, maxHeight, outdir, outname):

    duration = timeInterval("duration", start, end) 
    files = selectTimeFrames(select(listFiles(wd), prefix), duration)
    
    lats, lons, z = loadGrid(files[0])
    ic, jc  = closestCell(lat, lon, lats, lons)
    z_vertical = np.array(horizontalInterpolation(z, lat, lon, lats, lons, ic, jc))
    kmax = (np.abs(np.array(z_vertical) - maxHeight)).argmin() + 1
    zprofile = z_vertical[:kmax]
    
    time = []
    data = []
    time_avg_profile = np.zeros(kmax)

    for file in files:
        print("Processing " + filename(file))
        t = fileToHour(file, duration.start)
        time.append(t)
        field_var = fieldExtract(file, field)
        profile = np.array(
            horizontalInterpolation(field_var, lat, lon, lats, lons, ic, jc)
        )[:kmax]
        data.append(profile)
        time_avg_profile += profile
    
    time = np.array(time)
    data = np.array(data)

    idx = np.argsort(time)
    timeSorted = time[idx]
    dataSorted = data[idx, :]

    time_avg_profile /= len(files)

    # =========================
    # EXPORT CSV (TRANSPOSED)
    # =========================
    outfile = open(os.path.join(outdir, outname + ".csv"), "w")

    header = "time[h],"
    for z in zprofile:
        header += f"z={round(z,2)},"
    outfile.write(header + "\n")

    line = "time_average,"
    for v in time_avg_profile:
        line += f"{round(v,2)},"
    outfile.write(line + "\n")

    for i, t in enumerate(timeSorted):
        line = f"{round(t,2)},"
        for v in dataSorted[i]:
            line += f"{round(v,2)},"
        outfile.write(line + "\n")

    outfile.close()

    # =========================
    # SAVE FIGURE
    # =========================
    fig = plt.figure(figsize=(6,4))
    ax = plt.axes()
    ax.plot(
        time_avg_profile, zprofile,
        c="k", marker='o', markersize=5,
        markerfacecolor="white", markeredgecolor="k"
    )
    ax.set_xlabel(field + " [" + fieldUnitNetCDF(field) + "]")
    ax.set_ylabel("z [m]")

    fig_name = os.path.join(outdir, outname + "_mean_profile.png")
    #plt.savefig(fig_name, dpi=300, bbox_inches="tight")
    plt.close()

def plot_wrf_domains(wd, files = ["geo_em.d01.nc", "geo_em.d02.nc", "geo_em.d03.nc"],
                    zoom = [5.7, 7.9, 53.6, 54.65], bounds = [-25, 31, 36.5, 63],
                    coords_file = None, farmnames_file = None):
    import cartopy.feature as cfeature
    import cartopy.crs as crs
    from cartopy.mpl.gridliner import LONGITUDE_FORMATTER, LATITUDE_FORMATTER
    from mpl_toolkits.axes_grid1.inset_locator import mark_inset
    
    # matplotlib.use('Agg')
    
    # Style
    bndLineWidth = 1
    bndColor = "red"
    fontSize = 10
    turbSize = 0.05

    crss = crs.PlateCarree()
    fig = plt.figure(figsize=(9, 5))
    ax = plt.axes(projection=crss)
    colors = loadDefaultColors()
    if bndColor in colors: colors[colors.index(bndColor)] = "darkolivegreen"

    land = cfeature.NaturalEarthFeature(category="physical", scale="50m",
                                facecolor=cfeature.COLORS['land'],
                                name="land",edgecolor='face')
    
    #water = cfeature.NaturalEarthFeature(category="physical", scale="50m",
    #                            facecolor=cfeature.COLORS['water'],
    #                            name="ocean", edgecolor='face')
                    
    border = cfeature.NaturalEarthFeature(category="cultural", scale="50m",
                                facecolor="none",
                                name="admin_0_countries", edgecolor='face')

    ax.set_extent(bounds)

    for file in files:
        ncfile = Dataset(os.path.join(wd,file))
        bndLats = ncfile.variables["XLAT_M"][0]; 
        bndLons = ncfile.variables["XLONG_M"][0]; 
        dx = ncfile.DX / 1000
        
        ax.plot(bndLons[0,:], bndLats[0,:],linewidth = bndLineWidth, color = bndColor)
        ax.plot(bndLons[-1,:], bndLats[-1,:],linewidth = bndLineWidth, color = bndColor)
        ax.plot(bndLons[:,0], bndLats[:,0],linewidth = bndLineWidth, color = bndColor)
        ax.plot(bndLons[:,-1], bndLats[:,-1],linewidth = bndLineWidth, color = bndColor)
        cornerLon = bndLons[-1,0]
        cornerLat = bndLats[-1,0]
        if dx - int(dx) == 0: txt = str(dx) + " km"
        else: txt = str(round(dx,2)) + " km"
        ax.text(cornerLon + kmToDeg(10), cornerLat - kmToDeg(50), txt, fontsize = fontSize, zorder=100)

    if (coords_file is not None):
        turbine_lats, turbine_lons, _, farm_index = read_turbine_coords(coords_file)

    if (farmnames_file is not None):
        farm_names = read_farm_names(farmnames_file)
        
    for kt in range(len(turbine_lats)):
        ax.scatter(turbine_lons[kt], turbine_lats[kt], s = turbSize,c=colors[int(farm_index[kt])-1], zorder=2)

    ax.add_feature(land, linewidth=.25, edgecolor="black")
    #ax.add_feature(water, linewidth=.25, edgecolor="black")   
    ax.add_feature(border, linewidth=.25, edgecolor="black")
    ax.coastlines('50m', linewidth=0.8)
    gl = ax.gridlines(draw_labels=True, crs=crss, color = "lightgray", alpha = 0.75)
    gl.xlabels_bottom = False
    gl.ylabels_left = False
    gl.xlines = True
    gl.ylines = True
    gl.xformatter = LONGITUDE_FORMATTER
    gl.yformatter = LATITUDE_FORMATTER

    ax2 = plt.axes([0.08, 0.05, 0.4, 0.35], projection=crss) 
    ax2.set_xlim(zoom[0], zoom[1])
    ax2.set_ylim(zoom[2], zoom[3])
    plt.locator_params(axis='y', nbins=4)
    plt.locator_params(axis='x', nbins=4)
    mark_inset(ax, ax2, loc1=2, loc2=4, fc="none", ec='k', zorder=200)     
    
    for kt in range(len(turbine_lats)):
        ax2.scatter(turbine_lons[kt], turbine_lats[kt], s = turbSize,c=colors[int(farm_index[kt])-1], zorder=2)

    for farm in farm_names:
        loc = windFarmNameLocation(farm)
        if loc is not None:
            ax2.text(loc[0], loc[1], printedWindFarmsNames(farm), fontsize = 8, zorder=100)

    ax2.add_feature(land, linewidth=.25, edgecolor="black")
    #ax2.add_feature(water, linewidth=.25, edgecolor="black")   
    ax2.add_feature(border, linewidth=.25, edgecolor="black")
    ax2.coastlines('50m', linewidth=0.8)
    gl = ax2.gridlines(draw_labels=True, color = "lightgray", alpha = 0.75)
    gl.xlabels_top = False
    gl.ylabels_right = False
    gl.xlines = True
    gl.ylines = True
    gl.xformatter = LONGITUDE_FORMATTER
    gl.yformatter = LATITUDE_FORMATTER

    fig.savefig(os.path.join(wd, "domain_bnds.png"))
    return fig
    
def windFarmNameLocation(name):
    if name == "Gode Wind": return [7.117, 54.02]
    elif name == "Veja Mate": return [5.762, 54.18]
    elif name == "Bard Offshore 1": return [6.058, 54.38]
    elif name == "Riffgat": return [6.562, 53.69]
    elif name == "Borkum Riffgrund 1": return [6.3, 53.779]
    elif name == "Meerwind": return [7.545, 54.285]
    elif name == "Nordsee Ost": return [7.18, 54.42]
    elif name == "Amrumbank West": return [7.26, 54.57]
    elif name == "Alpha Ventus": return [6.618, 54.04]
    elif name ==  "Trianel Windpark Borkum I": return [6.2, 54.11]
    elif name == "Global Tech I": return [6.475, 54.5]
    elif name == "Nordsee One": return [6.755, 53.8]
    elif name == "Gemini": return [5.85, 53.93]
    
def printedWindFarmsNames(name):
    if name == "Gode Wind": return "Gode Wind 1 & 2"
    elif name == "Veja Mate": return "Veja Mate"
    elif name == "Bard Offshore 1": return "Bard"
    elif name == "Riffgat": return "Riffgat"
    elif name == "Borkum Riffgrund 1": return "Borkum\nRiffgrund 1"
    elif name == "Meerwind": return "Meerwind"
    elif name == "Nordsee Ost": return "Nordsee Ost"
    elif name == "Amrumbank West": return "Amrumbank West"
    elif name == "Alpha Ventus": return "Alpha\nVentus"
    elif name ==  "Trianel Windpark Borkum I": return "Trianel\nWindpark\nBorkum I"
    elif name == "Global Tech I": return "Global Tech I"
    elif name == "Nordsee One": return "Nordsee\nOne"
    elif name == "Gemini": return "Gemini"
    else: return None
    
#def read_turbine_coords(coords_file):
#    lines = (open(coords_file, "r")).readlines()
#    turbine_lats = [float(splitline(line, "\t")[0]) for line in lines]
#    turbine_lons = [float(splitline(line, "\t")[1]) for line in lines]
#    turbine_types = [int(splitline(line, "\t")[2]) for line in lines]
#    farm_index = [int(splitline(line, "\t")[3]) for line in lines]

#    return turbine_lats, turbine_lons, turbine_types, farm_index


def read_turbine_coords(coords_file):
    turbine_lats = []
    turbine_lons = []
    turbine_types = []
    farm_index = []

    with open(coords_file, "r") as f:
        for line in f:
            if line.strip():  # evitar líneas vacías
                parts = line.split()  # divide por cualquier cantidad de espacios
                turbine_lats.append(float(parts[0]))
                turbine_lons.append(float(parts[1]))
                turbine_types.append(int(parts[2]))
                farm_index.append(int(parts[3]))

    return turbine_lats, turbine_lons, turbine_types, farm_index

def read_farm_names(farmnames_file):
    lines = (open(farmnames_file, "r")).readlines()
    farm_names = [splitline(line,"\n")[0] for line in lines]
    return farm_names
      
def splitline(l, char):
    return [x.strip() for x in l.split(char) if x != ""]
    
def loadDefaultColors():
    return ['black', 'red', 'blue', 'green', 'maroon', 'slategrey', 'yellow', 'lime', 'cyan', 'navy', 'purple', 'lightcoral',
    'sienna','peru','tan','orange','darkolivegreen','deeppink','crimson']
    
def kmToDeg(val):
    return val * 360 / (2 * math.pi * earthRadiusKm())

def earthRadiusKm():
    return 6371

def calc_cone(truelat1,truelat2):
    if abs(truelat1 - truelat2) > 0.1:
        cone = (math.log10(math.cos(truelat1 * rad_per_deg())) - 
                math.log10(math.cos(truelat2 * rad_per_deg())))
        cone /= (math.log10(math.tan((45.0 - abs(truelat1) / 2.0) * rad_per_deg())) - 
                math.log10(math.tan((45.0 - abs(truelat2) / 2.0) * rad_per_deg())))
    else:
        cone = math.sin(abs(truelat1) * rad_per_deg()) 
    return cone

class ProjInfo:
    def __init__(self, code = None, lat1 = None, lon1 = None, knowni = None, knownj = None, dx = None, stdlon = None,
                truelat1 = None, truelat2 = None, re_m = None, hemi = None, rebydx = None):
        
        self.code = code
        self.lat1 = lat1
        self.lon1 = lon1
        self.knowni = knowni
        self.knownj = knownj
        self.dx = dx
        self.stdlon = stdlon          # Standard longitude
        self.truelat1 = truelat1        # True latitude 1
        self.truelat2 = truelat2        # True latitude 2
        self.re_m = re_m
        self.hemi = hemi            # Hemisphere (-1 for southern, +1 for northern)
        self.rebydx = rebydx          # Radius of earth divided by dx (grid spacing)
        
        if code == PROJ_LC():                      
            self.cone = calc_cone(truelat1,truelat2)

            # Compute longitude differences and ensure we stay out of the forbidden "cut zone"
            deltalon1 = lon1 - stdlon
            if deltalon1 > 180: deltalon1 -= 360
            if deltalon1 < -180: deltalon1 += 360

            # Compute the radius to the known lower-left (SW) corner
            self.rsw = (rebydx * math.cos(truelat1 * rad_per_deg()) / self.cone * 
                        (math.tan((90.0 * hemi - lat1) * rad_per_deg() / 2.0) /
                        math.tan((90.0 * hemi - truelat1) * rad_per_deg() / 2.0))**self.cone)

            # Find pole point
            arg = self.cone * deltalon1 * rad_per_deg()
            
            # Cartesian X-coordinate of the pole
            self.polei = hemi * knowni - hemi * self.rsw * math.sin(arg)
            
            # Cartesian Y-coordinate of the pole
            self.polej = hemi * knownj + self.rsw * math.cos(arg)
            
        self.init = True
        
        self.lat0 = None
        self.lon0 = None
        self.latinc = None
        self.loninc = None      
        self.nlat = None
        self.nlon = None
        self.ixdim = None
        self.jydim = None
        self.stagger = None
        self.phi = None
        self.lambda_ = None
                 
def rad_per_deg():
    return math.pi / 180.0

def nint(x):
    return (math.floor(x) if 0 <= (x-int(x)) < 0.5 else math.ceil(x))

def llij_lc(lat, lon, proj):
    """
    Compute the geographical latitude and longitude values
    to the cartesian x/y on a Lambert Conformal projection.
    
    Parameters:
    lat  -- Latitude (-90 -> 90 deg N)
    lon  -- Longitude (-180 -> 180 deg E)
    proj -- Projection info instance (ProjInfo class)
    
    Returns:
    i -- Cartesian X coordinate
    j -- Cartesian Y coordinate
    """
    
    import math

    # Compute deltalon between known longitude and standard lon and ensure
    # it is not in the cut zone
    deltalon = lon - proj.stdlon
    if deltalon > 180.0:
        deltalon -= 360.0
    if deltalon < -180.0:
        deltalon += 360.0

    # Convert truelat1 to radian and compute COS for later use
    tl1r = proj.truelat1 * rad_per_deg()
    ctl1r = math.cos(tl1r)

    # Radius to desired point
    rm = proj.rebydx * ctl1r / proj.cone * (
        math.tan((90.0 * proj.hemi - lat) * rad_per_deg() / 2.0) /
        math.tan((90.0 * proj.hemi - proj.truelat1) * rad_per_deg() / 2.0)
    ) ** proj.cone

    arg = proj.cone * (deltalon * rad_per_deg())
    i = proj.polei + proj.hemi * rm * math.sin(arg)
    j = proj.polej - rm * math.cos(arg)

    # If we are in the southern hemisphere, flip the i/j values
    i *= proj.hemi
    j *= proj.hemi
    
    i = nint(i + proj.knowni - 1.0)
    j = nint(j + proj.knownj - 1.0)

    return i, j

def PROJ_LC():
    return "LC"

def earth_radius():
    return 6370000.0

def fetch_value_namelist(file_path, text_flag):
    """
    Opens the text file and searches for the line containing the input text flag.
    Returns the numeric value associated with the input text flag.
    
    Parameters:
    file_path (str): Path to the text file.
    text_flag (str): The text flag to search for in the file.
    
    Returns:
    float: The numeric value associated with the text flag.
    None: If the text flag is not found.
    """
    try:
        # Open the file in read mode
        with open(file_path, 'r') as file:
            # Loop through each line in the file
            for line in file:
                # Check if the line contains the text flag followed by '='
                if text_flag in line and '=' in line:
                    # Split the line by '=' and extract the numeric part
                    parts = line.split('=')
                    # Check if the text flag matches and return the numeric value
                    if parts[0].strip() == text_flag:
                        return float(parts[1].strip().strip(","))
        # If text flag is not found, return None
        return None
    except FileNotFoundError:
        print(f"Error: File '{file_path}' not found.")
        return None
    except ValueError:
        print("Error: Could not convert the value to a number.")
        return None
    
def fetch_text_namelist(file_path, text_flag):
    try:
        # Open the file in read mode
        with open(file_path, 'r') as file:
            # Loop through each line in the file
            for line in file:
                # Check if the line contains the text flag followed by '='
                if text_flag in line and '=' in line:
                    # Split the line by '=' and extract the numeric part
                    parts = line.split('=')
                    # Check if the text flag matches and return the numeric value
                    if parts[0].strip() == text_flag:
                        return (parts[1].strip("\n").strip())
        # If text flag is not found, return None
        return None
    except FileNotFoundError:
        print(f"Error: File '{file_path}' not found.")
        return None

def turbines_per_cell(wd, nc_file, wps_file, turbines_file):

    ncfile = Dataset(nc_file)
    xlat = ncfile.variables["XLAT_M"][0]
    xlon = ncfile.variables["XLONG_M"][0]  
    truelat1 = fetch_value_namelist(wps_file, "truelat1") 
    truelat2 = fetch_value_namelist(wps_file, "truelat2")  
    stdlon = fetch_value_namelist(wps_file, "stand_lon")  
    mapping = fetch_text_namelist(wps_file, "map_proj").strip("'")  
    if mapping == "lambert":proj_code = PROJ_LC()
    lat1 = xlat[0,0]
    lon1 = xlon[0,0]
    knowni = 1
    knownj = 1
    dx = ncfile.DX
    
    proj = ProjInfo(code=proj_code,lat1=lat1,lon1=lon1,knowni=knowni,knownj=knownj,dx=dx,stdlon=stdlon,
            truelat1=truelat1,truelat2=truelat2,re_m=earth_radius(),hemi=(-1.0 if truelat1 < 0 else 1.0),
            rebydx = earth_radius()/dx)
    
    turbine_lats, turbine_lons, _, _ = read_turbine_coords(turbines_file)
    i = np.zeros_like(turbine_lats)
    j = np.zeros_like(turbine_lats)  
    density = {}  
    for kt in range(len(turbine_lats)):
        ii, jj = llij_lc(turbine_lats[kt], turbine_lons[kt], proj)
        i[kt] = ii
        j[kt] = jj
        cellname = str(ii) + "-" + str(jj)
        if not cellname in density.keys():
            density[cellname] = 1
        else:
            density[cellname] += 1
    
    cellcounts = list(density.values())
    small = min(cellcounts)
    big = max(cellcounts)
    basis = list(np.arange(small,big+1,1))
    counts = np.zeros(len(basis))
    for cell in cellcounts: counts[basis.index(cell)] += 1

    cell_text = []
    outfile = open(os.path.join(wd, "turbines_per_cell.csv"), "w")
    outfile.write("Turbines per cell, No. cells,\n")
    for i in range(len(basis)): 
        outfile.write(str(basis[i]) + "," + str(int(counts[i])) + ",\n")
        cell_text.append([basis[i], int(counts[i])])
    outfile.close()
    
    outfile = open(os.path.join(wd, "turbine_host_cell.csv"), "w")
    outfile.write("i, j, Turbine index,\n")
    for key, value in zip(density.keys(), density.values()): outfile.write(key.split("-")[0] + 
        "," +  key.split("-")[1] + "," + str(value) + ",\n")
    outfile.close()    
    
    fig = plt.figure(figsize=(3,2))
    ax = plt.axes()
    plt.axis('off')
    table = ax.table(cellText=cell_text,colLabels=["Turbines per cell", "No. cells"],loc="center",
                colLoc="center",edges="horizontal"); 
    return table

def plot_table(filename):
    
    cell_text = []
    file = open(filename, "r")
    for line in (file.readlines())[1:]:
        cell_text.append([int(splitline(line,",")[0]), int(splitline(line,",")[1])])
    
    fig = plt.figure(figsize=(3,2))
    ax = plt.axes()
    plt.axis('off')
    table = ax.table(cellText=cell_text,colLabels=["Turbines per cell", "No. cells"],loc="center",
                colLoc="center",edges="horizontal"); 
    return table
    

def fetch_times(wps):
    startdate = splitline(splitline(fetch_text_namelist(wps, "start_date"),",")[0].strip("'"),"_")[0]
    enddate = splitline(splitline(fetch_text_namelist(wps, "end_date"),",")[0].strip("'"),"_")[0]
    yearlist, monthlist, daylist = getTimeLists(startdate, enddate)    
    #if len(yearlist) == 1: yearlist = yearlist[0]
    #if len(monthlist) == 1: monthlist = monthlist[0]
    #if len(daylist) == 1: daylist = daylist[0]
    
    time_interval = int(min([6.0, max([1.0, fetch_value_namelist(wps, "interval_seconds") / 3600.0])])) # convert to hours - cap between 1 and 6
    hourslist = getHoursList(time_interval)
    
    return yearlist, monthlist, daylist, hourslist

def getHoursList(time_interval):
    hours = [0]
    while True:
        new_clock = hours[-1] + time_interval
        if new_clock >= 24: break
        hours.append(new_clock)
    hours_list = [f"{h:02}" + ":00" for h in hours]
    return hours_list
    
def getTimeLists(start, end):
    s1 = splitline(start, "-"); sd = int(s1[2]); sm = int(s1[1]); sy = int(s1[0])
    s2 = splitline(end, "-"); ed = int(s2[2]); em = int(s2[1]); ey = int(s2[0])
    cd = sd; cm = sm; cy = sy
    yearlist = []; monthlist = []; daylist = []
    while before(cd, cm, cy, ed, em, ey):
        yr = f"{cy:04}"
        mnth = f"{cm:02}"
        day = f"{cd:02}"
        if not yr in yearlist: yearlist.append(yr)
        if not mnth in monthlist: monthlist.append(mnth)
        if not day in daylist: daylist.append(day)
        cd, cm, cy = addDay(cd, cm, cy)
    return yearlist, monthlist, daylist

def before(sd, sm, sy, ed, em, ey):
    if sy != ey: return sy <= ey
    elif sm != em: return sm <= em 
    elif sd != ed: return sd <= ed 
    return True

def addDay(cd, cm, cy):
    cd += 1
    dpm = daysPerMonth(cm, cy)
    if cd > dpm: cm += 1; cd -= dpm
    if cm > 12: cy += 1; cm -= 12
    return cd, cm, cy

def isLeap(year):
    if year % 100 == 0:
        if year % 400 == 0: return 1
        else: return 0
    elif abs(year-2000) % 4 == 0: return 1
    else: return 0

def daysPerMonth(month, year):
    if month in [1, 3, 5, 7, 8, 10, 12]: return 31
    elif month in [4, 6, 9, 11]: return 30
    if month == 2: return 28 + isLeap(year)
    
def calculate_domain_bounds(nc, offset):
    ncfile = Dataset(nc)
    bndLats = ncfile.variables["XLAT_M"][0] 
    bndLons = ncfile.variables["XLONG_M"][0]
    return [np.max(bndLats) + offset, np.min(bndLons) - offset,
              np.min(bndLats) - offset, np.max(bndLons) + offset]
    
def markWindFarmCells(file):
    power = to_np(getvar(Dataset(file), "POWER"))
    for j in range(power.shape[0]):
        for i in range(power.shape[1]):
            if power[j,i] > 0: power[j,i] = 1
    return power

def loadGrid(file):
    z = getvar(Dataset(file), "z")
    lats, lons = latlon_coords(z)
    lats_np = to_np(lats)
    if lats_np.min() == lats_np.max():
        xs, ys = np.meshgrid(range(lats_np.shape[1]), range(lats_np.shape[0]))
        return ys, xs, to_np(z), None
    else:
        return to_np(lats), to_np(lons), to_np(z)
    
def getTimeStamp(file):
    splitname = splitline(filename(file),"_")
    res = splitname[2] + "_" + splitname[3]
    return res

def windspeed_horizontal_contour_old(wd, prefix, field, start, end, altitude, zoom, min_ws, max_ws, outdir, outname):

    from matplotlib.cm import get_cmap
    color = get_cmap("jet")
    crss = crs.PlateCarree()
    nconts = 200
    levels = np.linspace(min_ws, max_ws, nconts)
    
    # Selección de archivos y tiempos
    duration = timeInterval("duration", start, end)        
    files = selectTimeFrames(select(listFiles(wd), prefix), duration)
    files.sort()
    wfCells = markWindFarmCells(files[0])
    lats, lons, z = loadGrid(files[0]) # Grid fijo
    
    time = [fileToHour(f, duration.start) for f in files]
    indices = np.array(time).argsort()
    timeSorted = [round(time[ind],2) for ind in indices]

    for file in files:
        print("Processing " + filename(file))        
        fig, ax = plt.subplots(subplot_kw={'projection': crss}, figsize=(8,6))      
        data = fieldExtract(file,field)        
        plane = np.clip(to_np(interplevel(data, z, altitude)), min_ws, max_ws)
        
        # Contorno de velocidad del viento
        im = ax.contourf(lons, lats, plane, levels=levels, cmap=color, transform=crss, zorder=1, extend= "both")
        
        # Líneas de los parques eólicos
        ax.contour(lons, lats, wfCells, 1, vmin=0.5, vmax=2, transform=crss, colors="k",
                   zorder=20, alpha=0.75, linewidths=0.2)
        #ax.contour(lons, lats, wfCells, levels=[1], transform=crss, colors="magenta",
        #   zorder=20, alpha=0.9, linewidths=1.5, linestyles="--")

        
        # Añadir costa y bordes
        ax.add_feature(cfeature.COASTLINE.with_scale('10m'), linewidth=1)
        ax.add_feature(cfeature.BORDERS.with_scale('10m'), linewidth=1)
        
        # Limites del mapa
        if zoom is not None:
            ax.set_extent(zoom, crs=crss)

        # Formato de ticks de lon/lat
        from cartopy.mpl.ticker import LongitudeFormatter, LatitudeFormatter
        # Etiquetas de latitud y longitud
        lon_formatter = LongitudeFormatter(zero_direction_label=True)
        lat_formatter = LatitudeFormatter()
        ax.xaxis.set_major_formatter(lon_formatter)
        ax.yaxis.set_major_formatter(lat_formatter)
        from cartopy.mpl.ticker import LongitudeFormatter, LatitudeFormatter

        # Formateadores
        lon_formatter = LongitudeFormatter()
        lat_formatter = LatitudeFormatter()
        ax.xaxis.set_major_formatter(lon_formatter)
        ax.yaxis.set_major_formatter(lat_formatter)

        lon_ticks = np.arange(np.ceil(zoom[0]), np.floor(zoom[1])+1, 3)  # cada 2 grados, enteros
        lat_ticks = np.arange(np.ceil(zoom[2]), np.floor(zoom[3])+1, 2)

        ax.set_xticks(lon_ticks, crs=crss)
        ax.set_yticks(lat_ticks, crs=crss)
        
        # Colorbar fuera del gráfico
        cbar_ax = fig.add_axes([0.82, 0.15, 0.02, 0.7])  # [left, bottom, width, height]
        cbar = fig.colorbar(im, cax=cbar_ax, orientation='vertical', format='%.1f')
        cbar.set_ticks(np.linspace(min_ws, max_ws, 10))
        cbar.ax.tick_params(labelsize=8)

        # Ajustar márgenes
        fig.subplots_adjust(left=0.07, right=0.8, bottom=0.1, top=0.95)

        # Guardar imagen
        idx = 1 + timeSorted.index(round(fileToHour(file, duration.start),2))
        fig.savefig(os.path.join(outdir, f"{idx}.png"), bbox_inches='tight', dpi = 300)
        plt.close(fig)

    # Crear GIF
    images = [imageio.imread(os.path.join(outdir,f"{k+1}.png")) for k in range(len(timeSorted))]
    imageio.mimsave(os.path.join(outdir, f"{outname}.gif"), images, fps=8)


def windspeed_horizontal_contour(wd, prefix, field, start, end, altitude, zoom, min_ws, max_ws, outdir, outname):
    import os, sys
    import numpy as np
    import matplotlib.pyplot as plt
    import imageio
    import cartopy.crs as crs
    import cartopy.feature as cfeature
    from netCDF4 import Dataset, date2num
    from matplotlib.cm import get_cmap
    from datetime import datetime

    color = get_cmap("jet")
    crss = crs.PlateCarree()
    nconts = 200
    levels = np.linspace(min_ws, max_ws, nconts)
    
    # Selección de archivos y tiempos
    duration = timeInterval("duration", start, end)        
    files = selectTimeFrames(select(listFiles(wd), prefix), duration)
    files.sort()
    wfCells = markWindFarmCells(files[0])
    lats, lons, z = loadGrid(files[0]) # Grid fijo
    
    time = [fileToHour(f, duration.start) for f in files]
    indices = np.array(time).argsort()
    timeSorted = [round(time[ind],2) for ind in indices]

    # Array para acumular datos de salida
    planes = []

    for file in files:
        print("Processing " + filename(file))        
        fig, ax = plt.subplots(subplot_kw={'projection': crss}, figsize=(8,6))      
        data = fieldExtract(file,field)        
        plane = np.clip(to_np(interplevel(data, z, altitude)), min_ws, max_ws)

        # Guardar plano en lista
        planes.append(plane)

        ax.set_autoscale_on(False)

        # Contorno de velocidad del viento
        im = ax.contourf(lons, lats, plane, levels=levels, cmap=color, transform=crss, zorder=1, extend= "both")
        
        # Líneas de los parques eólicos
        ax.contour(lons, lats, wfCells, 1, vmin=0.5, vmax=2, transform=crss, colors="k",
                   zorder=20, alpha=0.75, linewidths=0.2)

        # Añadir costa y bordes
        ax.add_feature(cfeature.COASTLINE.with_scale('10m'), linewidth=1)
        ax.add_feature(cfeature.BORDERS.with_scale('10m'), linewidth=1)
        
        # Limites del mapa
        if zoom is not None:
            ax.set_extent(zoom, crs=crss)

        # Formato de ticks de lon/lat
        from cartopy.mpl.ticker import LongitudeFormatter, LatitudeFormatter
        lon_formatter = LongitudeFormatter()
        lat_formatter = LatitudeFormatter()
        ax.xaxis.set_major_formatter(lon_formatter)
        ax.yaxis.set_major_formatter(lat_formatter)

        lon_ticks = np.arange(np.ceil(zoom[0]), np.floor(zoom[1])+1, 3)  
        lat_ticks = np.arange(np.ceil(zoom[2]), np.floor(zoom[3])+1, 2)
        ax.set_xticks(lon_ticks, crs=crss)
        ax.set_yticks(lat_ticks, crs=crss)
        
        # Colorbar
        cbar_ax = fig.add_axes([0.82, 0.15, 0.02, 0.7])  
        cbar = fig.colorbar(im, cax=cbar_ax, orientation='vertical', format='%.1f')
        cbar.set_ticks(np.linspace(min_ws, max_ws, 10))
        cbar.ax.tick_params(labelsize=8)

        fig.subplots_adjust(left=0.07, right=0.8, bottom=0.1, top=0.95)

        # Guardar imagen
        idx = 1 + timeSorted.index(round(fileToHour(file, duration.start),2))
        fig.savefig(os.path.join(outdir, f"{idx}.png"), bbox_inches='tight', dpi=300)
        plt.close(fig)
    
    # Crear GIF
    images = [imageio.imread(os.path.join(outdir,f"{k+1}.png")) for k in range(len(timeSorted))]
    imageio.mimsave(os.path.join(outdir, f"{outname}.gif"), images, fps=8)

       # === Guardar en NetCDF ===
    planes = np.array(planes)  # (time, y, x)
    ncfile = Dataset(os.path.join(outdir, f"{outname}.nc"), "w", format="NETCDF4")

    # Dimensiones
    ncfile.createDimension("time", planes.shape[0])
    ncfile.createDimension("south_north", planes.shape[1])
    ncfile.createDimension("west_east", planes.shape[2])

    # Variables de coordenadas
    times = ncfile.createVariable("time", "f8", ("time",))
    times.units = "hours since " + start
    times.calendar = "standard"
    times[:] = timeSorted

    latitudes = ncfile.createVariable("lat", "f4", ("south_north", "west_east"))
    latitudes.units = "degrees_north"
    latitudes[:, :] = lats

    longitudes = ncfile.createVariable("lon", "f4", ("south_north", "west_east"))
    longitudes.units = "degrees_east"
    longitudes[:, :] = lons

    # Variable principal
    ws = ncfile.createVariable("windspeed", "f4", ("time", "south_north", "west_east"), zlib=True)
    ws.units = "m s-1"
    ws.long_name = f"Horizontal windspeed at {altitude} m"
    ws[:, :, :] = planes

    ncfile.description = f"Horizontal windspeed contours at {altitude} m"
    ncfile.history = "Created " + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ncfile.source = "windspeed_horizontal_contour function"
    ncfile.close()

def windspeed_horizontal_contour_old_old(wd, prefix, field, start, end, altitude, zoom, min_ws, max_ws, outdir, outname):
    from matplotlib.cm import get_cmap
    import cartopy.crs as crs
    from cartopy.mpl.ticker import (LongitudeFormatter, LatitudeFormatter)
    import matplotlib.animation as anim

    color = get_cmap("jet")
    crss = crs.PlateCarree()
    nconts = 200
    levels = [min_ws + (max_ws - min_ws) / (nconts-1) * i for i in range(nconts)]
    
    # find wind-farms footprint using the power field in any file
    duration = timeInterval("duration", start, end)        
    files = selectTimeFrames(select(listFiles(wd), prefix), duration)
    wfCells = markWindFarmCells(files[0])
    lats, lons, z = loadGrid(files[0]) # Grid is assumed not to change with time
    
    # First create time-sorting array to name files properly
    time = []
    for file in files:
        time.append(fileToHour(file, duration.start))
    indices = np.array(time).argsort()
    timeSorted = [round(time[ind],2) for ind in indices]
    
    #wrfInputFile = "/home/hydro/karim/wrf_master_class/boundary_files/wrfinput_d03"
    
    for file in files:
        print("Processing " + filename(file))        
        fig, ax = plt.subplots(ncols=1, nrows = 1, subplot_kw={'projection': crss}, figsize=(6,4))      
        data = fieldExtract(file,field)        
        plane = np.clip(to_np(interplevel(data, z, altitude)), min_ws, max_ws)
        
        im = ax.contourf(lons, lats, plane, levels, cmap=color, transform=crss, zorder=1)
        
        ax.contour(lons, lats, wfCells, 1, vmin = 0.5, vmax = 2, transform=crss, colors = "k",
                zorder=20, alpha = 0.75, linewidths = 0.1)
        
        # Añadir costa y bordes
        ax.add_feature(cfeature.COASTLINE.with_scale('10m'), linewidth=1)
        ax.add_feature(cfeature.BORDERS.with_scale('10m'), linewidth=1)
        
        ax.yaxis.tick_left()

        lonStep = 0.5
        latStep = 0.3
        
        ax.set_xticks([round(q,1) for q in np.arange(zoom[0]+lonStep, zoom[1], lonStep)], crs=crss)
        ax.set_yticks([round(q,1) for q in np.arange(zoom[2]+latStep, zoom[3], latStep)], crs=crss)
        
        lon_formatter = LongitudeFormatter(zero_direction_label=True)
        lat_formatter = LatitudeFormatter()
        
        ax.xaxis.set_major_formatter(lon_formatter)
        ax.yaxis.set_major_formatter(lat_formatter)
        ax.set_extent(zoom)
        ax.tick_params(axis='both', which='major', labelsize=5)
        ax.grid(False)
        
        plt.title(getTimeStamp(file))

        cb_ax = fig.add_axes([0.2, 0.2, 0.6, 0.02])
        cbar = fig.colorbar(im, cax=cb_ax, orientation='horizontal', format='%.1f')
        cbar.ax.tick_params(labelsize=5) 
        ticks = np.linspace(min_ws, max_ws, 10)
        cbar.set_ticks(ticks)

        # cbar.ax.set_title(fieldUnit(self.field), fontsize = 6, x=1.05, y=0.1, pad=0)
        fig.subplots_adjust(bottom=0.14, top=0.98, left=0.08, right=0.97, wspace=0.05, hspace=0.05)
        fig.savefig(os.path.join(outdir, str(1+timeSorted.index(round(fileToHour(file, duration.start),2))) + ".png"), dpi=300)
        fig.clf()
        
        plt.close(fig)
        # plt.pause(0.5)
    
    import imageio
    images = []
    for k in range(len(timeSorted)):
        images.append(imageio.imread(os.path.join(outdir,str(int(k+1))+".png")))
    imageio.mimsave(os.path.join(outdir,outname+".gif"), images, fps = 8)

def wind_deficit_gif(wd, prefix, field, start, end, nc_with, nc_no, outdir, outname,
                     vmin=-3, vmax=3, zoom=None, nconts=200):

    import xarray as xr
    import numpy as np
    import matplotlib.pyplot as plt 
    import imageio
    import os
    import cartopy.crs as ccrs
    import cartopy.feature as cfeature
    from matplotlib.cm import get_cmap

    """
    Calcula el déficit de viento entre dos simulaciones y crea un GIF con línea de costa y contornos de celdas WRF.

    Parámetros
    ----------
    nc_with : str
        Ruta al NetCDF con wakes (con estelas).
    nc_no : str
        Ruta al NetCDF sin wakes (campo limpio).
    wfCells : 2D array
        Matriz (lat, lon) con las celdas de los parques eólicos (ej. 0/1).
    outdir : str
        Directorio de salida para PNG y GIF.
    outname : str
        Nombre base para los ficheros de salida.
    vmin, vmax : float
        Rango de valores para el colorbar (déficit de viento, m/s).
    zoom : list [lon_min, lon_max, lat_min, lat_max], opcional
        Extensión geográfica para el mapa.
    nconts : int
        Número de niveles para los contornos de déficit.
    """

    # === Cargar datasets ===
    ds_with = xr.open_dataset(outdir+"/"+nc_with)
    ds_no   = xr.open_dataset(outdir+"/"+nc_no)

    ws_with = ds_with["windspeed"]
    ws_no   = ds_no["windspeed"]

    # === Calcular déficit ===
    deficit = ws_no - ws_with
    deficit.name = "windspeed_deficit"
    deficit.attrs["units"] = "m s-1"
    deficit.attrs["long_name"] = "Déficit de velocidad (sin estelas - con estelas)"

    # === Guardar déficit en NetCDF ===
    os.makedirs(outdir, exist_ok=True)
    nc_outfile = os.path.join(outdir, f"{outname}.nc")
    deficit.to_dataset().to_netcdf(nc_outfile)
    print(f"[OK] NetCDF con déficit guardado en: {nc_outfile}")

    # === Extraer lon/lat ===
    lons = ds_with["lon"].values
    lats = ds_with["lat"].values

    # === Crear subcarpeta para las imágenes ===
    img_dir = os.path.join(outdir, "figuras_deficit")
    os.makedirs(img_dir, exist_ok=True)

    # === Configuración de colores ===
    color = get_cmap("RdBu_r")
    levels = np.linspace(vmin, vmax, nconts)

    # find wind-farms footprint using the power field in any file
    duration = timeInterval("duration", start, end)        
    files = selectTimeFrames(select(listFiles(wd), prefix), duration)
    wfCells = markWindFarmCells(files[0])
    lats, lons, z = loadGrid(files[0])

    # === Dibujar mapas y guardarlos ===
    images = []
    for i, t in enumerate(deficit.time.values):
        fig, ax = plt.subplots(subplot_kw={'projection': ccrs.PlateCarree()},
                               figsize=(8,6))
        ax.set_title(f"Velocity deficit (m/s) - {np.datetime_as_string(t, unit='h')}")

        if zoom is not None:
            ax.set_extent(zoom, crs=ccrs.PlateCarree())

        # Plot del campo de déficit
        field = deficit.sel(time=t).values
        im = ax.contourf(lons, lats, field, levels=levels,
                         cmap=color, transform=ccrs.PlateCarree(), extend="both")

        # Contornos de celdas WRF (parques eólicos)
        ax.contour(lons, lats, wfCells, levels=[0.5], transform=ccrs.PlateCarree(),
                   colors="k", linewidths=0.5, alpha=0.75, zorder=20)

        # Línea de costa y fronteras
        ax.add_feature(cfeature.COASTLINE.with_scale('10m'), linewidth=1)
        ax.add_feature(cfeature.BORDERS.with_scale('10m'), linewidth=0.5)

        # Colorbar
        cbar = plt.colorbar(im, ax=ax, orientation="vertical", shrink=0.7, pad=0.05)
        cbar.set_label("Déficit (m/s)")

        # Guardar figura
        fname = os.path.join(img_dir, f"deficit_{i:03d}.png")
        plt.savefig(fname, dpi=200, bbox_inches="tight")
        plt.close(fig)
        images.append(imageio.imread(fname))

    # === Crear GIF ===
    gif_path = os.path.join(outdir, f"{outname}.gif")
    imageio.mimsave(gif_path, images, fps=5)
    print(f"[OK] GIF guardado en: {gif_path}")
    print(f"[OK] Figuras individuales guardadas en: {img_dir}")

def closestCell(locLat, locLon, lats, lons):
    minDist = 1000000
    for j in range(lats.shape[0]):
        for i in range(lats.shape[1]):
            ds2 = (lats[j,i]-locLat)**2 + (lons[j,i]-locLon)**2
            if ds2 < minDist:
                minDist = ds2
                isol = i
                jsol = j
    return isol,jsol

def horizontalInterpolation(data, lat, lon, lats, lons, ic, jc):
    if lon >= lons[jc,ic]:
        islope = (data[:,jc,ic+1] - data[:,jc,ic]) / ((lons[jc,ic+1] - lons[jc,ic]))
    else:
        islope = (data[:,jc,ic] - data[:,jc,ic-1]) / ((lons[jc,ic] - lons[jc,ic-1]))
    
    if lat >= lats[jc,ic]:
        jslope = (data[:,jc+1,ic] - data[:,jc,ic]) / ((lats[jc+1,ic] - lats[jc,ic]))
    else:
        jslope = (data[:,jc,ic] - data[:,jc-1,ic]) / ((lats[jc,ic] - lats[jc-1,ic]))
    dphi = islope * ((lon - lons[jc,ic])) + jslope * ((lat - lats[jc,ic]))
    return data[:,jc,ic] + dphi[:]    

def create_windrose(wd, prefix, start, end, locLat, locLon, altitude, outdir, outname):
    from windrose import WindroseAxes

    duration = timeInterval("duration", start, end) 
    files = selectTimeFrames(select(listFiles(wd), prefix), duration)
    lats, lons, z = loadGrid(files[0])
    ic, jc  = closestCell(locLat, locLon, lats, lons)
    zholder = np.array(horizontalInterpolation(z, locLat, locLon, lats, lons, ic, jc))
    
    # Interpolate in z once since the grid does not change
    kn = (np.abs(np.array(zholder)-altitude)).argmin()
    if zholder[kn] > altitude:
        ib = kn-1
        ia = kn
        wb = (zholder[ia] - altitude) / (zholder[ia] - zholder[ib])
    elif zholder[kn] < altitude:
        ib = kn
        ia = kn+1
        wb = (zholder[ia] - altitude) / (zholder[ia] - zholder[ib])
    else:
        ib = kn
        wb = 1

    ws = []
    wd = []
    time = []
    for file in files:
        print("Processing " + filename(file))  
        time.append(fileToHour(file, duration.start))
        
        u = to_np(getvar(Dataset(file), "ua"))
        v = to_np(getvar(Dataset(file), "va"))

        wd_field = np.arctan2(v, u) * 180.0/np.pi # + 180
        ws_field = np.sqrt(np.power(u, 2) + np.power(v, 2))        
        
        wd_vec = np.array(horizontalInterpolation(wd_field, locLat, locLon, lats, lons, ic, jc))
        ws_vec = np.array(horizontalInterpolation(ws_field, locLat, locLon, lats, lons, ic, jc))

        ws.append(ws_vec[ib]*wb + ws_vec[ib+1]*(1-wb))
        wd.append(wd_vec[ib]*wb + wd_vec[ib+1]*(1-wb))
        
    # sort time
    indices = np.array(time).argsort()
    ws = [ws[ind] for ind in indices]
    wd = [wd[ind] for ind in indices]
    time = [time[ind] for ind in indices]

    ax = WindroseAxes.from_ax()
    ax.bar(wd, ws, opening=0.8, edgecolor="white")
    ax.set_legend()
    ax.figure.savefig(os.path.join(outdir, outname+".png"), dpi=300)
    
    f = open(os.path.join(outdir,outname+".csv"),"w")
    f.write("time,wind speed (m/s), wind direction (deg),\n")
    for t, uu, dd in zip(time, ws, wd): f.write(str(t) + "," + str(uu) + "," + str(dd) + ",\n")
    f.close()
    
    return ax

def fetch_turbine_thrust_power(wd, prefix, start, end, farm_name, turbines_file, farms_file, path_to_table, outdir, outname):
    from scipy.interpolate import interp1d
    
    _, _, turbines_type, farms_index = read_turbine_coords(turbines_file)
    farm_names = read_farm_names(farms_file)
    if farm_name not in farm_names:
        print("Fatal: " + farm_name + "is not listed in  " + farm_names)
        return

    farm_index = farm_names.index(farm_name)
    for t, f in zip(turbines_type,farms_index):
        if farm_index+1 == f:
            turbine_type = t
            break
    
    duration = timeInterval("duration", start, end) 
    files = selectTimeFrames(select(listFiles(wd), prefix), duration)
    stored_ijk = []
    time = []
    farmpower = []
    farmspeed = []
    for file in files:
        print("Processing " + filename(file))
        time.append(fileToHour(file, duration.start))
        _, _, _, _, _, stored_ijk, turbinepowers = singleFrameTurbineFieldStats(file, stored_ijk, "power".upper(), farms_index, len(farm_names))
        _, _, _, _, _, _, turbinespeeds = singleFrameTurbineFieldStats(file, stored_ijk, "turbineWS".upper(), farms_index, len(farm_names))
        farmpower.append(turbinepowers[farm_index])
        farmspeed.append(turbinespeeds[farm_index])

    indices = np.array(time).argsort()
    timeSorted = [time[ind] for ind in indices]
    farmpower = [farmpower[ind] for ind in indices]
    farmspeed = [farmspeed[ind] for ind in indices]
    
    # calculate turbine thrust from turbine table
    table_ws, table_ct, _ = read_turbine_table(os.path.join(path_to_table, "wind-turbine-" + str(int(turbine_type)) + ".tbl"))
    f = interp1d(table_ws, table_ct)
    farmthrust = []
    for s in farmspeed: farmthrust.append([f(w).max() for w in s])

    # export csv
    for field, name in zip([farmspeed, farmpower, farmthrust], ["turbine_windspeed", "turbine_power", "turbine_thrust"]):
        outfile = open(os.path.join(outdir,outname + "-" + name + ".csv"), "w")
        if name == "turbine_windspeed":
            unit = "m/s"
        elif name == "turbine_power":
            unit = "MW"
        elif name == "turbine_thrust":
            unit = "-"
            
        line = "Time [hr],"
        for i in range(len(farmpower[0])): line += "T" + str(i+1) + " [" + unit + "],"
        outfile.write(line + "\n")
        
        scale = 1
        if name == "turbine_power": scale = 1000000.0

        for k in range(len(timeSorted)):
            line = str(round(timeSorted[k],2))+ ","
            for j in range(len(field[k])): line += str(round(field[k][j]/scale,2)) + ","
            outfile.write(line + "\n")
        outfile.close()
        
        ## time averaged
        outfile = open(os.path.join(outdir,outname + "-" + name + "_time_averaged.csv"), "w")
        outfile.write("Turbine index," + name + ",\n")
        time_avg_field = 0
        for k in range(len(timeSorted)): time_avg_field += np.array(field[k][:])
        time_avg_field /= len(timeSorted)
        for k in range(len(time_avg_field)): outfile.write(str(k+1) + "," + str(round(time_avg_field[k]/scale,2)) + ",\n")
        outfile.close()
    
def read_turbine_table(file):
    lines = (open(file,"r")).readlines()
    return  [float(splitline(line, "\t")[0]) for line in lines[2:] if len(line.strip()) > 0], \
            [float(splitline(line, "\t")[1]) for line in lines[2:] if len(line.strip()) > 0], \
            [float(splitline(line, "\t")[2]) for line in lines[2:] if len(line.strip()) > 0]
            
def create_line(start_point, end_point, num_points):
    return np.linspace(start_point[0], end_point[0], num_points, endpoint = True), \
        np.linspace(start_point[1], end_point[1], num_points, endpoint = True)
            
def transect(wd, prefix, field, start, end, start_points, end_points, num_points, altitude, outdir, outname):
    duration = timeInterval("duration", start, end) 
    files = selectTimeFrames(select(listFiles(wd), prefix), duration)
    
    # load grid. assume constant in time
    lats, lons, z = loadGrid(files[0])
    field_vec = [[[] for j in start_points] for f in files]
    time = []
    
    icss = []
    jcss = []
    ibss = []
    wbss = []
    latslines = []
    lonslines = []
    for start_point, end_point, jj in zip(start_points, end_points, range(len(start_points))):
        # Handle closest cell and zvertical once
        ics = []
        jcs = []
        ibs = []
        wbs = []
        print("Intersecting transect " + str(jj+1) + " with grid...")
        latsline, lonsline = create_line(start_point, end_point, num_points)
        latslines.append(latsline)
        lonslines.append(lonsline)
        
        for locLat, locLon in zip(latsline, lonsline):
            ic, jc  = closestCell(locLat, locLon, lats, lons)
            z_vertical = np.array(horizontalInterpolation(z, locLat, locLon, lats, lons, ic, jc))
            ics.append(ic)
            jcs.append(jc)
            
            # vertical interpolation weights
            kn = (np.abs(np.array(z_vertical)-altitude)).argmin()
            if z_vertical[kn] > altitude:
                ib = kn-1
                ia = kn
                wb = (z_vertical[ia] - altitude) / (z_vertical[ia] - z_vertical[ib])
            elif z_vertical[kn] < altitude:
                ib = kn
                ia = kn+1
                wb = (z_vertical[ia] - altitude) / (z_vertical[ia] - z_vertical[ib])
            else:
                ib = kn
                wb = 1
            ibs.append(ib)
            wbs.append(wb)
        icss.append(ics)
        jcss.append(jcs)
        ibss.append(ibs)
        wbss.append(wbs)
         
    ifile = -1       
    for file in files:
        print("Processing " + filename(file))
        ifile += 1
        ws = fieldExtract(file, field)
        time.append(fileToHour(file, duration.start))
        for j in range(len(start_points)):
            latsline = latslines[j]
            lonsline = lonslines[j]
            ics = icss[j]
            jcs = jcss[j]
            ibs = ibss[j]
            wbs = wbss[j]
            for locLat, locLon, ipoint in zip(latsline, lonsline, range(len(latsline))):
                vertical_profile = np.array(horizontalInterpolation(ws, locLat, locLon, lats, lons, ics[ipoint], jcs[ipoint]))
                ib = ibs[ipoint]
                wb = wbs[ipoint]
            
                # save this point    
                field_vec[ifile][j].append(vertical_profile[ib]*wb + vertical_profile[ib+1]*(1-wb))
    
    indices = np.array(time).argsort()
    time = [time[ind] for ind in indices]
    time_avg_field = [0 for j in start_points]
    for j in range(len(start_points)):
        for f in field_vec:
            time_avg_field[j] += np.array(f[j]) / len(time)
    
    # export results
    for j in range(len(start_points)):
        latsline = latslines[j]
        lonsline = lonslines[j]
        avg = time_avg_field[j]
        outfile = open(os.path.join(outdir,outname + "_" + str(j+1) + ".csv"), "w")
        line = "Point (Lat/lon) / Time [hr], time_average,"
        for t in time: line += str(round(t,2)) + ","
        outfile.write(line + "\n")
        for ipoint in range(len(latsline)):
            line = "(" + str(round(latsline[ipoint],4)) + "/" + str(round(lonsline[ipoint],4)) + "),"
            line += str(round(avg[ipoint],2)) + ","
            for itime in range(len(time)):
                line += str(round(field_vec[itime][j][ipoint],2)) + ","
            outfile.write(line + "\n")
        outfile.close()   
    
    figs = []
    for j in range(len(start_points)):
        fig = plt.figure(figsize=(6,4))
        ax = plt.axes()
        xaxis = [i+1 for i in range(len(lonsline))]
        ax.plot(xaxis, time_avg_field[j], c = "k", marker='o', markersize = 7, 
                markerfacecolor = "white", markeredgecolor = "k") 
        ax.set_title(outname + " " + str(j+1))    
        ax.set_ylabel("wind speed [m/s]")
        labels = [str(round(la,3)) + (" N" if la >0 else " S")  + "\n" + str(round(lo,3)) + (" E" if lo >0 else " W") for la, lo in zip(latsline, lonsline)]
        ax.set_xticks(xaxis)
        ax.set_xticklabels(labels, rotation = 90, fontsize = 6) 
        fig.subplots_adjust(bottom=0.14, top=0.98, left=0.08, right=0.97, wspace=0.05, hspace=0.05)
        figs.append(fig)
    return figs

def identify_dense_cells(wd, host_cell_file, density, geo_file, zoom, bounds, coords_file, farmnames_file):
    import cartopy.feature as cfeature
    import cartopy.crs as crs
    from cartopy.mpl.gridliner import LONGITUDE_FORMATTER, LATITUDE_FORMATTER
    from mpl_toolkits.axes_grid1.inset_locator import mark_inset
    
    # matplotlib.use('Agg')
    
    # Style
    bndColor = "red"
    turbSize = 0.05
    
    ncfile = Dataset(geo_file)
    lats_grid = ncfile.variables["XLAT_M"][0] 
    lons_grid = ncfile.variables["XLONG_M"][0]
    
    # Read host cells
    file = open(host_cell_file, "r")
    lines = file.readlines()
    lats = []
    lons = []
    for line in lines[1:]:
        i = int(splitline(line,",")[0])
        j = int(splitline(line,",")[1])
        nturbs = int(splitline(line,",")[2])
        if nturbs == density: 
            lats.append(lats_grid[j,i])
            lons.append(lons_grid[j,i])
    file.close()

    crss = crs.PlateCarree()
    fig = plt.figure(figsize=(9, 5))
    ax = plt.axes(projection=crss)
    colors = loadDefaultColors()
    if bndColor in colors: colors[colors.index(bndColor)] = "darkolivegreen"

    land = cfeature.NaturalEarthFeature(category="physical", scale="50m",
                                facecolor=cfeature.COLORS['land'],
                                name="land",edgecolor='face')
    
    #water = cfeature.NaturalEarthFeature(category="physical", scale="50m",
    #                            facecolor=cfeature.COLORS['water'],
    #                            name="ocean", edgecolor='face')
                    
    border = cfeature.NaturalEarthFeature(category="cultural", scale="50m",
                                facecolor="none",
                                name="admin_0_countries", edgecolor='face')

    ax.set_extent(bounds)

    turbine_lats, turbine_lons, _, farm_index = read_turbine_coords(coords_file)
    farm_names = read_farm_names(farmnames_file)
        
    for kt in range(len(turbine_lats)):
        ax.scatter(turbine_lons[kt], turbine_lats[kt], s = turbSize,c=colors[int(farm_index[kt])-1], zorder=2)

    ax.add_feature(land, linewidth=.25, edgecolor="black")
    #ax.add_feature(water, linewidth=.25, edgecolor="black")   
    ax.add_feature(border, linewidth=.25, edgecolor="black")
    ax.coastlines('50m', linewidth=0.8)
    gl = ax.gridlines(draw_labels=True, crs=crss, color = "lightgray", alpha = 0.75)
    gl.xlabels_bottom = False
    gl.ylabels_left = False
    gl.xlines = True
    gl.ylines = True
    gl.xformatter = LONGITUDE_FORMATTER
    gl.yformatter = LATITUDE_FORMATTER

    ax2 = plt.axes([0.08, 0.05, 0.4, 0.35], projection=crss) 
    ax2.set_xlim(zoom[0], zoom[1])
    ax2.set_ylim(zoom[2], zoom[3])
    plt.locator_params(axis='y', nbins=4)
    plt.locator_params(axis='x', nbins=4)
    mark_inset(ax, ax2, loc1=2, loc2=4, fc="none", ec='k', zorder=200)     
    
    for kt in range(len(turbine_lats)):
        ax2.scatter(turbine_lons[kt], turbine_lats[kt], s = turbSize,c=colors[int(farm_index[kt])-1], zorder=2)
        
    # plot dense cells
    for la,lo in zip(lats,lons):
        ax2.scatter(lo, la, s = turbSize * 30, c = "tab:red", zorder=200)

    for farm in farm_names:
        loc = windFarmNameLocation(farm)
        ax2.text(loc[0], loc[1], printedWindFarmsNames(farm), fontsize = 8, zorder=100)

    ax2.add_feature(land, linewidth=.25, edgecolor="black")
    #ax2.add_feature(water, linewidth=.25, edgecolor="black")   
    ax2.add_feature(border, linewidth=.25, edgecolor="black")
    ax2.coastlines('50m', linewidth=0.8)
    gl = ax2.gridlines(draw_labels=True, color = "lightgray", alpha = 0.75)
    gl.xlabels_top = False
    gl.ylabels_right = False
    gl.xlines = True
    gl.ylines = True
    gl.xformatter = LONGITUDE_FORMATTER
    gl.yformatter = LATITUDE_FORMATTER

    fig.savefig(os.path.join(wd, "dense_cells_level_" + str(density) + ".png"))
    return fig

def get_windfarm_cells(file, coords_file, num_windfarms):

    lats, lons, turbine_types, farm_indices = \
        read_turbine_coords(coords_file)

    cell_farms = {}
    farm_cells = [{} for _ in range(num_windfarms)]

    outside_count = 0

    with Dataset(file) as nc:

        ny = len(nc.dimensions["south_north"])
        nx = len(nc.dimensions["west_east"])

        for lat, lon, turbine_type, farm in zip(
            lats, lons, turbine_types, farm_indices
        ):

            xy = ll_to_xy(nc, lat, lon, meta=False)

            i = int(xy[0])
            j = int(xy[1])

            farm_idx = int(farm) - 1

            if not 0 <= farm_idx < num_windfarms:
                raise ValueError(f"Invalid farm index: {farm}")

            if not (0 <= i < nx and 0 <= j < ny):
                outside_count += 1
                continue

            cell = (j, i)

            if cell not in cell_farms:
                cell_farms[cell] = {}

            if farm_idx not in cell_farms[cell]:
                cell_farms[cell][farm_idx] = 0

            cell_farms[cell][farm_idx] += 1

    # Calculate allocation weights

    shared_count = 0

    print("\n========== Shared Grid Cells ==========", flush=True)

    for cell, farms in cell_farms.items():

        total_turbines = sum(farms.values())

        if len(farms) > 1:

            shared_count += 1

            print(
                f"Shared cell {cell}: "
                f"Farm turbine counts = {farms}",
                flush=True
            )

        for farm_idx, count in farms.items():

            weight = count / total_turbines

            farm_cells[farm_idx][cell] = weight

    print(f"\nTotal occupied cells: {len(cell_farms)}")
    print(f"Total shared cells: {shared_count}")
    print(f"Turbines outside domain: {outside_count}")
    print("=======================================\n")

    return farm_cells
    
def singleFramePowerStats(file, farm_cells):

    with Dataset(file) as nc:

        power = np.ma.filled(
            nc.variables["POWER"][0], np.nan
        )

    totals = []

    for cells in farm_cells:

        total_power = 0.0

        for (j, i), weight in cells.items():

            total_power += power[j, i] * weight

        totals.append(total_power)

    return totals
    
def read_turbine_power_curve(tbl_file):

    with open(tbl_file, "r") as f:

        npoints = int(f.readline().strip())

        hub_height, rotor_diameter, standing_ct, rated_power = \
            map(float, f.readline().split())

        curve = np.loadtxt(f, ndmin=2)

    if curve.shape != (npoints, 3):
        raise ValueError(
            f"Invalid curve dimensions in {tbl_file}: "
            f"expected ({npoints}, 3), found {curve.shape}"
        )

    if np.any(np.diff(curve[:, 0]) <= 0):
        raise ValueError(
            f"Wind speeds must be increasing in {tbl_file}"
        )

    return {
        "filename": os.path.basename(tbl_file),
        "npoints": npoints,
        "hub_height": hub_height,
        "rotor_diameter": rotor_diameter,
        "standing_ct": standing_ct,
        "rated_power": rated_power * 1e6,
        "wind_speed": curve[:, 0],
        "thrust_coefficient": curve[:, 1],
        "power": curve[:, 2] * 1e3
    }
    
def read_all_turbine_power_curves(path_data):

    turbine_curves = {}

    pattern = os.path.join(
        path_data, "wind-turbine-*.tbl"
    )

    files = sorted(glob.glob(pattern))

    if not files:
        raise FileNotFoundError(
            f"No wind turbine tables found in {path_data}"
        )

    for file in files:

        if not os.path.isfile(file):
            continue

        name = os.path.basename(file)

        match = re.fullmatch(
            r"wind-turbine-(\d+)\.tbl", name
        )

        if match is None:
            continue

        turbine_type = int(match.group(1))

        if turbine_type in turbine_curves:
            raise ValueError(
                f"Duplicate turbine type: {turbine_type}"
            )

        turbine_curves[turbine_type] = \
            read_turbine_power_curve(file)

    if not turbine_curves:
        raise ValueError("No valid turbine tables found.")

    print(
        f"\nTotal turbine types loaded: {len(turbine_curves)}",
        flush=True
    )

    for turbine_type, turbine in sorted(turbine_curves.items()):

        print(
            f"Type {turbine_type:3d} | "
            f"Hub height: {turbine['hub_height']:6.1f} m | "
            f"Rotor diameter: {turbine['rotor_diameter']:6.1f} m | "
            f"Rated power: {turbine['rated_power']/1e6:6.2f} MW | "
            f"Curve points: {turbine['npoints']}",
            flush=True
        )

    return turbine_curves    
    
def turbine_power_at_speed(
    turbine_type, wind_speed, turbine_curves
):

    turbine = turbine_curves[turbine_type]

    return np.interp(
        wind_speed,
        turbine["wind_speed"],
        turbine["power"],
        left=0.0,
        right=0.0
    )
    

def check_turbine_types(coords_file, turbine_curves):

    _, _, turbine_types, _ = read_turbine_coords(coords_file)

    unique_types, counts = np.unique(
        turbine_types, return_counts=True
    )

    print("\n========== Turbine Inventory ==========", flush=True)

    print(f"Total turbines: {len(turbine_types)}", flush=True)
    print(f"Number of turbine types: {len(unique_types)}", flush=True)

    for turbine_type, count in zip(unique_types, counts):

        if turbine_type not in turbine_curves:
            raise ValueError(
                f"Missing power curve for turbine type {turbine_type}"
            )

        turbine = turbine_curves[turbine_type]

        print(
            f"Type {turbine_type:3d} | "
            f"Turbines: {count:5d} | "
            f"Hub height: {turbine['hub_height']:.1f} m | "
            f"Rated power: {turbine['rated_power']/1e6:.2f} MW",
            flush=True
        )

    print("All required turbine curves are available.", flush=True)
    print("=======================================\n", flush=True)

    return unique_types, counts