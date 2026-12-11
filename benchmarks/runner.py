"""Opt-in, fixed-work CUDA collection. Install CUDA PyTorch and nvidia-ml-py first."""
import argparse
import json
import random
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

SIZES={'local/matmul-fp32-2048':2048,'local/matmul-fp16-4096':4096,'local/copy-fp32-4096':4096}
def utc():
    return datetime.now(timezone.utc).isoformat()


def devices(nv):
    result=[]
    for i in range(nv.nvmlDeviceGetCount()):
        h=nv.nvmlDeviceGetHandleByIndex(i)
        def string(v): return v.decode() if isinstance(v,bytes) else str(v)
        result.append((h,dict(uuid=string(nv.nvmlDeviceGetUUID(h)),model=string(nv.nvmlDeviceGetName(h)),
                              vram_bytes=nv.nvmlDeviceGetMemoryInfo(h).total,
                              driver=string(nv.nvmlSystemGetDriverVersion()))))
    return result


def sensor(nv,h):
    errors={}
    def query(name,fn,factor=1):
        try: return fn()*factor
        except nv.NVMLError as e:
            errors[name]=str(e)
            return None
    return dict(timestamp=utc(),elapsed=time.monotonic(),power_w=query('power',lambda:nv.nvmlDeviceGetPowerUsage(h),.001),
                temp_c=query('temperature',lambda:nv.nvmlDeviceGetTemperature(h,nv.NVML_TEMPERATURE_GPU)),
                used_bytes=query('memory',lambda:nv.nvmlDeviceGetMemoryInfo(h).used),
                gpu_pct=query('activity',lambda:nv.nvmlDeviceGetUtilizationRates(h).gpu),
                errors=errors)


def run_one(torch,nv,h,device,work,steps,session,args):
    first=sensor(nv,h)
    if first['temp_c'] is None or first['temp_c']>=args.stop_temp:
        raise RuntimeError('Temperature unavailable or above the selected stop threshold.')
    dtype=torch.float16 if 'fp16' in work else torch.float32
    n=SIZES[work]
    if 3*n*n*4>nv.nvmlDeviceGetMemoryInfo(h).free*.75:
        raise RuntimeError('Insufficient free GPU memory with headroom.')
    torch.manual_seed(41)
    a=torch.randn((n,n),device='cuda',dtype=dtype)
    b=torch.empty_like(a).normal_()
    c=torch.empty_like(a)
    def step():
        if 'copy' in work: c.copy_(a)
        else: torch.mm(a,b,out=c)
    for _ in range(5): step()
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()
    start=utc()
    samples=[sensor(nv,h)]
    begin=time.monotonic()
    for i in range(steps):
        step()
        if (i+1)%8==0:
            torch.cuda.synchronize()
            if time.monotonic()-samples[-1]['elapsed']>=.25:
                samples.append(sensor(nv,h))
                if samples[-1]['temp_c'] is None or samples[-1]['temp_c']>=args.stop_temp:
                    raise RuntimeError('Temperature guard stopped the run.')
            if time.monotonic()-begin>180:
                raise RuntimeError('Run exceeded 180 seconds.')
    torch.cuda.synchronize()
    runtime=time.monotonic()-begin
    samples.append(sensor(nv,h))
    energy=coverage=0
    for u,v in zip(samples,samples[1:]):
        dt=v['elapsed']-u['elapsed']
        if dt<=1 and u['power_w'] is not None and v['power_w'] is not None:
            coverage+=dt
            energy+=dt*(u['power_w']+v['power_w'])/2
    good=coverage>=runtime*.9 and runtime>=1
    return dict(schema=1,status='ok',device=device['model']+' '+device['uuid'][-8:],inventory=device,workload=work,
                steps=steps,runtime_s=runtime,peak_vram_bytes=torch.cuda.max_memory_allocated(),
                energy_j=energy if good else None,average_power_w=energy/coverage if good else None,
                telemetry=samples,coverage_s=coverage,session=session,started=start,ended=utc(),
                torch=str(torch.__version__),cuda=torch.version.cuda,ambient_c=args.ambient,mode=args.mode)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['discover','run','export'])
    p.add_argument('--device',help='Exact NVML UUID from discover')
    p.add_argument('--suite',choices=['smoke','standalone'],default='smoke')
    p.add_argument('--repetitions',type=int,choices=range(1,21),default=1)
    p.add_argument('--workload',choices=SIZES)
    p.add_argument('--steps',type=int)
    p.add_argument('--stop-temp',type=float,default=78)
    p.add_argument('--ambient',type=float)
    p.add_argument('--mode',default='unspecified')
    p.add_argument('--output',type=Path,default=Path('benchmark-export.json'))
    p.add_argument('--log',type=Path,default=Path('benchmark-runs.jsonl'))
    args=p.parse_args()
    if args.command=='export':
        out=[json.loads(l) for l in args.log.read_text().splitlines() if l.strip()]
        args.output.write_text(json.dumps(dict(runs=[r for r in out if r['status']=='ok']),indent=2))
        print(args.output)
        return
    import pynvml as nv
    nv.nvmlInit()
    try:
        found=devices(nv)
        if args.command=='discover':
            print(json.dumps([d for _,d in found],indent=2))
            return
        import os
        match=next(((h,d) for h,d in found if d['uuid']==args.device),None)
        if not match: p.error('Choose an exact UUID from discover.')
        if not 30<=args.stop_temp<=85: p.error('Select a stop temperature from 30 to 85 C.')
        h,d=match
        os.environ['CUDA_VISIBLE_DEVICES']=d['uuid']
        import torch
        if not torch.cuda.is_available(): p.error('CUDA-enabled PyTorch is required.')
        steps=args.steps if args.steps is not None else (128 if args.suite=='smoke' else 8192)
        if not 1<=steps<=1000000: p.error('steps must be in 1..1000000.')
        work=([args.workload] if args.workload else list(SIZES))*args.repetitions
        random.Random(41).shuffle(work)
        session=uuid.uuid4().hex
        with args.log.open('a',encoding='utf8') as f:
            for name in work:
                try:
                    record=run_one(torch,nv,h,d,name,steps,session,args)
                except (RuntimeError,nv.NVMLError) as exc:
                    f.write(json.dumps(dict(status='failed',session=session,workload=name,reason=str(exc)))+'\n')
                    raise
                f.write(json.dumps(record)+'\n')
                f.flush()
                print(name,round(record['runtime_s'],3),'s')
    finally:
        nv.nvmlShutdown()

if __name__=='__main__':
    main()
