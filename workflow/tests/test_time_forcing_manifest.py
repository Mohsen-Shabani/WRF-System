#!/usr/bin/env python3
# =============================================================================
# WRF-System Workflow
# Developed and maintained by Mohsen Shabani
# Contact: shabani.mohsen@outlook.com
# Designed for the CESGA FinisTerrae III (FT3) HPC system, Galicia, Spain.
#
# Copyright (c) 2026 Mohsen Shabani
# SPDX-License-Identifier: MIT
# =============================================================================

"""Local regressions for the initial release; no WRF, WPS or Slurm required."""
import copy
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'lib'))
import config_tool as c
import run_manifest as m


def reject(fn):
    try:
        fn()
    except (ValueError, TypeError):
        return
    raise AssertionError('Expected rejection')


def set_window(g, section, start, end):
    g[section]['start_date'] = repr(start)
    g[section]['end_date'] = repr(end)


def cmd(*args, expected=0, env=None):
    p = subprocess.run(list(map(str,args)), capture_output=True,text=True,env=env)
    assert p.returncode == expected, (args,p.returncode,p.stdout,p.stderr)
    return p.stdout


base = ROOT/'examples/case_config_ERA5_2domain.nml'
reuse = ROOT/'examples/case_config_ERA5_reuse_10days.nml'
g = c.parse_config(base); r = c.parse_config(reuse)
assert len(c.expected_times(g)) == 745
assert len(c.expected_times(r,'wrf')) == 241
assert c.derive_wrf_time(r)['run_days'] == '10'
assert c.derive_wrf_time(r)['end_day'] == '11, 11'
assert c.build_wps_share(r)['end_date'] == "'2025-02-01_00:00:00', '2025-02-01_00:00:00'"
for stage in ('geogrid','ungrib','mod_levs','metgrid'):
    assert c.stage_fingerprint(g,stage) == c.stage_fingerprint(r,stage),stage
assert c.stage_fingerprint(g,'real') != c.stage_fingerprint(r,'real')
r2=copy.deepcopy(g); set_window(r2,'wrf_time','2025-01-03_00:00:00','2025-01-11_00:00:00')
assert c.stage_fingerprint(r2,'real') != c.stage_fingerprint(g,'real')
assert c.stage_fingerprint(r2,'metgrid') == c.stage_fingerprint(g,'metgrid')
for start,end in [('2024-12-31_00:00:00','2025-01-11_00:00:00'),('2025-01-03_00:30:00','2025-01-11_00:00:00'),('2025-02-02_00:00:00','2025-02-03_00:00:00'),('2025-01-12_00:00:00','2025-01-11_00:00:00')]:
    bad=copy.deepcopy(g); set_window(bad,'wrf_time',start,end)
    reject(lambda:c.validate_time_windows(bad))
print('PASS: independent windows, inclusive counts, alignment, coverage, stage fingerprints')

with tempfile.TemporaryDirectory() as td:
    t=Path(td)
    # Native output contains only native groups, with the correct dates.
    c.write_wps_metgrid(r,t/'wps.nml','/mock/WPS','/mock/GEOG')
    txt=(t/'wps.nml').read_text(); assert '\n&time\n' not in txt
    assert '2025-02-01_00:00:00' in txt and '2025-01-11_00:00:00' not in txt
    with patch.object(c,'read_met_em_dimensions',return_value=(38,4)):
        c.write_wrf(r,t/'met.nc',t/'wrf.nml')
    txt=(t/'wrf.nml').read_text(); assert '\n&time\n' not in txt and '&time_control' in txt
    assert c.parse_config(t/'wrf.nml')['time_control']['end_day']=='11, 11'
    print('PASS: native WPS and WRF namelist generation')

    # Daily templates crossing both leap day and year boundary.
    f=copy.deepcopy(g); f['forcing']['forcing_dir']=repr(str(t/'{YYYY}'))
    for first,last,days in [('2024-02-28_00:00:00','2024-03-01_00:00:00',['2024-02-28','2024-02-29','2024-03-01']),('2025-12-31_00:00:00','2026-01-01_00:00:00',['2025-12-31','2026-01-01'])]:
        set_window(f,'wps_time',first,last);set_window(f,'wrf_time',first,last)
        for day in days:
            folder=t/day[:4];folder.mkdir(exist_ok=True)
            (folder/f'ERA5_pl_{day}.grib').write_text('mock')
        paths=c.forcing_files(f,'PL'); assert len(paths)==len(days),paths
        Path(paths[-1]).unlink();reject(lambda:c.forcing_files(f,'PL'));Path(paths[-1]).write_text('mock')
    f['forcing_pl']['file_pattern']="'ERA5_pl_{YYYY}-{MM}.grib'"
    for year,month in [('2025','12'),('2026','01')]: (t/year/f'ERA5_pl_{year}-{month}.grib').write_text('mock')
    assert len(c.forcing_files(f,'PL'))==2
    f['forcing_pl']['file_pattern']="'ERA5_pl_{YYYY}.grib'"
    for year in ['2025','2026']: (t/year/f'ERA5_pl_{year}.grib').write_text('mock')
    assert len(c.forcing_files(f,'PL'))==2
    f['forcing']['forcing_dir']=repr(str(t/'2025')); f['forcing_pl']['file_pattern']="'ERA5_pl_2025-12-??.grib'"
    (t/'2025/ERA5_pl_2025-12-31.grib.idx').write_text('ignore')
    assert len(c.forcing_files(f,'PL'))==1
    f['forcing_pl']['file_pattern']="'ERA5_pl_2025-12-31.grib'"
    assert len(c.forcing_files(f,'PL'))==1
    print('PASS: daily/monthly/yearly, leap day, cross-year, missing files, literal and glob selection')

    # Test real reuse shell validator with a small subset per domain;
    # old forcing paths are deliberately unavailable.
    wps=t/'wps'; wrf=t/'wrf'; wps.mkdir();wrf.mkdir();(wps/'status').mkdir()
    short=t/'reuse_short.nml'
    short.write_text(reuse.read_text().replace('2025-01-11_00:00:00','2025-01-01_02:00:00'))
    short_groups=c.parse_config(short)
    for d in (1,2):
        for ts in c.expected_times(short_groups,'wrf',d):
            (wps/f'met_em.d{d:02d}.{ts.strftime(c.TIME_FORMAT)}.nc').write_text('mock')
    env={**os.environ,'WORKFLOW_ROOT':str(ROOT),'CASE_CONFIG':str(short),'WPS_CASE':str(wps),'WRF_CASE':str(wrf),'WPS_DIR':str(t/'mock_wps'),'WPS_EXEC_DIR':str(t/'mock_wps')}
    fp=c.stage_fingerprint(g,'metgrid'); marker=wps/'status/metgrid.SUCCESS'; marker.write_text(f'fingerprint={fp}\nsoftware={t / "mock_wps"}\nstate=SUCCESS\n')
    (wps/'status/metgrid.config').write_text(c.stage_fingerprint_data(g,'metgrid'))
    script=f'source "{ROOT}/lib/common.sh"; preflight_reuse_dependencies; preflight_forcing_files'
    cmd('bash','-c',script,env=env)
    missing=next(wps.glob('met_em.d02.*')); missing.unlink()
    cmd('bash','-c',script,env=env,expected=1);missing.write_text('mock')
    print('PASS: validated WPS reuse, subset checks, missing met_em rejection, no GRIB access')

    # Per-launch provenance transitions, successful reuse, scheduler failure.
    manifest=wrf/'run_manifest.json'
    with patch.dict(os.environ,env):
        m.operate(manifest,'init',[str(reuse)])
        data=json.loads(manifest.read_text());assert data['stages']['metgrid']['state']=='REUSED'
        assert data['status']=='PLANNED'
        m.operate(manifest,'submitted',['real','123']);m.operate(manifest,'state',['real','RUNNING']);m.operate(manifest,'state',['real','SUCCESS']);m.operate(manifest,'submitted',['wrf','124']);m.operate(manifest,'state',['wrf','RUNNING']);m.operate(manifest,'state',['wrf','SUCCESS'])
        data=json.loads(manifest.read_text()); assert data['status']=='SUCCESS';assert data['stages']['wrf']['job_id']=='124'
        m.operate(manifest,'init',[str(reuse)]);m.operate(manifest,'state',['real','FAILED']);data=json.loads(manifest.read_text());assert data['status']=='FAILED';assert data['stages']['wrf']['state']=='BLOCKED'
    print('PASS: manifest initialization, reuse, job IDs, timing, success and failure')

for p in [ROOT/'case_config.nml',*sorted((ROOT/'cases').glob('*.nml')),*sorted((ROOT/'examples').glob('*.nml'))]:
    out=cmd(sys.executable,ROOT/'lib/config_tool.py','validate',p)
    assert 'CONFIGURATION VALID' in out,p
    print('PASS: bundled case',p.relative_to(ROOT))
