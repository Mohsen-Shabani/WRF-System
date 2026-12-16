# =============================================================================
# WRF-System Workflow
# Developed and maintained by Mohsen Shabani
# Contact: shabani.mohsen@outlook.com
# Designed for the CESGA FinisTerrae III (FT3) HPC system, Galicia, Spain.
#
# Copyright (c) 2026 Mohsen Shabani
# SPDX-License-Identifier: MIT
# =============================================================================

import os, subprocess, tempfile
from pathlib import Path
src=(Path(__file__).resolve().parents[1]/'run_case.sh').read_text()
fn=src[src.index('check_active_case_jobs() {'):src.index('\ncheck_active_case_jobs\n',src.index('check_active_case_jobs() {'))]
case='Galicia_WindTurbines_3domains'; ra='CTRL_4_7_1'; rb='CTRL_ENE_feedback'
def entry(run,stage,state='PENDING',comment='new',whichcase=case):
 c=(f'WRFCASE:{whichcase};WRFRUN:{run};WRFSTAGE:{stage}' if comment=='new' else
    f'WRFCASE:{whichcase}' if comment=='legacy' else '')
 name=f'{whichcase}_{stage}' if stage in ('geogrid','ungrib','metgrid') else f'{whichcase}_{run}_{stage}'
 return f'{name}|123|{state}|{c}'
cases=[
 ('no job',[],ra,False,True),
 ('same run pending REAL',[entry(ra,'real')],ra,False,False),
 ('same run running WRF',[entry(ra,'wrf','RUNNING')],ra,False,False),
 ('different run pending REAL',[entry(ra,'real')],rb,False,True),
 ('different run running WRF',[entry(ra,'wrf','RUNNING')],rb,False,True),
 ('different run active WPS',[entry(ra,'metgrid')],rb,False,False),
 ('different run pending GEOGRID',[entry(ra,'geogrid')],rb,False,False),
 ('new WPS while other REAL',[entry(ra,'real')],rb,True,False),
 ('new WPS while other WRF',[entry(ra,'wrf')],rb,True,False),
 ('new WPS without jobs',[],rb,True,True),
 ('legacy other run REAL',[entry(ra,'real',comment='legacy')],rb,False,True),
 ('legacy same run REAL',[entry(ra,'real',comment='legacy')],ra,False,False),
 ('no comment other run REAL',[entry(ra,'real',comment='none')],rb,False,True),
 ('no comment WPS pending',[entry(ra,'ungrib',comment='none')],rb,False,False),
 ('similar case name',[entry(ra,'real',whichcase=case+'_extra')],ra,False,True),
 ('new comment unknown stage',[entry(ra,'weird')],rb,False,False),
 ('legacy comment WPS when new WPS',[entry(ra,'metgrid',comment='legacy')],rb,True,False),
]
with tempfile.TemporaryDirectory() as td:
 b=Path(td)/'bin';b.mkdir()
 (b/'squeue').write_text('#!/bin/sh\ncat "$QUEUE_FILE"\n'); (b/'squeue').chmod(0o755)
 q=Path(td)/'queue.txt'
 env={**os.environ,'PATH':f'{b}:'+os.environ['PATH'],'QUEUE_FILE':str(q),'USER':'testuser'}
 for name,entries,run,wps,expected in cases:
  q.write_text('\n'.join(entries)+'\n' if entries else '')
  script=f'''#!/bin/bash
case_name={case!r}
run_name={run!r}
new_wps_writes={'true' if wps else 'false'}
{fn}
check_active_case_jobs
'''
  p=subprocess.run(['bash','-c',script],env=env,capture_output=True,text=True,timeout=5)
  actual=p.returncode==0
  if actual!=expected:
   print('FAIL',name,'status',p.returncode,'error',p.stderr); raise SystemExit(1)
  print('PASS',name)
 print('ALL',len(cases),'COLLISION POLICY TESTS PASS')
