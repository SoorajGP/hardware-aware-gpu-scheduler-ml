"""Sensitivity experiments on the same initial scenario jobs."""
from engine import plan, POLICIES


def sensitivity(jobs,cfg,local):
    scenarios=[
        ('Exclusive placement',jobs,dict(cfg,sharing=False)),
        ('Simultaneous arrivals',[dict(j,arrival=0) for j in jobs],cfg),
        ('Double work',[dict(j,steps=2*j['steps']) for j in jobs],cfg),
        ('Dry cooling',jobs,dict(cfg,wue=0)),
        ('Reduced power cap',jobs,dict(cfg,cap=max(cfg['host']*cfg['pue']/1000,cfg['cap']*.65))),
    ]
    return [dict(name=name,settings=c,jobs=js,metrics=plan(js,c,POLICIES[0],local)['metrics']) for name,js,c in scenarios]
