import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {mkdtempSync,rmSync,writeFileSync,readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import os from 'node:os';
import path from 'node:path';

test('master reference remains byte identical',()=>assert.equal(createHash('sha256').update(readFileSync('pack-2-liveware-dashboard/public/ui_master_reference.html')).digest('hex'),'b0d70f7c1b7473eab0564edefa861305419559a732ac42a513132f4909b7ab32'));
test('v2 API inventory, quantities, plans, external sync and model SOS',async t=>{
 const home=mkdtempSync(path.join(os.tmpdir(),'simmer-v2-'));
 const fake=path.join(home,'hermes');
 writeFileSync(fake,`#!/usr/bin/env python3\nimport sys,os,json\nprompt=sys.stdin.read()\nopen(os.path.join(os.environ['KITCHEN_AGENT_HOME'],'prompt'),'w').write(prompt)\nmode=open(os.path.join(os.environ['KITCHEN_AGENT_HOME'],'mode')).read()\nif mode=='fail': sys.exit(1)\nif mode=='bad': print('{"advice":""}')\nelse: print(json.dumps({'advice':'先关火，分次加入现有番茄汁稀释，再尝味。'}))\n`,{mode:0o700});
 writeFileSync(path.join(home,'mode'),'ok');
 const env={...process.env,KITCHEN_AGENT_HOME:home,KITCHEN_HERMES:fake,PORT:'18381'};
 const seed=spawnSync('python3',['pack-1-agent-orchestration/schema/seed_recipes.py'],{env});assert.equal(seed.status,0,seed.stderr.toString());
 const legacy=spawnSync('python3',['-c',"import sqlite3,os; c=sqlite3.connect(os.path.join(os.environ['KITCHEN_AGENT_HOME'],'kitchen.db')); c.execute('ALTER TABLE shopping_items DROP COLUMN qty_count'); c.execute('ALTER TABLE shopping_items DROP COLUMN qty_text'); c.execute(\"INSERT INTO shopping_items(id,name_json) VALUES('legacy','{\\\"zh\\\":\\\"青椒\\\"}')\"); c.commit()"],{env});assert.equal(legacy.status,0,legacy.stderr.toString());
 const p=spawn(process.execPath,['pack-2-liveware-dashboard/server/liveware-server.mjs'],{env,stdio:['ignore','pipe','pipe']});let errors='';p.stderr.on('data',b=>errors+=b);
 async function req(url,method='GET',body){const r=await fetch('http://127.0.0.1:18381/api/'+url,{method,headers:{'x-clawchat-user-id':'viewer-v2','content-type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});const data=await r.json();assert.ok(r.ok,JSON.stringify(data));return data;}
 try{
  for(let i=0;i<100;i++){try{await req('health');break;}catch{if(i===99)throw Error(errors);await new Promise(r=>setTimeout(r,30));}}
  const migrated=(await req('bootstrap')).shop.find(x=>x.id==='legacy');assert.equal(migrated.qty_count,1);assert.equal(migrated.qty_text,null);await req('shop/legacy','DELETE');
  await t.test('bilingual ingredient emoji API defaults, generic overrides and restock',async()=>{
   for(const [name,emoji] of [['青椒','🫑'],['Bell peppers','🫑'],['五花肉','🥓'],['Beef brisket','🥩'],['青苹果','🍏'],['Strawberries','🍓'],['鱿鱼','🦑'],['Oysters','🦪'],['鸡蛋','🥚'],['Rice','🍚'],['Pasta','🍝']]){
    const item=(await req('shop','POST',{name:{en:name},emoji:'🛒'})).item;assert.equal(item.emoji,emoji,name);
    await req('shop/'+item.id,'PATCH',{done:true});
    const result=await req('shop/restock','POST',{ids:[item.id]});
    const stocked=result.fridge.find(x=>x.name.en===name);assert.equal(stocked.icon,emoji,name);
    await req('fridge/'+stocked.id,'DELETE');
   }
   const special=(await req('fridge','POST',{name:{zh:'青椒'},icon:'✨',asset_key:'broccoli'})).item;
   assert.equal(special.icon,'✨');assert.equal(special.asset_key,'broccoli');await req('fridge/'+special.id,'DELETE');
  });
  await t.test('fridge upserts arbitrary names and respects zones; receipts use same path',async()=>{
   const a=(await req('fridge','POST',{name:{zh:'五花肉'},qty:{metric:'500g',imperial:'500g'}})).item;
   const b=(await req('fridge','POST',{name:{zh:'五 花 肉！'},qty:{metric:'500g',imperial:'500g'}})).item;
   assert.equal(a.id,b.id);assert.equal(b.qty.metric,'1000g');assert.equal(b.level,4);
   const c=(await req('fridge','POST',{name:{zh:'五花肉'},zone:'freezer'})).item;assert.notEqual(c.id,a.id);
   const tomato=(await req('fridge','POST',{name:{zh:'西红柿'}})).item;
   const scanned=await req('fridge/scan-receipt','POST',{items:[{name:{zh:'番茄'}}]});assert.equal(scanned.items[0].id,tomato.id);assert.equal(scanned.items[0].qty.metric,'2份');
  });
  await t.test('shopping merges counts, validates PATCH, restocks with amount',async()=>{
   const a=(await req('shop','POST',{name:{zh:'鸡蛋'},qty_count:2,qty_text:'6个'})).item;
   const b=(await req('shop','POST',{name:{zh:'鸡蛋'},qty_count:3,qty_text:'6个'})).item;assert.equal(a.id,b.id);assert.equal(b.qty_count,5);
   await req('shop/'+a.id,'PATCH',{qty_count:2,done:true});
   const invalid=await fetch('http://127.0.0.1:18381/api/shop/'+a.id,{method:'PATCH',headers:{'x-clawchat-user-id':'v','content-type':'application/json'},body:'{"qty_count":0}'});assert.equal(invalid.status,400);
   await req('fridge','POST',{name:{zh:'鸡蛋'},qty:{metric:'6个',imperial:'6个'}});
   const result=await req('shop/restock','POST',{ids:[a.id]});assert.equal(result.fridge.find(x=>x.canonical_key==='eggs').qty.metric,'18个');assert.equal(result.shop.length,0);
  });
  await t.test('different pack sizes preserve total and CLI restock removes purchased rows',async()=>{
   const a=(await req('shop','POST',{name:{zh:'牛腩'},qty_text:'500g',qty_count:2})).item;
   const b=(await req('shop','POST',{name:{zh:'牛腩'},qty_text:'300g'})).item;assert.equal(b.qty_count,3);
   await req('shop/'+a.id,'PATCH',{done:true});
   const result=await req('shop/restock','POST',{ids:[a.id]});assert.equal(result.fridge.find(x=>x.canonical_key==='牛腩').qty.metric,'1300g');
   assert.equal((await req('fridge','POST',{name:{en:'Eggplant'}})).item.canonical_key,'eggplant');
  });
  await t.test('multi-dish plans dedup, delete, bootstrap identity and settlement',async()=>{
   const a=(await req('plan','POST',{recipe_id:'r1',note:'一起吃'})).item;
   assert.equal((await req('plan','POST',{recipe_id:'r1'})).item.id,a.id);
   const b=(await req('plan','POST',{recipe_id:'r2'})).item;
   const boot=await req('bootstrap');assert.equal(boot.todayPlan.length,2);assert.match(boot.todayDate,/^\d{4}-\d{2}-\d{2}$/);assert.equal(boot.viewer_user_id,'viewer-v2');assert.equal(boot.todayPlan[0].recipe.title.zh.length>0,true);
   await req('plan/'+b.id,'DELETE');assert.equal((await req('bootstrap')).todayPlan.length,1);
   const failed=await fetch('http://127.0.0.1:18381/api/cook/finish',{method:'POST',headers:{'x-clawchat-user-id':'v','content-type':'application/json'},body:JSON.stringify({recipe_id:'r1',deductions:[{id:'does-not-exist',levels:1}]})});assert.equal(failed.status,400);assert.equal((await req('bootstrap')).todayPlan.length,1);
   await req('cook/finish','POST',{recipe_id:'r1',deductions:[]});assert.equal((await req('bootstrap')).todayPlan.length,0);
  });
  await t.test('household timezone determines local today, not server calendar',async()=>{
   await req('profile','PATCH',{timezone:'Etc/GMT+12'});
   assert.equal((await req('bootstrap')).todayDate,new Date(Date.now()-12*3600000).toISOString().slice(0,10));
   await req('profile','PATCH',{timezone:'Asia/Shanghai'});
  });
  await t.test('CLI updates and same-second PATCH change fingerprints',async()=>{
   const a=await req('version');
   const r=spawnSync('python3',['pack-1-agent-orchestration/tools/kitchen_db.py','fridge','add',JSON.stringify({name_json:{zh:'青椒'}})],{env});assert.equal(r.status,0,r.stdout.toString());
   const b=await req('version');assert.notEqual(a.version,b.version);
   const boot=await req('bootstrap');const pepper=boot.fridge.find(x=>x.name.zh==='青椒');assert.ok(pepper);
   await req('fridge/'+pepper.id,'PATCH',{level:2});assert.notEqual((await req('version')).version,b.version);
  });
  await t.test('SOS uses real model advice with stock, step and household; errors fallback',async()=>{
   await req('diners','POST',{name:{zh:'家人'},hardRestrictions:['花生过敏']});
   const data=await req('cook/sos','POST',{recipe_id:'r1',step_index:0,problem:'太咸了'});assert.equal(data.advice,'先关火，分次加入现有番茄汁稀释，再尝味。');assert.equal(data.fallback,false);
   const prompt=readFileSync(path.join(home,'prompt'),'utf8');assert.match(prompt,/花生过敏/);assert.match(prompt,/青椒/);assert.ok(data.current_step);
   for(const mode of ['fail','bad']){writeFileSync(path.join(home,'mode'),mode);const fallback=await req('cook/sos','POST',{recipe_id:'r1',problem:'糊底了'});assert.equal(fallback.fallback,true);assert.match(fallback.advice,/关火/);}
  });
 }finally{p.kill();await new Promise(r=>p.once('exit',r));rmSync(home,{recursive:true,force:true});}
});
