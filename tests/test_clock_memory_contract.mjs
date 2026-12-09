import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {mkdtempSync,rmSync,writeFileSync} from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
test('bootstrap uses household clock, migrates old memory tables and exposes note aliases through REST',async()=>{
 const home=mkdtempSync(path.join(os.tmpdir(),'simmer-clock-')),env={...process.env,KITCHEN_AGENT_HOME:home,PORT:'18389'};
 const cli=(...args)=>{const r=spawnSync('python3',args,{env,encoding:'utf8'});assert.equal(r.status,0,r.stdout+r.stderr);return JSON.parse(r.stdout);};
 cli('pack-1-agent-orchestration/schema/seed_recipes.py');
 cli('-c',`import sqlite3,os
c=sqlite3.connect(os.environ['KITCHEN_AGENT_HOME']+'/kitchen.db')
for table,cols in [('kitchen_notes',['scope','expires_at']),('kitchen_events',['action','summary'])]:
 for col in cols:c.execute('ALTER TABLE '+table+' DROP COLUMN '+col)
c.commit()
print('{}')`);
 const preload=path.join(home,'clock.mjs');
 writeFileSync(preload,`const RealDate=Date;globalThis.Date=class extends RealDate{constructor(...args){super(...(args.length?args:['2026-12-09T12:00:00Z']));}static now(){return RealDate.parse('2026-12-09T12:00:00Z');}};`);
 const p=spawn(process.execPath,['--import',pathToFileURL(preload).href,'pack-2-liveware-dashboard/server/liveware-server.mjs'],{env,stdio:['ignore','pipe','pipe']});let errors='';p.stderr.on('data',b=>errors+=b);
 const req=(route,method='GET',body)=>fetch('http://127.0.0.1:18389/api/'+route,{method,headers:{'x-clawchat-user-id':'clock-test','content-type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});
 const json=async(...args)=>{const r=await req(...args);assert.ok(r.ok,await r.clone().text());return r.json();};
 try{
  for(let i=0;i<100;i++){try{await req('health');break;}catch{assert.ok(i<99,errors);await new Promise(r=>setTimeout(r,30));}}
  const boot=await json('bootstrap');assert.equal(boot.serverToday,'2026-12-09');
  const xmas=boot.recipes.find(r=>r.festId==='xmas');assert.equal(xmas.daysToFest,16);assert.equal(xmas.festDate,'2026-12-25');assert.match(xmas.badge.zh,/16/);
  const before=(await json('version')).version;
  const {item}=await json('notes','POST',{content:'今天清淡点',scope:'temp',expires_at:'2026-12-09'});
  assert.equal(item.scope,'temp');assert.equal(item.expires_at,'2026-12-09');assert.equal(item.expires_on,'2026-12-10');
  assert.notEqual((await json('version')).version,before);
  assert.equal((await json('bootstrap')).notes[0].content,'今天清淡点');
  const pinned=(await json('notes','POST',{content:'长期清淡',scope:'long'})).item;assert.equal(pinned.expires_at,null);
  assert.equal((await req('notes','POST',{content:'x',scope:'wrong'})).status,400);
  assert.equal((await req('notes','POST',{content:'x',expires_at:'2026-02-30'})).status,400);
  await json('notes/'+item.id,'DELETE');assert.equal((await json('bootstrap')).notes.length,1);
  const shot=cli('pack-1-agent-orchestration/tools/kitchen_db.py','snapshot').data;
  assert.ok(shot.profile.auto_dish_image);assert.equal(shot.active_notes[0].scope,'long');assert.equal(shot.recent_liveware_events[0].action,'note_remove');
 }finally{p.kill();await new Promise(r=>p.once('exit',r));rmSync(home,{recursive:true,force:true});}
});
