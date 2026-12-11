"""Calibrate throughput-retention estimates on disjoint unordered configuration pairs."""
import hashlib
import json
import math
import statistics as st
from training import DATA, MODELS, quantile


def family(w):
    return w.split(' (batch size')[0]


def group_keys(d,a,b):
    return [d+'|'+family(a)+'|'+family(b),d+'|'+family(a),d,'*']


def retention(m,d,a,b):
    return next(m['groups'][k] for k in group_keys(d,a,b) if k in m['groups'])


def fit():
    profiles=json.loads((DATA/'profiles.json').read_text(encoding='utf-8-sig'))
    partitions=[[],[],[]]
    for d,p in profiles.items():
        for a,values in p.items():
            for b,rate in values.items():
                if b not in p or not isinstance(rate,list) or min(rate)<=0:
                    continue
                key='|'.join(sorted([a,b]))
                fold=int.from_bytes(hashlib.sha256(key.encode()).digest()[:4],'big')%100
                partitions[0 if fold<65 else 1 if fold<82 else 2].append((d,a,b,rate[0]/values['solo']))
    train,cal,test=partitions
    groups={}
    for d,a,b,v in train:
        for k in group_keys(d,a,b):
            groups.setdefault(k,[]).append(v)
    m=dict(name='Paired throughput retention',version='pair-1',groups={k:st.median(v) for k,v in groups.items() if len(v)>=3})
    residual=[retention(m,d,a,b)-v for d,a,b,v in cal]
    offset=max(0,quantile(residual,.9))
    m.update(train=len(train),calibration=len(cal),test=len(test),unit='fraction of solo throughput',
             mae=st.mean(abs(retention(m,d,a,b)-v) for d,a,b,v in test),
             baseline_mae=st.mean(abs(m['groups']['*']-v) for *_,v in test),
             coverage=st.mean(retention(m,d,a,b)-offset<=v for d,a,b,v in test),
             offset=offset,input_sha256=hashlib.sha256((DATA/'profiles.json').read_bytes()).hexdigest())
    (MODELS/'pair.json').write_text(json.dumps(m,indent=2))
    return m
if __name__=='__main__':
    m=fit()
    print({k:v for k,v in m.items() if k not in ('groups','input_sha256')})
