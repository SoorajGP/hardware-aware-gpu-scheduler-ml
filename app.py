"""Offline, loopback-only operations console."""
import argparse
import json
import math
import mimetypes
import sqlite3
import statistics
import threading
import uuid
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from engine import DEFAULT, POLICIES, public, model, plan, replay
from evaluation import sensitivity
from training import DATA, ROOT, rows, quantile

DB=ROOT/'state.sqlite'
LOCK=threading.RLock()


@contextmanager
def connection():
    with LOCK:
        db=sqlite3.connect(DB)
        try:
            with db:
                yield db
        finally:
            db.close()


def init():
    with connection() as db:
        db.execute('CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        for key,v in dict(jobs=[],settings=DEFAULT,local={},experiment=None).items():
            db.execute('INSERT OR IGNORE INTO state VALUES (?,?)',(key,json.dumps(v)))
        if not db.execute("SELECT 1 FROM state WHERE key='initialized'").fetchone():
            work=['ResNet-18 (batch size 32)','Transformer (batch size 64)','LM (batch size 20)','ResNet-50 (batch size 32)','ResNet-18 (batch size 64)','Recommendation (batch size 512)']
            jobs=[dict(id=f'J-{i+1:03}',name=n.split(' (')[0]+' batch',workload=n,steps=s,arrival=a,deadline=b,priority=p,device='Any') for i,(n,s,a,b,p) in enumerate(zip(work,[18000,5400,8000,12000,30000,24000],[0,0,8,13,26,48],[22,38,40,58,82,96],[2,1,2,3,2,1]))]
            put(db,'jobs',jobs)
            put(db,'initialized',True)


def get(db,key):
    return json.loads(db.execute('SELECT value FROM state WHERE key=?',(key,)).fetchone()[0])


def put(db,key,v):
    db.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,json.dumps(v,allow_nan=False)))


def number(value,low,high,integer=False):
    if type(value) not in (int,float) or not math.isfinite(value) or not low<=value<=high or (integer and int(value)!=value):
        raise ValueError(f'Expected a number between {low} and {high}.')
    return int(value) if integer else value


def import_runs(payload):
    records=payload.get('runs')
    if not isinstance(records,list) or not 1<=len(records)<=5000:
        raise ValueError('Expected 1 to 5000 benchmark runs.')
    by={}
    for r in records:
        if not isinstance(r,dict) or r.get('schema')!=1 or r.get('status')!='ok':
            raise ValueError('Expected successful version 1 benchmark records.')
        dev=r['device']
        work=r['workload']
        if not isinstance(dev,str) or not 1<=len(dev)<=100 or not isinstance(work,str) or not work.startswith('local/') or len(work)>120:
            raise ValueError('Invalid device or workload.')
        steps=number(r['steps'],1,1e9,True)
        runtime=number(r['runtime_s'],.000001,86400)
        power=r.get('average_power_w')
        if power is not None:
            number(power,.001,1500)
        group=by.setdefault('local/'+dev,{}).setdefault(work,[])
        group.append((steps/runtime,power))
    result={}
    for d,workloads in by.items():
        powers=[p for group in workloads.values() for _,p in group if p is not None]
        profiles={}
        for name,group in workloads.items():
            rates=[v for v,_ in group]
            profiles[name]=dict(solo=statistics.median(rates),conservative=min(rates),runs=len(rates))
        result[d]=dict(watts=max(powers) if powers else 120,power_source='maximum observed run mean' if powers else 'assumed 120 W',profiles=profiles)
    return result


def dispatch(method,path,body):
    with connection() as db:
        jobs,cfg,local=[get(db,k) for k in ('jobs','settings','local')]
        if method=='GET' and path=='/api/state':
            catalog=sorted(set().union(*(p.keys() for p in public().values()),*(v['profiles'].keys() for v in local.values())))
            return dict(jobs=jobs,settings=cfg,local=local,workloads=catalog,policies=POLICIES,
                        plan=plan(jobs,cfg,POLICIES[0],local),grid=model('grid'),trace=model('trace'),pair=model('pair'),
                        sources=json.loads((DATA/'sources.json').read_text(encoding='utf-8-sig')),
                        counts={'Pods':len(rows('pods.csv')),'GPU nodes':len(rows('nodes.csv')),'Demand hours':len(rows('demand.csv'))},
                        hardware={d:len(p) for d,p in public().items()},experiment=get(db,'experiment'))
        if method=='POST' and path=='/api/jobs':
            if len(jobs)>=30:
                raise ValueError('This local workspace supports 30 queued jobs.')
            j={k:body[k] for k in ('name','workload','steps','arrival','deadline','priority','device')}
            if not isinstance(j['name'],str) or not 1<=len(j['name'].strip())<=64:
                raise ValueError('Enter a job name of 1 to 64 characters.')
            if j['device'] not in ['Any',*public(),*local]:
                raise ValueError('Unknown device.')
            catalogs={**public(),**{d:v['profiles'] for d,v in local.items()}}
            if not any(j['workload'] in p for d,p in catalogs.items() if j['device'] in ('Any',d)):
                raise ValueError('No profile for this device and workload.')
            for k,lo,hi in [('steps',1,100000000),('arrival',0,95),('deadline',1,96),('priority',1,5)]:
                j[k]=number(j[k],lo,hi,True)
            if j['deadline']<=j['arrival']:
                raise ValueError('Deadline must follow arrival.')
            j['id']='J-'+uuid.uuid4().hex[:8]
            put(db,'jobs',jobs+[j])
            return j
        if method=='POST' and path=='/api/remove':
            if body['id'] not in [j['id'] for j in jobs]:
                raise ValueError('Unknown job.')
            put(db,'jobs',[j for j in jobs if j['id']!=body['id']])
            return dict(ok=True)
        if method=='POST' and path=='/api/settings':
            limits=dict(cap=(.05,30),water_cap=(0,50),ramp=(.01,30),pue=(1,3),wue=(0,5),host=(0,1000))
            new={k:number(body[k],*v) for k,v in limits.items()}
            if type(body['sharing'])!=bool:
                raise ValueError('Invalid sharing option.')
            if new['host']*new['pue']/1000>new['cap'] or new['host']*new['wue']/1000>new['water_cap']:
                raise ValueError('Facility limits must accommodate idle host overhead.')
            put(db,'settings',dict(**new,sharing=body['sharing']))
            return dict(ok=True)
        if method=='POST' and path=='/api/import':
            added=import_runs(body)
            local.update(added)
            put(db,'local',local)
            return dict(imported=list(added))
        if method=='POST' and path=='/api/experiments':
            result=dict(settings=cfg,jobs=jobs,local=local,model_versions=['grid-1','trace-1','pair-1'],
                        plans=[plan(jobs,cfg,p,local) for p in POLICIES],
                        sensitivity=sensitivity(jobs,cfg,local),input_hashes=json.loads((ROOT/'models/checksums.json').read_text()),replays=[replay(p) for p in ('FIFO','Conservative admission')])
            put(db,'experiment',result)
            return result
        if method=='GET' and path=='/api/export':
            return get(db,'experiment') or {}
        raise LookupError('Unknown route.')


class Handler(BaseHTTPRequestHandler):
    def send(self,status,data,kind):
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
        if self.path=='/api/export':
            self.send_header('Content-Disposition','attachment; filename=scheduler-experiment.json')
        self.end_headers()
        self.wfile.write(data)

    def handle_request(self):
        try:
            port=self.server.server_address[1]
            hosts={f'127.0.0.1:{port}',f'localhost:{port}'}
            if self.headers.get('Host') not in hosts:
                raise ValueError('Local host required.')
            body={}
            if self.command=='POST':
                if self.headers.get('Origin') not in {None,*['http://'+h for h in hosts]} or self.headers.get_content_type()!='application/json':
                    raise ValueError('Local JSON requests only.')
                size=int(self.headers.get('Content-Length',0))
                if not 1<=size<=2000000:
                    raise ValueError('Invalid request size.')
                body=json.loads(self.rfile.read(size))
                if not isinstance(body,dict):
                    raise ValueError('Expected JSON object.')
            if self.path.startswith('/api/'):
                obj=dispatch(self.command,self.path,body)
                self.send(200,json.dumps(obj,allow_nan=False).encode(),'application/json')
            elif self.command=='GET' and self.path in ('/','/app.js','/style.css'):
                p=ROOT/'web'/('index.html' if self.path=='/' else self.path[1:])
                self.send(200,p.read_bytes(),mimetypes.guess_type(p)[0]+'; charset=utf-8')
            else:
                raise LookupError('Page missing.')
        except (KeyError,ValueError,TypeError,LookupError) as exc:
            self.send(404 if type(exc)==LookupError else 400,json.dumps(dict(error=str(exc))).encode(),'application/json')
    do_GET=handle_request
    do_POST=handle_request


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--open',action='store_true')
    args=parser.parse_args()
    init()
    httpd=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    url=f'http://127.0.0.1:{httpd.server_port}'
    print(url,flush=True)
    if args.open:
        webbrowser.open(url)
    httpd.serve_forever()


