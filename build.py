"""Build one self-contained Windows x64 release from CPython 3.12 and installed API dependencies."""
import importlib.metadata as md
import os
import sys
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parent
SOURCES=['app.py','service.py','training.py','pairing.py','engine.py','fetch_data.py','execute_local.py','evaluation.py','build.py','requirements.txt',
         'README.md','Start-Scheduler.cmd','data','models','web','benchmarks','tests','docs']
PACKAGES=['fastapi','starlette','uvicorn','anyio','annotated-doc','typing-extensions','typing-inspection',
          'annotated-types','pydantic','pydantic-core','h11','click','colorama','idna']


def main():
    if os.name!='nt' or sys.version_info[:2]!=(3,12):
        raise ValueError('Use Windows x64 CPython 3.12 to build this distribution.')
    path=ROOT.parent/'GPU-Scheduler-Windows-x64.zip'
    base=Path(sys.base_prefix)
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for s in SOURCES:
            item=ROOT/s
            for p in ([item] if item.is_file() else item.rglob('*')):
                if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc':
                    z.write(p,'GPU-Scheduler/'+p.relative_to(ROOT).as_posix())
        for name in ('python.exe','python3.dll','python312.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt'):
            z.write(base/name,'GPU-Scheduler/runtime/'+name)
        for folder in ('DLLs','Lib'):
            for here,dirs,files in os.walk(base/folder):
                dirs[:]=[d for d in dirs if d not in {'site-packages','__pycache__','idlelib','test','tests','ensurepip','tkinter','turtledemo'}]
                for f in files:
                    p=Path(here)/f
                    if p.suffix not in ('.pyc','.pdb'):
                        z.write(p,'GPU-Scheduler/runtime/'+p.relative_to(base).as_posix())
        seen=set()
        for name in PACKAGES:
            dist=md.distribution(name)
            for rel in dist.files or []:
                if '..' in rel.parts or '__pycache__' in rel.parts or rel.suffix=='.pyc' or rel in seen:continue
                p=Path(dist.locate_file(rel))
                if p.is_file():
                    z.write(p,'GPU-Scheduler/runtime/Lib/site-packages/'+rel.as_posix())
                    seen.add(rel)
    with zipfile.ZipFile(path) as z:
        if z.testzip():raise ValueError('Invalid release archive')
    print(path,path.stat().st_size)
if __name__=='__main__':main()


