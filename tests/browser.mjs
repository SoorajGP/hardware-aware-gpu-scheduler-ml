// End-to-end test with a private browser profile and temporary application database.
import {spawn} from 'node:child_process';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import assert from 'node:assert/strict';
const temp=await mkdtemp(join(tmpdir(),'gpu-ui-'));
const port=Number(process.env.TEST_PORT||18876);
const debug=port+1;
const py=spawn(process.env.PYTHON||'python',['-c',
 "import sys,app,service,uvicorn;from pathlib import Path;app.DB=Path(sys.argv[1]);uvicorn.run(service.api,host='127.0.0.1',port=int(sys.argv[2]))",join(temp,'state.db'),String(port)],{windowsHide:true});
const chrome=spawn(process.env.CHROME||'C:/Program Files/Google/Chrome/Application/chrome.exe',
 ['--headless=new','--no-first-run','--disable-gpu','--disable-background-networking','--no-sandbox','--remote-debugging-port='+debug,'--user-data-dir='+join(temp,'chrome'),'about:blank'],{windowsHide:true});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(fn){for(let i=0;i<160;i++){try{let v=await fn();if(v)return v}catch{}await sleep(100)}throw Error('Browser check timed out: '+fn)}
let sock;
try{
 const tabs=await until(async()=>await(await fetch('http://127.0.0.1:'+debug+'/json/list')).json());
 sock=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl);
 await new Promise(r=>sock.addEventListener('open',r,{once:true}));
 let seq=0;const pending=new Map();
 sock.onmessage=e=>{let m=JSON.parse(e.data);if(m.id&&pending.has(m.id)){pending.get(m.id)(m);pending.delete(m.id)}};
 function cdp(method,params={}){return new Promise(r=>{let id=++seq;pending.set(id,r);sock.send(JSON.stringify({id,method,params}))})}
 async function js(expression){let m=await cdp('Runtime.evaluate',{expression,returnByValue:true});if(m.result.exceptionDetails)throw Error(m.result.exceptionDetails.text);return m.result.result.value}
 await cdp('Page.navigate',{url:'http://127.0.0.1:'+port});
 await until(()=>js("document.querySelector('h1')?.textContent==='Overview'"));
 for(let page of ['Jobs','Hardware','Forecasts','Schedule','Experiments','Data & Models','Settings','Jobs']){
  await js('location.hash='+JSON.stringify(page));
  await until(()=>js("document.querySelector('h1')?.textContent==="+JSON.stringify(page)));
 }
 await js("document.querySelector('[name=name]').value='Browser test';document.querySelector('#job').requestSubmit()");
 await until(()=>js("document.querySelector('tbody')?.innerText.includes('Browser test')"));
 await js("location.hash='Experiments'");
 await until(()=>js("!!document.querySelector('#run')"));
 await js("document.querySelector('#run').click()");
 await until(()=>js("document.querySelector('main').innerText.includes('Historical trace replay')"));
 const e=await(await fetch('http://127.0.0.1:'+port+'/api/export')).json();
 assert.equal(e.plans.length,4);assert.equal(e.jobs.length,7);
 console.log('PASS: eight pages, job submission, policy comparison and export');
}finally{sock?.close();chrome.kill();py.kill();await sleep(400);await rm(temp,{recursive:true,force:true,maxRetries:3}).catch(()=>{})}

