! To run:
! mpif90 test_mpi.f0' -o out && ./out

program test_mpi

    use mpi
    implicit none

    integer :: ierr
    integer :: rank
    integer :: nprocs

    call MPI_Init(ierr)

    call MPI_Comm_rank(MPI_COMM_WORLD, rank, ierr)
    call MPI_Comm_size(MPI_COMM_WORLD, nprocs, ierr)

    print *, "SUCCESS: MPI rank", rank, "of", nprocs

    call MPI_Finalize(ierr)

end program test_mpi