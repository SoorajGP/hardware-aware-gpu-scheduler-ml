import json
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer

import app
from engine import plan, DEFAULT, POLICIES, replay, model
from training import trace, fit_trace, fit_grid
from pairing import fit as fit_pair


class ProductTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.original=app.DB
        app.DB=Path(self.tmp.name)/'state.db'
        self.addCleanup(setattr,app,'DB',self.original)
        app.init()
        with app.connection() as db:
            self.jobs=app.get(db,'jobs')

    def assert_valid(self,p,cfg):
        self.assertEqual(len({j['id'] for j in p['decisions']}),len(p['decisions']))
        self.assertLessEqual(max(p['kw']),cfg['cap']+1e-6)
        self.assertLessEqual(max(p['water']),cfg['water_cap']+1e-6)
        self.assertAlmostEqual(sum(p['kw'])/4,p['metrics']['energy'],delta=.00051)
        self.assertAlmostEqual(sum(p['water'])/4,p['metrics']['water'],delta=.00051)
        last=cfg['host']*cfg['pue']/1000
        for x in p['kw']+[last]:
            self.assertLessEqual(abs(x-last),cfg['ramp']+1e-6)
            last=x
        uses={}
        for j in p['decisions']:
            if j['status']!='Placed': continue
            self.assertGreaterEqual(j['start'],j['arrival'])
            self.assertLessEqual(j['end'],j['deadline'])
            for t in range(j['start'],j['reserved_until']):
                uses.setdefault((j['gpu'],t),[]).append(j)
        for group in uses.values():
            self.assertLessEqual(len(group),2)
            if len(group)==2:
                self.assertTrue(all(j['mode']=='Paired' for j in group))
                self.assertEqual(group[0]['start'],group[1]['start'])

    def test_policies_and_constraints(self):
        for cfg in [DEFAULT,dict(DEFAULT,ramp=.1),dict(DEFAULT,cap=.38,water_cap=.26),dict(DEFAULT,wue=0,water_cap=0)]:
            for policy in POLICIES:
                p=plan(self.jobs,cfg,policy)
                self.assert_valid(p,cfg)
                self.assertEqual(len(self.jobs),len(p['decisions']))

    def test_atomic_pair_on_fixed_device(self):
        work='ResNet-18 (batch size 64)'
        jobs=[dict(self.jobs[0],id=str(i),workload=work,steps=5000,arrival=0,deadline=12,device='v100') for i in range(2)]
        p=plan(jobs,DEFAULT,'Joint placement')
        self.assert_valid(p,DEFAULT)
        self.assertEqual([j['mode'] for j in p['decisions']],['Paired','Paired'])
        self.assertEqual(p['decisions'][0]['start'],p['decisions'][1]['start'])
        self.assertLessEqual(max(p['kw']),(DEFAULT['host']+230)*DEFAULT['pue']/1000+1e-6)

    def test_no_future_arrival_effect(self):
        base=plan(self.jobs[:1],DEFAULT,POLICIES[0])
        new=plan(self.jobs[:1]+[dict(self.jobs[1],arrival=93,deadline=96)],DEFAULT,POLICIES[0])
        self.assertEqual(base['decisions'][0],new['decisions'][0])

    def test_train_reproducible(self):
        self.assertEqual(fit_trace()['mae'],model('trace')['mae'])
        self.assertEqual(fit_grid()['forecast'],model('grid')['forecast'])
        self.assertEqual(fit_pair()['mae'],model('pair')['mae'])
        held=[r for r in trace() if r['arrival']>=model('trace')['cutoff']]
        self.assertEqual(len(held),model('trace')['test'])

    def test_replay(self):
        r=replay('FIFO')
        self.assertEqual(r,replay('FIFO'))
        by={}
        for j in r['rows']:
            self.assertGreaterEqual(j['start'],j['arrival'])
            for d in j['devices']:
                self.assertGreaterEqual(j['start'],by.get(d,0))
                by[d]=j['end']

    def test_job_and_import(self):
        call=app.dispatch
        with self.assertRaises(ValueError):
            call('POST','/api/jobs',dict(self.jobs[0],steps=-1))
        with self.assertRaises(ValueError):
            call('POST','/api/settings',dict(DEFAULT,cap=.05))
        with self.assertRaises(ValueError):
            call('POST','/api/import',dict(runs=[]))
        call('POST','/api/import',dict(runs=[dict(schema=1,status='ok',device='test-fixture',workload='local/test',steps=20,runtime_s=2)]))
        j=call('POST','/api/jobs',dict(self.jobs[0],name='Fixture',workload='local/test',steps=20,device='local/test-fixture'))
        s=call('GET','/api/state',{})
        self.assertEqual(next(r for r in s['plan']['decisions'] if r['id']==j['id'])['gpu'],'local/test-fixture')
        call('POST','/api/remove',j)
        r=call('POST','/api/experiments',{})
        self.assertEqual(call('GET','/api/export',{}),r)

    def test_http(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url='http://127.0.0.1:'+str(server.server_port)
        with urllib.request.urlopen(url+'/api/state') as r:
            self.assertEqual(json.load(r)['counts']['Pods'],8152)
        req=urllib.request.Request(url+'/api/settings',data=b'{}',headers={'Content-Type':'application/json','Origin':'https://example.com'})
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(req)
        self.assertEqual(error.exception.code,400)

