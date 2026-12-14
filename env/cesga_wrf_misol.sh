# ==========================================================================
# CESGA environment for WRF 4.7.1 / WPS 4.7.0
# ==========================================================================

# --------------------------------------------------------------------------
# Environment identification
# Used only by my custom Bash prompt
# --------------------------------------------------------------------------
export WRF_ENV_NAME="WRF-MISOL"


# --------------------------------------------------------------------------
# CESGA software stack
# --------------------------------------------------------------------------
module swap cesga/2020 cesga/2025 2>/dev/null || true
module load cesga/2025

# Compiler
module load gcc/system

# MPI
module load openmpi/4.1.8

# NetCDF
module load netcdf/4.9.3
module load netcdf-fortran/4.6.2


# --------------------------------------------------------------------------
# WRF / WPS directories
# --------------------------------------------------------------------------
export WRF_DIR="$HOME/SRC/WRF-System/WRF-MISOL"
export WPS_DIR="$HOME/SRC/WRF-System/WPS-MISOL"
export WPS_GEOG_DIR="$LUSTRE/WRF-System-Storage/static/WPS_GEOG"
export WRF_RUN_ROOT="$LUSTRE/WRF-System-Storage/RUNS"
# --------------------------------------------------------------------------
# NetCDF
#
# CESGA installs NetCDF-C and NetCDF-Fortran in separate prefixes.
# --------------------------------------------------------------------------
export NETCDF="$(nf-config --prefix)"
export NETCDF_C="$(nc-config --prefix)"


# --------------------------------------------------------------------------
# WRF NetCDF settings
# --------------------------------------------------------------------------
export WRFIO_NCD_LARGE_FILE_SUPPORT=1


# --------------------------------------------------------------------------
# Stack size
# Important for WRF compilation and execution
# --------------------------------------------------------------------------
ulimit -s unlimited


# ==========================================================================
# END WRF ENVIRONMENT
# ==========================================================================