"""Slot-based planning of single-GPU profile work, plus event-based trace replay."""
import json
import math
import statistics as st
from functools import lru_cache
from pairing import retention
from training import DATA, MODELS, trace, keys, quantile

SLOT=900
POLICIES=('Joint placement','Earliest finish','First fit','Off-peak')
DEFAULT=dict(cap=1.1,water_cap=1.5,ramp=1.0,pue=1.35,wue=1.0,host=65,sharing=True)
WATTS={'k80':180,'p100':200,'v100':230}


@lru_cache
def public():
    return json.loads((DATA/'profiles.json').read_text(encoding='utf-8-sig'))


@lru_cache
def model(name):
    return json.loads((MODELS/(name+'.json')).read_text())


def plan(jobs,cfg,policy,local=None):
    devices=dict(WATTS)
    profiles=dict(public())
    if local:
        for device,entry in local.items():
            devices[device]=entry['watts']
            profiles[device]=entry['profiles']
    used={d:[False]*96 for d in devices}
    watts=[cfg['host']]*96
    decisions=[]
    pending=sorted(jobs,key=lambda j:(j['arrival'],-j['priority'],j['deadline'],j['id']))
    grid=model('grid')['forecast']
    lo=min(r['mw'] for r in grid)
    span=max(r['mw'] for r in grid)-lo or 1

    def options(bundle,now):
        for rank,(d,power) in enumerate(devices.items()):
            if any(j['device'] not in ('Any',d) for j in bundle):
                continue
            ps=profiles[d]
            if any(j['workload'] not in ps for j in bundle):
                continue
            first=ps[bundle[0]['workload']]
            rates=[first.get('conservative',first['solo'])]
            if len(bundle)==2:
                pair=first.get(bundle[1]['workload'])
                if not pair or min(pair)<=0:
                    continue
                second=ps[bundle[1]['workload']]
                a,b=(j['workload'] for j in bundle)
                risk=model('pair')
                solo=[first['solo'],second['solo']]
                lower=[retention(risk,d,a,b)-risk['offset'],retention(risk,d,b,a)-risk['offset']]
                if min(lower)<=0 or sum(pair[i]/solo[i] for i in range(2))<=1:
                    continue
                rates=[min(pair[i],lower[i]*solo[i]) for i in range(2)]
            lengths=[max(1,math.ceil(j['steps']/r/SLOT)) for j,r in zip(bundle,rates)]
            duration=max(lengths)
            last=min(96-duration,*[j['deadline']-n for j,n in zip(bundle,lengths)])
            for start in range(now,last+1):
                end=start+duration
                if any(used[d][start:end]):
                    continue
                peak=(max(watts[start:end])+power)/1000
                if peak*cfg['pue']>cfg['cap'] or peak*cfg['wue']>cfg['water_cap']:
                    continue
                prev=watts[start-1] if start else cfg['host']
                nxt=watts[end] if end<96 else cfg['host']
                ramp=max(abs(watts[start]+power-prev),abs(watts[end-1]+power-nxt))
                if ramp*cfg['pue']/1000>cfg['ramp']+1e-9:
                    continue
                pressure=sum((grid[t//4]['mw']-lo)/span for t in range(start,end))/duration
                delay=start-now
                if policy=='First fit':
                    score=(start,rank)
                elif policy=='Earliest finish':
                    score=(end,start)
                elif policy=='Off-peak':
                    score=(pressure+delay*.012,end)
                else:
                    score=((.4*peak*cfg['pue']/cfg['cap']+.35*pressure+
                           .25*duration*power/1000+.035*delay*max(j['priority'] for j in bundle))/len(bundle),end)
                yield score,start,end,d,lengths,rates

    for now in range(96):
        ready=[j for j in pending if j['arrival']<=now<j['deadline']]
        ready.sort(key=lambda j:(-(j['priority']+(now-j['arrival'])//8),j['deadline'],j['id']))
        for j in ready:
            if j not in pending:
                continue
            bundles=[[j]]
            if policy=='Joint placement' and cfg['sharing']:
                bundles += [[j,k] for k in ready if k!=j and k in pending]
            best=None
            for bundle in bundles:
                opt=min(options(bundle,now),default=None,key=lambda x:x[0])
                if opt and (best is None or opt[0]<best[0][0]):
                    best=opt,bundle
            if not best or best[0][1]!=now:
                continue
            (_,start,end,d,lengths,rates),bundle=best
            for t in range(start,end):
                watts[t]+=devices[d]
                used[d][t]=True
            for job,n,r in zip(bundle,lengths,rates):
                pending.remove(job)
                decisions.append(dict(**job,start=start,end=start+n,reserved_until=end,gpu=d,
                                      mode='Paired' if len(bundle)==2 else 'Exclusive',rate=round(r,4),
                                      status='Placed',reason=f'{r:.3g} steps/s on {d.upper()}; {n} reserved slots.'))
    decisions += [dict(**j,status='Unplaced',reason='No feasible committed start before deadline under the selected policy and limits.') for j in pending]
    kw=[round(w*cfg['pue']/1000,6) for w in watts]
    water=[round(w*cfg['wue']/1000,6) for w in watts]
    return dict(policy=policy,decisions=decisions,kw=kw,water=water,
                metrics=dict(placed=len(jobs)-len(pending),jobs=len(jobs),peak=max(kw),
                             energy=round(sum(kw)/4,3),water=round(sum(water)/4,3),
                             peak_water=max(water),busy=round(sum(sum(v) for v in used.values())/len(devices)/96*100,1)),
                provenance='Counterfactual plan; slot-average GPU board power and host overhead are scenario inputs.')


def replay(policy):
    from collections import deque
    from heapq import heappush, heappop
    m=model('trace')
    arrivals=deque(r for r in trace() if r['arrival']>=m['cutoff'])
    waiting=deque()
    releases=[]
    free=set(range(8))
    events=[]
    while arrivals or waiting or releases:
        times=([arrivals[0]['arrival']] if arrivals else [])+([releases[0][0]] if releases else [])
        now=min(times)
        while releases and releases[0][0]<=now:
            _,_,ids=heappop(releases)
            free.update(ids)
        while arrivals and arrivals[0]['arrival']<=now:
            waiting.append(arrivals.popleft())
        while waiting:
            r=waiting[0]
            median=next(m['groups'][k] for k in keys(r) if k in m['groups'])
            upper=median+m['calibration_s']
            if policy=='Conservative admission' and now+upper>r['arrival']+43200:
                events.append(dict(job=r['id'],status='Deferred'))
                waiting.popleft()
                continue
            if r['count']>len(free):
                break
            waiting.popleft()
            ids=sorted(free)[:r['count']]
            free.difference_update(ids)
            # The simulator uses observed durations only after this admission decision.
            finish=now+r['duration']
            heappush(releases,(finish,r['id'],ids))
            events.append(dict(job=r['id'],status='Completed',arrival=r['arrival'],start=now,end=finish,
                               gpu_count=r['count'],devices=ids,predicted_s=median,upper_s=upper,
                               actual_s=r['duration'],on_time=finish<=r['arrival']+43200))
    done=[r for r in events if r['status']=='Completed']
    return dict(policy=policy,rows=events,jobs=len(events),completed=len(done),
                on_time=sum(r['on_time'] for r in done),p95_wait_s=quantile([r['start']-r['arrival'] for r in done],.95) if done else None)
