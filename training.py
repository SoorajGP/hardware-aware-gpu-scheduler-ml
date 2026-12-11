"""Deterministic public-data training and evaluation. Python standard library only."""
import csv
import hashlib
import json
import math
import statistics as st
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
MODELS = ROOT / 'models'


def rows(name):
    with (DATA / name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def quantile(values, p):
    return sorted(values)[max(0, math.ceil(p * len(values)) - 1)]


def trace():
    return sorted([dict(id=r['name'], arrival=int(r['creation_time']), end=int(r['deletion_time']),
                        duration=int(r['deletion_time']) - int(r['scheduled_time']), qos=r['qos'],
                        count=int(r['num_gpu']), milli=int(r['gpu_milli']), cpu=int(r['cpu_milli']),
                        ram=int(r['memory_mib'])) for r in rows('pods.csv')
                   if r['pod_phase']=='Succeeded' and int(r['num_gpu'])>0
                   and int(r['deletion_time'])>int(r['scheduled_time'])>=int(r['creation_time'])],
                  key=lambda j:(j['arrival'],j['id']))


def keys(r):
    return [f"{r['qos']}:{r['count']}:{r['milli']}:{r['cpu']}", f"{r['qos']}:{r['count']}", '*']


def fit_trace():
    data = trace()
    a,b = (data[int(len(data)*q)]['arrival'] for q in (.65,.82))
    train = [r for r in data if r['end'] < a]
    cal = [r for r in data if a<=r['arrival'] and r['end']<b]
    test = [r for r in data if r['arrival']>=b]
    groups = {}
    for r in train:
        for k in keys(r):
            groups.setdefault(k,[]).append(r['duration'])
    model = {k:st.median(v) for k,v in groups.items() if len(v)>=4 or k=='*'}
    def predict(r):
        return next(model[k] for k in keys(r) if k in model)
    offset=max(0,quantile([r['duration']-predict(r) for r in cal],.9))
    return dict(name='Trace residence time',version='trace-1',unit='seconds',groups=model,
                calibration_s=offset,train=len(train),calibration=len(cal),test=len(test),cutoff=b,
                mae=st.mean(abs(r['duration']-predict(r)) for r in test),
                baseline_mae=st.mean(abs(r['duration']-model['*']) for r in test),
                coverage=st.mean(r['duration']<=predict(r)+offset for r in test))


def demand():
    return {datetime.fromisoformat(r['timestamp_ist']):float(r['demand_mw'])
            for r in rows('demand.csv') if r['demand_mw'] and float(r['demand_mw'])>0}


def features(series,t):
    return [1,series[t-timedelta(days=1)]/10000,series[t-timedelta(days=7)]/10000,
            math.sin(math.tau*t.hour/24),math.cos(math.tau*t.hour/24),int(t.weekday()>=5)]


def ridge(x,y):
    n=len(x[0])
    matrix=[[sum(a[i]*a[j] for a in x)+(.1 if i==j and i else 0) for j in range(n)]
            +[sum(a[i]*b for a,b in zip(x,y))] for i in range(n)]
    for i in range(n):
        scale=matrix[i][i]
        matrix[i]=[v/scale for v in matrix[i]]
        for j in range(n):
            if i!=j:
                scale=matrix[j][i]
                matrix[j]=[v-scale*w for v,w in zip(matrix[j],matrix[i])]
    return [r[-1] for r in matrix]


def fit_grid():
    s=demand()
    t=sorted(k for k in s if k-timedelta(days=1) in s and k-timedelta(days=7) in s)
    days=sorted(set(k.date() for k in t))
    a,b=[days[int(q*len(days))] for q in (.65,.82)]
    train=[k for k in t if k.date()<a]
    cal=[k for k in t if a<=k.date()<b]
    test=[k for k in t if k.date()>=b]
    weights=ridge([features(s,k) for k in train],[s[k]/10000 for k in train])
    def pred(k):
        return sum(x*y for x,y in zip(features(s,k),weights))*10000
    errors=[abs(pred(k)-s[k]) for k in cal]
    naive=[abs(s[k-timedelta(days=1)]-s[k]) for k in cal]
    method='ridge' if st.mean(errors)<=st.mean(naive) else 'previous day'
    def point(k):
        return pred(k) if method=='ridge' else s[k-timedelta(days=1)]
    band=quantile(errors if method=='ridge' else naive,.9)
    last=next(d for d in reversed(days) if all(datetime.combine(d,datetime.min.time())+timedelta(hours=h) in test for h in range(24)))
    forecast=[]
    for h in range(24):
        k=datetime.combine(last,datetime.min.time())+timedelta(hours=h)
        forecast.append(dict(hour=h,mw=round(point(k)),observed=round(s[k]),band=round(band)))
    return dict(name='Southern Region demand',version='grid-1',unit='MW',weights=weights,method=method,
                train=len(train),calibration=len(cal),test=len(test),band=band,date=str(last),forecast=forecast,
                mae=st.mean(abs(point(k)-s[k]) for k in test),
                baseline_mae=st.mean(abs(s[k]-s[k-timedelta(days=1)]) for k in test),
                coverage=st.mean(abs(point(k)-s[k])<=band for k in test))


def train():
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in DATA.iterdir() if p.is_file()}
    for name,result in [('trace',fit_trace()),('grid',fit_grid())]:
        result['input_sha256']=hashes['pods.csv' if name=='trace' else 'demand.csv']
        (MODELS/(name+'.json')).write_text(json.dumps(result,indent=2),encoding='utf8')
        print(name,{k:result[k] for k in ('train','calibration','test','mae','coverage')})
    (MODELS/'checksums.json').write_text(json.dumps(hashes,indent=2))
if __name__=='__main__':
    train()
