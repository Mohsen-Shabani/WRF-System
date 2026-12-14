! To run:
! gfortran $(nf-config --fflags) test_netcdf.f90  $(nf-config --flibs) -o out && ./out
program test_netcdf

    use netcdf
    implicit none

    integer :: ncid
    integer :: status

    status = nf90_create("test_netcdf.nc", NF90_CLOBBER, ncid)

    if (status /= nf90_noerr) then
        print *, "ERROR:", trim(nf90_strerror(status))
        stop 1
    endif

    status = nf90_close(ncid)

    if (status /= nf90_noerr) then
        print *, "ERROR:", trim(nf90_strerror(status))
        stop 2
    endif

    print *, "SUCCESS: Fortran + NetCDF"

end program test_netcdf