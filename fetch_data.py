"""Verify bundled sources or rebuild the source-specific extracts from GitHub."""
import argparse
import ast
import csv
import hashlib
import io
import json
import os
import tempfile
import urllib.request
from pathlib import Path
from training import DATA, MODELS


def transform(name,raw):
    if name=='demand.csv':
        src=csv.DictReader(io.StringIO(raw))
        out=io.StringIO()
        writer=csv.writer(out,lineterminator='\n')
        writer.writerow(['timestamp_ist','demand_mw'])
        for i,r in enumerate(src):
            if i>=2000: break
            writer.writerow([r['datetime'],r['Southern Region Hourly Demand']])
        return out.getvalue()
    if name=='profiles.json':
        src=json.loads(raw)
        profiles={}
        for gpu in ['k80','p100','v100']:
            profiles[gpu]={}
            for config,v in src[gpu].items():
                workload,n=ast.literal_eval(config)
                if n!=1 or v['null']<=0: continue
                dest={}
                for partner,rate in v.items():
                    if partner=='null': dest['solo']=rate
                    else:
                        other,count=ast.literal_eval(partner)
                        if count==1: dest[other]=rate
                profiles[gpu][workload]=dest
        return json.dumps(profiles,indent=1)
    return raw


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--source',default='all',choices=['all','pods.csv','nodes.csv','profiles.json','demand.csv'])
    p.add_argument('--dry-run',action='store_true')
    p.add_argument('--verify',action='store_true')
    p.add_argument('--output',type=Path,default=Path('refetched'))
    args=p.parse_args()
    sources=json.loads((DATA/'sources.json').read_text(encoding='utf-8-sig'))
    hashes=json.loads((MODELS/'checksums.json').read_text())
    for s in sources:
        name=s['file']
        if args.source not in ('all',name): continue
        url='https://api.github.com/repos/'+s['repo']+'/git/blobs/'+s['source_blob']
        print(name,url)
        if args.dry_run: continue
        if args.verify:
            actual=hashlib.sha256((DATA/name).read_bytes()).hexdigest()
            if actual!=hashes[name]: raise ValueError('Checksum mismatch: '+name)
            print('Verified',actual)
            continue
        import base64
        req=urllib.request.Request(url,headers={'User-Agent':'gpu-scheduler-research'})
        with urllib.request.urlopen(req,timeout=90) as resp:
            blob=base64.b64decode(json.load(resp)['content'])
        actual=hashlib.sha1(b'blob '+str(len(blob)).encode()+b'\x00'+blob).hexdigest()
        if actual!=s['source_blob']: raise ValueError('Upstream blob mismatch')
        value=transform(name,blob.decode('utf-8-sig'))
        args.output.mkdir(parents=True,exist_ok=True)
        dest=args.output/name
        with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=args.output,delete=False,newline='\n') as f:
            f.write(value.rstrip()+'\n')
        os.replace(f.name,dest)
        print(dest)
if __name__=='__main__':
    main()
