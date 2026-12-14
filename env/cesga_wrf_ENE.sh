# ==========================================================================
# CESGA environment for WRF 4.3.3 / WPS 4.2
# ==========================================================================

# --------------------------------------------------------------------------
# Environment identification
# Used only by my custom Bash prompt
# --------------------------------------------------------------------------
export WRF_ENV_NAME="WRF-4.3.3_ENE"

# --------------------------------------------------------------------------
# CESGA software stack
# --------------------------------------------------------------------------
# module --force purge
# module load cesga/2020
# module load intel/2021.3.0 impi/2021.3.0
# module load netcdf/4.8.1
# module load netcdf-fortran/4.5.3
# module load jasper/2.0.33


module --force purge
module load cesga/2020 
module load gcc/system 
module load openmpi/4.1.1_hwl 
module load netcdf-fortran/4.5.3 
module load pnetcdf/1.12.2 
module load jasper/1.900.1


# --------------------------------------------------------------------------
# WRF / WPS directories
# --------------------------------------------------------------------------

export WRF_DIR="$HOME/run_ENE"
export WPS_DIR="$HOME/SRC/WRF-System/WPS"
# export WPS_DIR="$HOME/run_ENE/WPS-4.2_II"

export WPS_GEOG_DIR="$LUSTRE/WRF-System-Storage/static/WPS_GEOG"
export WRF_RUN_ROOT="$LUSTRE/WRF-System-Storage/RUNS"


# --------------------------------------------------------------------------
# NetCDF
# --------------------------------------------------------------------------

export NETCDF="$(nf-config --prefix)"
export NETCDF_C="$(nc-config --prefix)"


# --------------------------------------------------------------------------
# WRF settings
# --------------------------------------------------------------------------

export WRFIO_NCD_LARGE_FILE_SUPPORT=1

ulimit -s unlimited