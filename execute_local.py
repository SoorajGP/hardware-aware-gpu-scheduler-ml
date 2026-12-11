"""Explicitly execute an imported, allowlisted local job from this workspace on its matching GPU."""
import argparse
import json
import subprocess
import sys
from app import connection,get,init
from engine import plan,POLICIES
from benchmarks.runner import SIZES
from training import ROOT


def command(job_id,device_id,model_name,stop_temp):
    with connection() as db:
        result=plan(get(db,'jobs'),get(db,'settings'),POLICIES[0],get(db,'local'))
    job=next((r for r in result['decisions'] if r['id']==job_id),None)
    if job is None or job['status']!='Placed' or job['workload'] not in SIZES:
        raise ValueError('Select a placed local benchmark job. See GET /api/jobs for job IDs.')
    if job['gpu']!='local/'+model_name+' '+device_id[-8:]:
        raise ValueError('The selected UUID must match the device used in the plan.')
    if job['steps']>1000000:
        raise ValueError('Local execution is limited to one million steps per run.')
    return [sys.executable,'-m','benchmarks.runner','run','--device',device_id,'--workload',job['workload'],
            '--steps',str(job['steps']),'--stop-temp',str(stop_temp)]


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('job_id')
    p.add_argument('--device',required=True)
    p.add_argument('--stop-temp',type=float,default=78)
    p.add_argument('--execute-now',action='store_true')
    a=p.parse_args()
    import pynvml as nv
    from benchmarks.runner import devices
    nv.nvmlInit()
    try:
        d=next((d for _,d in devices(nv) if d['uuid']==a.device),None)
    finally:
        nv.nvmlShutdown()
    if d is None:p.error('Device UUID unavailable')
    init()
    cmd=command(a.job_id,a.device,d['model'],a.stop_temp)
    if a.execute_now:
        subprocess.run(cmd,cwd=ROOT,check=True)
    else:
        print(json.dumps(cmd))
