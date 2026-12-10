import test from 'node:test';import assert from 'node:assert/strict';import {spawnSync,spawn} from 'node:child_process';import {mkdtempSync,rmSync,cpSync,readFileSync,writeFileSync} from 'node:fs';import os from 'node:os';import path from 'node:path';
const home=mkdtempSync(path.join(os.tmpdir(),'simmer-test-'));const root=process.cwd();
spawnSync('python3',['pack-1-agent-orchestration/schema/seed_recipes.py'],{env:{...process.env,HOME:home,KITCHEN_AGENT_HOME:path.join(home,'.kitchen-agent')}});
const p=spawn(process.execPath,['pack-2-liveware-dashboard/server/liveware-server.mjs'],{env:{...process.env,HOME:home,KITCHEN_AGENT_HOME:path.join(home,'.kitchen-agent'),PORT:'18379'},stdio:['ignore','pipe','pipe']});let errors='';p.stderr.on('data',b=>errors+=b);
async function req(url,method='GET',body,auth=true){return fetch('http://127.0.0.1:18379'+url,{method,headers:{...(auth?{'x-clawchat-user-id':'stage-test'}:{}),...(body?{'content-type':'application/json'}:{})},body:body?JSON.stringify(body):undefined});}
test('cold boot, auth, shared writes, atomic cook, validation',async()=>{try{
 for(let i=0;i<40;i++){try{await req('/api/health');break;}catch{await new Promise(r=>setTimeout(r,50));}}
 assert.equal((await req('/api/health','GET',null,false)).status,200,errors);assert.equal((await req('/','GET',null,false)).status,401);
 let r=await req('/api/bootstrap');let b=await r.json();assert.equal(b.recipes.length,12);assert.equal(b.fridge.length,0);
 const version=(await (await req('/api/version')).json()).version;
 assert.equal((await req('/api/recipes/r1/vote','POST',{},false)).status,401);
 assert.equal((await req('/api/recipes/missing/vote','POST',{})).status,404);
 r=await req('/api/recipes/r1/vote','POST',{});assert.equal(r.status,200);
 assert.deepEqual((await r.json()).recipe.votes,['stage-test']);
 b=await (await req('/api/bootstrap')).json();assert.deepEqual(b.recipes.find(x=>x.id==='r1').votes,['stage-test']);
 assert.deepEqual(b.recipes.find(x=>x.id==='r2').votes,[]);
 assert.notEqual((await (await req('/api/version')).json()).version,version);
 const other=await fetch('http://127.0.0.1:18379/api/recipes/r1/vote',{method:'POST',headers:{'x-clawchat-user-id':'other'}});
 assert.deepEqual((await other.json()).recipe.votes,['stage-test','other']);
 r=await req('/api/recipes/r1/vote','POST',{});assert.deepEqual((await r.json()).recipe.votes,['other']);
 const content='🧊 睡前把冷冻室的「五花肉」挪到冷藏慢解冻';
 r=await req('/api/notes','POST',{content,days:1});assert.equal(r.status,201);const thaw=(await r.json()).item;
 b=await (await req('/api/bootstrap')).json();assert.ok(b.notes.some(n=>n.id===thaw.id));
 assert.equal(thaw.expires_on,new Date(Date.parse(b.serverToday)+86400000).toISOString().slice(0,10));
 const snap=spawnSync('python3',['pack-1-agent-orchestration/tools/kitchen_db.py','snapshot'],{env:{...process.env,HOME:home,KITCHEN_AGENT_HOME:path.join(home,'.kitchen-agent')},encoding:'utf8'});
 assert.equal(snap.status,0);assert.ok(JSON.parse(snap.stdout).data.active_notes.some(n=>n.content===content));
 assert.equal((await req('/api/notes/'+thaw.id,'DELETE')).status,200);
 b=await (await req('/api/bootstrap')).json();assert.ok(!b.notes.some(n=>n.id===thaw.id));
 r=await req('/api/fridge','POST',{id:'chicken',canonical_key:'chicken',name:{zh:'鸡肉',en:'Chicken'},level:4});assert.equal(r.status,201);
 r=await req('/api/fridge/chicken','PATCH',{level:99});assert.equal(r.status,400);
 r=await req('/api/cook/finish','POST',{recipe_id:'r1',deductions:[{id:'chicken',levels:1}]});assert.equal(r.status,200);
 b=await (await req('/api/bootstrap')).json();assert.equal(b.fridge[0].level,3);assert.equal(b.polaroids.length,1);
 r=await req('/api/cook/finish','POST',{recipe_id:'r1',deductions:[{id:'chicken',levels:1},{id:'missing',levels:1}]});assert.equal(r.status,400);
 b=await (await req('/api/bootstrap')).json();assert.equal(b.fridge[0].level,3);assert.equal(b.polaroids.length,1);
 r=await req('/api/shop','POST',{id:'buy-chicken',name:{zh:'鸡腿肉',en:'Chicken'},canonical_key:'chicken'});assert.equal(r.status,201);
 await req('/api/shop/buy-chicken','PATCH',{done:true});r=await req('/api/shop/restock','POST',{ids:['buy-chicken']});assert.equal(r.status,200);
 b=await (await req('/api/bootstrap')).json();const bought=b.fridge.find(x=>x.id==='chicken');assert.equal(b.fridge.length,1);assert.equal(bought.canonical_key,'chicken');assert.equal(bought.days,3);assert.equal(bought.level,4);
 r=await req('/api/cook/finish','POST',{recipe_id:'r1',deductions:[{id:'chicken',levels:1},{id:'chicken',levels:1}]});assert.equal(r.status,400);
 r=await req('/api/cook/sos','POST',{recipe_id:'r1',step_index:0,problem:'太咸了'});const sos=await r.json();assert.ok(sos.current_step);assert.ok(sos.recipe);assert.equal(sos.recipe_id,'r1');
 assert.equal((await req('/api/does-not-exist')).status,404);
 }finally{p.kill();rmSync(home,{recursive:true,force:true});}});

import {createHash} from 'node:crypto';
import net from 'node:net';
const digest=bytes=>createHash('sha256').update(bytes).digest('hex').slice(0,12);
const scripts=html=>[...html.matchAll(/<script\s+src="([^"]+)"/g)].map(m=>m[1]).filter(s=>!s.startsWith('https:'));
test('served scripts identify their bytes and track source changes without editing HTML',async t=>{
 const temp=mkdtempSync(path.join(os.tmpdir(),'simmer-fingerprints-'));
 let child;
 try{
  for(const pack of ['pack-1-agent-orchestration','pack-2-liveware-dashboard'])cpSync(pack,path.join(temp,pack),{recursive:true,filter:s=>!s.includes('/assets/')&&!s.endsWith('/assets')});
  const env={...process.env,KITCHEN_AGENT_HOME:path.join(temp,'home')};
  const seed=spawnSync('python3',['pack-1-agent-orchestration/schema/seed_recipes.py'],{cwd:temp,env,encoding:'utf8'});assert.equal(seed.status,0,seed.stderr);
  const port=await new Promise(resolve=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>resolve(p));});});
  child=spawn(process.execPath,['pack-2-liveware-dashboard/server/liveware-server.mjs'],{cwd:temp,env:{...env,PORT:String(port)},stdio:'ignore'});
  const req=url=>fetch(`http://127.0.0.1:${port}${url.startsWith('/')?'':'/'}${url}`,{headers:{'x-clawchat-user-id':'fingerprint-test'}});
  let healthy=false;for(let i=0;i<200;i++){try{healthy=(await req('/api/health')).ok;if(healthy)break;}catch{}await new Promise(r=>setTimeout(r,25));}assert.ok(healthy,'server started');
  const htmlPath=path.join(temp,'pack-2-liveware-dashboard/public/index.html'),original=readFileSync(htmlPath,'utf8');
  await t.test('all eight local addresses hash the actual response, stale hashes fail',async()=>{
   const html=await (await req('/')).text(),urls=scripts(html);assert.equal(urls.length,8);
   assert.equal(await (await req('/index.html')).text(),html);
   for(const url of urls){
    const match=url.match(/^([\w-]+)\.([a-f0-9]{12})\.js$/);assert.ok(match,url);
    const response=await req(url);assert.equal(response.status,200,url);const bytes=Buffer.from(await response.arrayBuffer());assert.equal(digest(bytes),match[2]);
    assert.deepEqual(Buffer.from(await (await req(match[1]+'.js')).arrayBuffer()),bytes);
    const stale=`${match[1]}.${match[2]==='000000000000'?'111111111111':'000000000000'}.js`;
    writeFileSync(path.join(temp,'pack-2-liveware-dashboard/public',stale),bytes);
    assert.equal((await req(stale)).status,404,'stale disk copies cannot bypass fingerprint validation');
   }
   assert.equal(readFileSync(htmlPath,'utf8'),original);
  });
  await t.test('disk and generated script changes invalidate addresses while server stays running',async()=>{
   for(const [file,base,change] of [
    ['pack-2-liveware-dashboard/public/app-wiring.js','app-wiring',s=>s+'\n// changed bytes\n'],
    ['pack-1-agent-orchestration/schema/basic-seasonings.json','basic-seasonings-data',s=>JSON.stringify({...JSON.parse(s),fingerprintTest:true})]
   ]){
    const before=scripts(await (await req('/')).text()).find(s=>s.startsWith(base+'.'));
    const p=path.join(temp,file);writeFileSync(p,change(readFileSync(p,'utf8')));
    const after=scripts(await (await req('/')).text()).find(s=>s.startsWith(base+'.'));
    assert.notEqual(after,before);assert.equal((await req(before)).status,404);
    const response=await req(after);assert.equal(response.status,200);assert.equal(digest(Buffer.from(await response.arrayBuffer())),after.split('.').at(-2));
   }
  });
  await t.test('already fingerprinted deployment HTML still serves current scripts',async()=>{
   const html=await (await req('/')).text();writeFileSync(htmlPath,html);
   assert.equal(await (await req('/')).text(),html);
   for(const url of scripts(html))assert.equal((await req(url)).status,200);
   assert.equal((await req('/%2e%2e%2fAGENTS.md')).status,404);
  });
 }finally{if(child){child.kill();await new Promise(r=>child.once('exit',r));}rmSync(temp,{recursive:true,force:true});}
});
