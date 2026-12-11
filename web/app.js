(function consoleApp(){
'use strict';
const pages=['Overview','Jobs','Hardware','Forecasts','Schedule','Experiments','Data & Models','Settings'];
const $=s=>document.querySelector(s);
const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(n,d=1)=>Number(n).toLocaleString('en-IN',{maximumFractionDigits:d});
const time=t=>`${String(Math.floor(t/4)).padStart(2,'0')}:${String(t%4*15).padStart(2,'0')}`;
let state,page;
async function api(path,data){
 const r=await fetch('/api/'+path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
 const o=await r.json();if(!r.ok)throw Error(o.error||o.detail?.[0]?.msg||'Request failed.');return o;
}
const panel=(title,body)=>`<section class="panel"><div class="panelhead"><h2>${title}</h2></div>${body}</section>`;
const table=(heads,rows)=>`<table><thead><tr>${heads.map(x=>`<th scope="col">${x}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(c=>`<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
const cards=items=>`<div class="cards">${items.map(([a,b,c])=>`<div class="card"><small>${a}</small><strong>${b}</strong><small>${c}</small></div>`).join('')}</div>`;
const link=(name,label)=>`<a class="button primary" href="#${encodeURIComponent(name)}">${label}</a>`;
const opts=a=>a.map(x=>`<option>${esc(x)}</option>`).join('');
const inp=(label,name,val,min,max,step='1')=>`<label>${label}<input name="${name}" type="number" value="${val}" min="${min}" max="${max}" step="${step}" required></label>`;
function chart(series,unit){
 const colors=['#00776b','#637496','#a56a31'];
 const max=Math.max(...series.flatMap(s=>s.data),.01)*1.08;
 const x=(i,n)=>58+720*i/(n-1),y=v=>165-146*v/max;
 const paths=series.map((s,k)=>`<polyline fill="none" stroke="${colors[k]}" stroke-width="2.8" points="${s.data.map((v,i)=>x(i,s.data.length)+','+y(v)).join(' ')}"/>`).join('');
 return `<svg class="chart" viewBox="0 0 800 195" role="img" aria-label="24-hour profile in ${unit}">${[0,.25,.5,.75,1].map(q=>`<line x1="58" y1="${y(q*max)}" x2="778" y2="${y(q*max)}" stroke="#dde5e3"/><text x="52" y="${y(q*max)+4}" text-anchor="end">${fmt(q*max,2)}</text>`).join('')}${paths}${['00:00','06:00','12:00','18:00','24:00'].map((v,i)=>`<text x="${58+180*i}" y="188" text-anchor="middle">${v}</text>`).join('')}</svg><div class="legend">${series.map((s,i)=>`<span><i class="dot" style="background:${colors[i]}"></i>${s.name} (${unit})</span>`).join('')}</div><details><summary>View profile values</summary>${table(['IST',...series.map(s=>s.name+' · '+unit)],series[0].data.map((v,i)=>[time(i*96/series[0].data.length),...series.map(s=>fmt(s.data[i],2))]))}</details>`;
}
function timeline(){
 let ds=state.plan.decisions.filter(j=>j.status==='Placed');
 return `<div class="time"><span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00 IST</span></div>`+devices().map(d=>`<div class="lane"><b>${esc(d.toUpperCase())}</b><div class="rail">${ds.filter(j=>j.gpu===d).map((j,i,a)=>`<span class="bar ${j.mode==='Paired'?'pair':''} ${i&&a[i-1].start===j.start?'second':''}" style="left:${j.start/96*100}%;width:${(j.end-j.start)/96*100}%" title="${esc(j.name)} · ${time(j.start)}–${time(j.end)}">${esc(j.name)}</span>`).join('')}</div></div>`).join('');
}
function devices(){return [...Object.keys(state.hardware),...Object.keys(state.local)]}
function ledger(remove=false){
 return table(['Job','Configuration','Arrival / deadline','Assignment','Status',...(remove?['Action']:[])],state.plan.decisions.map(j=>[esc(j.name)+'<br><small>'+esc(j.id)+'</small>',esc(j.workload),time(j.arrival)+' / '+time(j.deadline),j.gpu?esc(j.gpu.toUpperCase())+' · '+time(j.start)+'–'+time(j.end)+' · '+j.mode:'—',`<span class="tag ${j.gpu?'':'warn'}">${j.status}</span>`,...(remove?[`<button data-remove="${esc(j.id)}" aria-label="Remove ${esc(j.name)}">Remove</button>`]:[])]));
}
function view(){
 const p=state.plan,m=p.metrics,f=state.grid,t=state.trace,c=state.settings;
 switch(page){
 case 'Overview':return cards([['Jobs placed',m.placed+' / '+m.jobs,'24-hour scenario'],['Peak facility load',fmt(m.peak,3)+' kW','Estimated · including PUE'],['Facility energy',fmt(m.energy,2)+' kWh','Estimated over 24 hours'],['Cooling water',fmt(m.water,2)+' L','Estimated direct consumption']])+panel('Facility power',chart([{name:'Planned facility load',data:p.kw}],'kW'))+panel('Device schedule',timeline())+panel('Workload queue',ledger());
 case 'Jobs':return panel('Submit a batch job',`<form id="job" class="form"><label>Job name<input name="name" maxlength="64" required></label><label>Workload profile<select name="workload">${opts(state.workloads)}</select></label><label>Device<select name="device">${opts(['Any',...devices()])}</select></label>${inp('Training steps','steps',10000,1,1e8)}<label>Arrival (IST)<select name="arrival">${Array.from({length:96},(_,i)=>`<option value="${i}">${time(i)}</option>`).join('')}</select></label><label>Deadline (IST)<select name="deadline">${Array.from({length:96},(_,i)=>`<option value="${i+1}" ${i===95?'selected':''}>${time(i+1)}</option>`).join('')}</select></label>${inp('Priority (5 highest)','priority',2,1,5)}<button class="primary">Submit job</button></form>`)+panel('Workload queue',ledger(true));
 case 'Schedule':return panel('Device allocation',timeline())+panel('Placement decisions',table(['Job','Outcome','Basis'],p.decisions.map(j=>[esc(j.name),esc(j.status),esc(j.reason)])))+panel('Cooling water rate',chart([{name:'Estimated direct cooling water',data:p.water}],'L/h'));
 case 'Hardware':return panel('Reference devices',table(['Device','Standalone profiles','Active board power','Scheduling modes'],Object.entries(state.hardware).map(([d,n])=>[d.toUpperCase(),n,({k80:180,p100:200,v100:230})[d]+' W · assumed','Exclusive / published pair'])) )+panel('Local benchmark profiles',`<p>Import the JSON export from the benchmark runner. Importing a device replaces its previous profiles. Local placement uses the slowest observed rate for each configuration.</p><form id="import" class="form"><label>Benchmark JSON<input required type="file" accept=".json" name="file"></label><button>Import profiles</button></form>${Object.keys(state.local).length?table(['Device','Profiles','Power basis'],Object.entries(state.local).map(([d,v])=>[esc(d),Object.keys(v.profiles).length,esc(v.power_source)])):'<p>No local runs imported.</p>'}`);
 case 'Forecasts':return cards([['Held-out MAE',fmt(f.mae,0)+' MW',f.test+' hourly observations'],['Interval coverage',fmt(f.coverage*100)+'%','Nominal 90% absolute-error band'],['Forecast date',f.date,'Historical replay · IST']])+panel('Southern Region electricity demand',chart([{name:'Day-ahead prediction',data:f.forecast.map(r=>r.mw)},{name:'Observed demand',data:f.forecast.map(r=>r.observed)}],'MW'))+panel('Forecast uncertainty',table(['Hour (IST)','Prediction','Lower / upper (MW)'],f.forecast.map(r=>[time(r.hour*4),fmt(r.mw,0)+' MW',fmt(r.mw-r.band,0)+' / '+fmt(r.mw+r.band,0)])));
 case 'Experiments':{let e=state.experiment;return panel('Policy comparison',`<p>Compare four placement policies on the current queue and two admission policies on the held-out Alibaba trace. Results below reflect the last saved run.</p><button class="primary" id="run">Run comparison</button> ${e?'<a class="button" href="/api/export">Export results</a>':''}`)+(e?panel('Facility scenario',table(['Policy','Placed','Peak kW','Energy kWh','Water L'],e.plans.map(v=>[v.policy,v.metrics.placed+' / '+v.metrics.jobs,fmt(v.metrics.peak,3),fmt(v.metrics.energy,3),fmt(v.metrics.water,3)])))+panel('Scenario sensitivity',table(['Scenario','Placed','Peak kW','Water L'],(e.sensitivity||[]).map(v=>[v.name,v.metrics.placed+' / '+v.metrics.jobs,fmt(v.metrics.peak,3),fmt(v.metrics.water,3)])))+panel('Historical trace replay',table(['Policy','Completed','Within 12 h','P95 wait'],e.replays.map(v=>[v.policy,v.completed+' / '+v.jobs,v.on_time,fmt(v.p95_wait_s/60)+' min']))):'');}
 case 'Data & Models':return cards(Object.entries(state.counts).map(([k,v])=>[k,fmt(v,0),'Included records']))+panel('Trained models',table(['Target','Estimator','Train / calibrate / test','Held-out MAE','Baseline MAE'],[[t.name,'Grouped median',t.train+' / '+t.calibration+' / '+t.test,fmt(t.mae,0)+' s',fmt(t.baseline_mae,0)+' s'],[f.name,esc(f.method),f.train+' / '+f.calibration+' / '+f.test,fmt(f.mae,0)+' MW',fmt(f.baseline_mae,0)+' MW'],[state.pair.name,'Grouped retention',state.pair.train+' / '+state.pair.calibration+' / '+state.pair.test,fmt(state.pair.mae,3)+' ratio',fmt(state.pair.baseline_mae,3)+' ratio']]))+panel('Source manifest',table(['Dataset','Source revision','Terms'],state.sources.map(s=>[esc(s.name),`<a href="https://github.com/${esc(s.repo)}/blob/HEAD/${esc(s.path)}">${esc(s.source_blob.slice(0,9))}</a>`,esc(s.terms)])));
 case 'Settings':return panel('Facility scenario',`<p>Chennai · historical Southern Region demand · 15-minute slots. Cooling responds instantaneously. Active GPU watts and host overhead are scenario assumptions.</p><form id="settings" class="form">${[['Facility cap (kW)','cap',.05,30],['Water limit (L/h)','water_cap',0,50],['Maximum ramp (kW/slot)','ramp',.01,30],['Power usage effectiveness','pue',1,3],['Water intensity (L/kWh IT)','wue',0,5],['Host overhead (W)','host',0,1000]].map(([n,k,l,h])=>inp(n,k,c[k],l,h,'any')).join('')}<label class="check"><input name="sharing" type="checkbox" ${c.sharing?'checked':''}>Enable profiled pairs</label><button class="primary">Save settings</button></form>`);
 }}
const subtitles=['Facility plan for a 24-hour operating window.','Manage the workloads available for placement.','Published accelerator profiles and imported device measurements.','Historical day-ahead load forecast and observed regional demand.','Nonpreemptive placements on the simulated reference fleet.','Replay identical workloads under alternative policies.','Training evidence, held-out evaluations and dataset provenance.','Power, cooling and scheduling constraints.'];
function render(){
 let hash=decodeURIComponent(location.hash.slice(1));page=pages.includes(hash)?hash:pages[0];
 $('nav').innerHTML=pages.map(n=>`<a href="#${encodeURIComponent(n)}" ${n===page?'aria-current="page"':''}>${esc(n)}</a>`).join('');
 $('main').innerHTML=`<div class="title"><div><h1>${esc(page)}</h1><p>${subtitles[pages.indexOf(page)]}</p></div>${page==='Overview'?link('Jobs','Submit a job'):''}</div>`+view();
}
async function reload(){state=await api('state');render()}
function notify(s){$('#message').textContent=s}
document.addEventListener('submit',async e=>{
 e.preventDefault();const f=e.target,b=f.querySelector('button');b.disabled=true;
 try{const o=Object.fromEntries(new FormData(f));
 if(f.id==='import'){await api('import',JSON.parse(await o.file.text()))}
 else if(f.id==='settings'){Object.keys(o).filter(k=>k!=='sharing').forEach(k=>o[k]=Number(o[k]));o.sharing=f.sharing.checked;await api('settings',o)}
 else{['steps','arrival','deadline','priority'].forEach(k=>o[k]=Number(o[k]));await api('jobs',o)}
 await reload();notify('Changes saved.')}
 catch(err){notify(err.message);b.disabled=false}
});
document.addEventListener('click',async e=>{
 let b=e.target.closest('button');if(!b||(!b.dataset.remove&&b.id!=='run'))return;
 b.disabled=true;try{if(b.id==='run'){notify('Running policy comparisons…');await api('experiments',{})}else await api('remove',{id:b.dataset.remove});await reload();notify(b.id==='run'?'Comparison saved.':'Job removed.')}catch(err){notify(err.message);b.disabled=false}
});
window.addEventListener('hashchange',()=>{if(state){notify('');render()}});
reload().catch(e=>notify(e.message));
})();



