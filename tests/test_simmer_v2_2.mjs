import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {mkdtempSync,readFileSync,rmSync,symlinkSync} from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
test('master reference stays byte-for-byte unchanged',()=>{
 assert.equal(createHash('sha256').update(readFileSync('pack-2-liveware-dashboard/public/ui_master_reference.html')).digest('hex'),'b0d70f7c1b7473eab0564edefa861305419559a732ac42a513132f4909b7ab32');
});
test('private dish art API, profile migration, pantry matching and version fingerprints',async()=>{
 const home=mkdtempSync(path.join(os.tmpdir(),'simmer22-')),env={...process.env,KITCHEN_AGENT_HOME:home,PORT:'18384'};
 const cli=(...args)=>{const r=spawnSync('python3',args,{env,encoding:'utf8'});assert.equal(r.status,0,r.stdout+r.stderr);return JSON.parse(r.stdout);};
 cli('pack-1-agent-orchestration/schema/seed_recipes.py');
 // Exercise the server's own legacy migration independently of CLI migration.
 cli('-c',"import sqlite3,os,json;c=sqlite3.connect(os.environ['KITCHEN_AGENT_HOME']+'/kitchen.db');c.execute('ALTER TABLE household_profile DROP COLUMN auto_dish_image');c.commit();print('{}')");
 const p=spawn(process.execPath,['pack-2-liveware-dashboard/server/liveware-server.mjs'],{env,stdio:['ignore','pipe','pipe']});let errors='';p.stderr.on('data',b=>errors+=b);
 const req=(route,method='GET',body,auth=true)=>fetch('http://127.0.0.1:18384'+route,{method,headers:{...(auth?{'x-clawchat-user-id':'v22'}:{}),'content-type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});
 const json=async(route,method,body)=>(await req(route,method,body)).json();
 try{
  for(let i=0;i<100;i++){try{await req('/api/health');break;}catch{assert.ok(i<99,errors);await new Promise(r=>setTimeout(r,30));}}
  let boot=await json('/api/bootstrap');assert.equal(boot.profile.autoDishImage,true);
  assert.equal((await json('/api/profile','PATCH',{autoDishImage:false})).profile.autoDishImage,false);
  assert.equal((await json('/api/bootstrap')).profile.autoDishImage,false);
  assert.equal((await req('/api/profile','PATCH',{autoDishImage:'false'})).status,400);
  assert.equal(cli('pack-1-agent-orchestration/tools/kitchen_db.py','profile','get').data.auto_dish_image,0);
  const r1=boot.recipes.find(r=>r.id==='r1');assert.deepEqual(r1.matchInfo.missingList.map(x=>x.id),['tomato','eggs']);
  await json('/api/fridge','POST',{id:'empty-salt',name:{en:'Salt'},zone:'low',level:0});
  boot=await json('/api/bootstrap');assert.ok(boot.recipes.find(r=>r.id==='r1').matchInfo.missingList.some(x=>x.id==='salt'));
  const before=(await json('/api/version')).version;
  const saved=cli('pack-1-agent-orchestration/tools/kitchen_db.py','recipe','save-image','r1','pack-2-liveware-dashboard/public/assets/dishes/roast_chicken.png');
  assert.equal(saved.asset_key,'custom:r1.png');assert.notEqual((await json('/api/version')).version,before);
  assert.equal((await json('/api/bootstrap')).recipes.find(r=>r.id==='r1').asset_key,'custom:r1.png');
  assert.equal((await req(saved.url,'GET',undefined,false)).status,401);
  const response=await req(saved.url);assert.equal(response.status,200);assert.equal(response.headers.get('content-type'),'image/png');
  assert.deepEqual(Buffer.from(await response.arrayBuffer()),readFileSync(home+'/dish-images/r1.png'));
  const head=await req(saved.url,'HEAD');assert.equal(head.status,200);assert.equal((await head.arrayBuffer()).byteLength,0);assert.ok(Number(head.headers.get('content-length'))>0);
  for(const filename of ['..%2fsecret.png','%2e%2e%5csecret.png','r1.png%00','r1.svg','r1.png/extra'])assert.ok((await req('/api/dish-images/'+filename)).status>=400);
  assert.equal((await req('/api/dish-images/absent.png')).status,404);
  symlinkSync(home+'/dish-images/r1.png',home+'/dish-images/link.png');assert.equal((await req('/api/dish-images/link.png')).status,404);
 }finally{p.kill();await new Promise(r=>p.once('exit',r));rmSync(home,{recursive:true,force:true});}
});
