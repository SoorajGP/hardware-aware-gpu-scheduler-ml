"""Typed local HTTP API for the desktop distribution."""
import argparse
import asyncio
import json
import threading
import webbrowser
from contextlib import asynccontextmanager
from typing import Annotated, Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, ConfigDict
from starlette.concurrency import run_in_threadpool
from app import ROOT, dispatch, init, connection, get
from engine import POLICIES, plan


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)


class Job(Strict):
    name: str=Field(min_length=1,max_length=64)
    workload: str
    device: str='Any'
    steps: int=Field(ge=1,le=100000000)
    arrival: int=Field(ge=0,le=95)
    deadline: int=Field(ge=1,le=96)
    priority: int=Field(ge=1,le=5)


class Settings(Strict):
    cap: float
    water_cap: float
    ramp: float
    pue: float
    wue: float
    host: float
    sharing: bool


class Import(Strict):
    runs: list[dict]=Field(min_length=1,max_length=5000)


class Removal(Strict):
    id: str


@asynccontextmanager
async def lifespan(app):
    init()
    yield


api=FastAPI(title='Hardware-aware GPU workload scheduling',version='1.0',lifespan=lifespan,
            docs_url=None,redoc_url=None)


@api.middleware('http')
async def local_only(request: Request,call_next):
    port=request.scope['server'][1]
    hosts={f'127.0.0.1:{port}',f'localhost:{port}'}
    if request.headers.get('host') not in hosts:
        return JSONResponse({'error':'Use the local loopback address.'},status_code=403)
    if request.method=='POST':
        if request.headers.get('origin') not in {None,*['http://'+h for h in hosts]} or request.headers.get('content-type','').split(';')[0]!='application/json':
            return JSONResponse({'error':'Local JSON requests only.'},status_code=403)
        try:
            length=int(request.headers.get('content-length','0'))
        except ValueError:
            length=0
        if not 1<=length<=2000000 or request.headers.get('transfer-encoding'):
            return JSONResponse({'error':'Invalid JSON upload size.'},status_code=413)
    response=await call_next(request)
    response.headers['Cache-Control']='no-store'
    response.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    response.headers['X-Content-Type-Options']='nosniff'
    return response


@api.exception_handler(ValueError)
@api.exception_handler(KeyError)
async def invalid(request,exc):
    return JSONResponse({'error':str(exc)},status_code=400)


@api.get('/health')
def health():
    return {'status':'ready','mode':'simulation'}


@api.get('/api/state')
def state():
    return dispatch('GET','/api/state',{})


@api.get('/api/jobs')
def list_jobs():
    with connection() as db:
        return get(db,'jobs')


@api.post('/api/jobs')
def add_job(job: Job):
    return dispatch('POST','/api/jobs',job.model_dump())


@api.post('/api/settings')
def settings(s: Settings):
    return dispatch('POST','/api/settings',s.model_dump())


@api.post('/api/remove')
def remove(r: Removal):
    return dispatch('POST','/api/remove',r.model_dump())


@api.post('/api/import')
def profiles(r: Import):
    return dispatch('POST','/api/import',r.model_dump())


@api.post('/api/experiments')
def experiment():
    return dispatch('POST','/api/experiments',{})


@api.get('/api/export')
def export():
    return JSONResponse(dispatch('GET','/api/export',{}),headers={'Content-Disposition':'attachment; filename=scheduler-experiment.json'})


@api.get('/api/schedules/plan')
def schedule(policy:str='Joint placement'):
    if policy not in POLICIES:
        raise ValueError('Unknown policy')
    with connection() as db:
        return plan(get(db,'jobs'),get(db,'settings'),policy,get(db,'local'))


@api.get('/',include_in_schema=False)
def index():
    return FileResponse(ROOT/'web'/'index.html')


@api.get('/app.js',include_in_schema=False)
def script():
    return FileResponse(ROOT/'web'/'app.js',media_type='application/javascript')


@api.get('/style.css',include_in_schema=False)
def stylesheet():
    return FileResponse(ROOT/'web'/'style.css',media_type='text/css')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--open',action='store_true')
    args=parser.parse_args()
    if args.open:
        threading.Timer(1.3,webbrowser.open,args=(f'http://127.0.0.1:{args.port}',)).start()
    uvicorn.run(api,host='127.0.0.1',port=args.port,proxy_headers=False)
