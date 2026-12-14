# Grid geometry reference

> **WRF-System Workflow**
> Developed and maintained by Mohsen Shabani  
> Contact: shabani.mohsen@outlook.com  
> Designed for the CESGA FinisTerrae III (FT3) HPC system, Galicia, Spain.  
> Copyright (c) 2026 Mohsen Shabani  
> License: MIT (`SPDX-License-Identifier: MIT`).


These four alternative geometry fragments are retained from the research notes. They are not standalone case configurations. Select one geometry, copy its shared keys into `&shared`, and move `parent_time_step_ratio` into `&wrf_domains`. Set `&wps_time` and `&wrf_time` independently in the complete case. WPS uses `parent_id=1` for the outermost domain. Confirm nesting, map projection and domain-specific model options before running.

```fortran
!OLD
&shared
 max_dom = 3,

parent_id         = 1, 1, 1,
parent_grid_ratio = 1, 3, 3,
i_parent_start    = 1, 31, 24,
j_parent_start    = 1, 51, 24,
e_we              = 101, 115, 67,
e_sn              = 101, 70, 73,
dx = 9000,
dy = 9000,

/

!NEW D01+100km
&domains
 max_dom           = 3,
 parent_id         = 1, 1, 1,
 parent_grid_ratio = 1, 3, 3,


 i_parent_start    = 1, 42, 35,
 j_parent_start    = 1, 62, 35,
 e_we              = 123, 115, 67,
 e_sn              = 123, 70,  73,

 parent_time_step_ratio = 1, 3, 3,

 dx = 9000,
 dy = 9000,
/



!NEW D01+100km
&domains
 max_dom           = 3,
parent_id         = 1,  1,   1,
parent_grid_ratio = 1,  5,   5,

i_parent_start    = 1, 38,  32,
j_parent_start    = 1, 56,  32,

e_we              = 111, 171, 101,
e_sn              = 111, 106, 106,

 parent_time_step_ratio = 1, 5, 5,

dx = 10000,
dy = 10000,
/


!NEW D01+100km
&domains
 max_dom           = 3,
parent_id         = 1,  1,   1,
parent_grid_ratio = 1,  5,   5,

i_parent_start    = 1, 26,  22,
j_parent_start    = 1, 38,  22,

e_we              = 75, 116, 66,
e_sn              = 75, 71,  71,

 parent_time_step_ratio = 1, 5, 5,

dx = 15000,
dy = 15000,
/





```
