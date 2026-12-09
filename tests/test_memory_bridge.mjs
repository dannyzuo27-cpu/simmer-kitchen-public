import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {mkdtempSync,rmSync} from 'node:fs';
import os from 'node:os';
import path from 'node:path';
const DB='pack-1-agent-orchestration/tools/kitchen_db.py';
test('dashboard writes leave a board trail and fridge-door notes reach the agent snapshot',async()=>{
 const home=mkdtempSync(path.join(os.tmpdir(),'simmer-bridge-')),env={...process.env,KITCHEN_AGENT_HOME:home,PORT:'18388'};
 const cli=(...args)=>{const r=spawnSync('python3',args,{env,encoding:'utf8'});assert.equal(r.status,0,r.stdout+r.stderr);return JSON.parse(r.stdout);};
 const sql=statement=>cli('-c',"import sqlite3,os;c=sqlite3.connect(os.environ['KITCHEN_AGENT_HOME']+'/kitchen.db');c.execute("+JSON.stringify(statement)+");c.commit();print('{}')");
 const snapshot=()=>cli(DB,'snapshot').data,trail=()=>snapshot().recent_changes.map(x=>x.source+' '+x.kind+' '+x.text);
 cli('pack-1-agent-orchestration/schema/seed_recipes.py');
 const p=spawn(process.execPath,['pack-2-liveware-dashboard/server/liveware-server.mjs'],{env,stdio:['ignore','pipe','pipe']});let errors='';p.stderr.on('data',b=>errors+=b);
 const req=(route,method='GET',body,auth=true)=>fetch('http://127.0.0.1:18388'+route,{method,headers:{...(auth?{'x-clawchat-user-id':'bridge'}:{}),'content-type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});
 const json=async(route,method,body)=>(await req(route,method,body)).json();
 try{
  for(let i=0;i<100;i++){try{await req('/api/health');break;}catch{assert.ok(i<99,errors);await new Promise(r=>setTimeout(r,30));}}
  const boot=await json('/api/bootstrap');assert.deepEqual(boot.notes,[]);assert.deepEqual(trail(),[]);
  await json('/api/fridge','POST',{id:'avocado',name:{zh:'牛油果',en:'Avocado'},qty:{metric:'1盒',imperial:'1 box'}});
  await json('/api/fridge','POST',{id:'avocado',name:{zh:'牛油果',en:'Avocado'},qty:{metric:'2盒',imperial:'2 boxes'}});
  await json('/api/fridge/avocado','PATCH',{level:2});await json('/api/fridge/avocado','PATCH',{zone:'freezer',days:90});
  await json('/api/fridge/avocado','DELETE');
  await json('/api/shop','POST',{id:'eggs',name:{zh:'鸡蛋',en:'Eggs'},qty_count:2,qty_text:'6个'});
  await json('/api/shop/eggs','PATCH',{done:true});await json('/api/shop/eggs','PATCH',{done:false});await json('/api/shop/eggs','PATCH',{qty_count:4});
  await json('/api/shop','POST',{id:'wings',name:{zh:'鸡翅',en:'Wings'}});await json('/api/shop/wings','PATCH',{done:true});
  await json('/api/shop/restock','POST',{ids:['wings']});
  await json('/api/shop','POST',{id:'salt',name:{zh:'盐',en:'Salt'}});await json('/api/shop/salt','DELETE');
  await json('/api/diners','POST',{id:'dad',name:{zh:'爸爸',en:'Dad'}});await json('/api/diners/dad','PATCH',{active:false});await json('/api/diners/dad','DELETE');
  await json('/api/plan','POST',{recipe_id:'r2'});await json('/api/plan','POST',{recipe_id:'r2'});await json('/api/plan','POST',{recipe_id:'r6'});
  // Settlement is delegated to the CLI, which appends its own trail row tagged as the dashboard.
  await json('/api/cook/finish','POST',{recipe_id:'r2',deductions:[]});
  const open=(await json('/api/bootstrap')).todayPlan;assert.deepEqual(open.map(x=>x.recipe_id),['r6']);
  await json('/api/plan/'+open[0].id,'DELETE');
  assert.deepEqual(trail(),[
   'board plan_remove 今晚出单移出 番茄土豆炖牛腩',
   'board cook_finish 出单完成：可乐鸡翅',
   'board plan_add 今晚出单 +番茄土豆炖牛腩',
   'board plan_add 今晚出单 +可乐鸡翅',
   'board diner_delete 移除家人 爸爸',
   'board diner_update 家人 爸爸 今晚不回家吃',
   'board diner_add 添加家人 爸爸',
   'board shop_delete 买菜清单移除 盐',
   'board shop_add 买菜清单 +盐 ×1',
   'board restock 采购入库 1 样：鸡翅',
   'board shop_update 鸡翅 已买 ✓',
   'board shop_add 买菜清单 +鸡翅 ×1',
   'board shop_update 鸡蛋 ×4',
   'board shop_update 鸡蛋 取消已买',
   'board shop_update 鸡蛋 已买 ✓',
   'board shop_add 买菜清单 +鸡蛋 ×2',
   'board fridge_delete 冰箱移除 牛油果',
   'board fridge_update 牛油果 移到冷冻、保质 90 天',
   'board fridge_update 牛油果 余量 2/4',
   'board fridge_add 冷藏加入 牛油果 ×2盒',
   'board fridge_add 冷藏加入 牛油果 ×1盒']);
  assert.match(snapshot().recent_changes[0].at,/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/);
  // The dashboard always sends the whole profile; only real changes reach the trail.
  const {profile}=boot;
  const whole={autoDishImage:profile.autoDishImage,kitchenName:profile.kitchenName,lang:profile.lang,unit:profile.unit,nearFestival:profile.nearFestival,region:profile.region,festivalIndex:profile.festivalIndex,thawChecked:profile.thawChecked};
  await json('/api/profile','PATCH',whole);assert.equal(trail()[0],'board plan_remove 今晚出单移出 番茄土豆炖牛腩');
  await json('/api/profile','PATCH',{...whole,thawChecked:true,kitchenName:{zh:'老张家',en:'Zhang Kitchen'}});
  assert.equal(trail()[0],'board profile_update 看板设置 厨房改名「老张家」、睡前解冻已安排 ✓');assert.equal(trail().at(-1),'board fridge_add 冷藏加入 牛油果 ×1盒');
  // Thirty rows are kept, newest first, whichever side wrote them.
  for(let i=0;i<30;i++)await json('/api/shop','POST',{id:'item'+i,name:{zh:'菜'+i,en:'Greens'+i}});
  assert.equal(trail().length,30);assert.equal(trail()[0],'board shop_add 买菜清单 +菜29 ×1');assert.equal(trail().at(-1),'board shop_add 买菜清单 +菜0 ×1');
  // Fridge-door notes: pinned first, duplicates return the note already on the door.
  const note=await json('/api/notes','POST',{content:'  明晚有朋友来做客  ',days:3});assert.equal(note.item.content,'明晚有朋友来做客');assert.equal(note.item.source,'board');assert.equal(note.item.pinned,false);
  assert.equal((await json('/api/notes','POST',{content:'明晚有朋友来做客'})).item.id,note.item.id);
  const pinned=await json('/api/notes','POST',{content:'爸爸不吃香菜',pinned:true});assert.equal(pinned.item.expires_on,null);assert.equal(pinned.item.pinned,true);
  assert.equal(trail()[0],'board note_add 贴便签「爸爸不吃香菜」');
  const yesterday=new Date(Date.now()-2*86400000).toISOString().slice(0,10),future='2030-01-01';
  for(const [body,message] of [[{content:'   '},'content required'],[{content:'x'.repeat(161)},'exceeds'],[{content:5},'content required'],[{content:'x',days:0},'days must be'],[{content:'x',days:1.5},'days must be'],[{content:'x',days:'3'},'days must be'],[{content:'x',days:3651},'days must be'],[{content:'x',expires_on:'2026-02-30'},'YYYY-MM-DD'],[{content:'x',expires_on:20261210},'YYYY-MM-DD'],[{content:'x',expires_on:yesterday},'future date'],[{content:'x',pinned:'yes'},'pinned must be boolean'],[{content:'x',pinned:true,days:3},'cannot expire'],[{content:'x',expires_on:future,days:3},'either'],[{content:'x',color:'yellow'},'Unknown field'],['[]','JSON object required']]){
   const response=await req('/api/notes','POST',body);assert.equal(response.status,400,JSON.stringify(body));assert.match((await response.json()).error,new RegExp(message));}
  const seven=await json('/api/notes','POST',{content:'这周爸妈来住三天',days:7});
  assert.equal(seven.item.expires_on,new Date(Date.parse(boot.todayDate)+7*86400000).toISOString().slice(0,10));
  // Expired rows are invisible, cannot be torn off and are physically removed.
  sql("INSERT INTO kitchen_notes(id,content,pinned,expires_on,source) VALUES('stale','过期的便签',0,'2000-01-01','agent')");
  let current=await json('/api/bootstrap');assert.deepEqual(current.notes.map(x=>x.content),['爸爸不吃香菜','这周爸妈来住三天','明晚有朋友来做客']);
  assert.equal((await req('/api/notes','GET')).status,404);assert.equal((await req('/api/notes/stale','DELETE')).status,404);assert.equal((await req('/api/notes/missing','DELETE')).status,404);
  // A note pinned from ClawChat changes the version, so the dashboard refreshes within its 3-second poll.
  const before=(await json('/api/version')).version;
  const fromChat=cli(DB,'note','add',JSON.stringify({content:'周五加班不回家吃'})).data;assert.equal(fromChat.source,'agent');
  assert.notEqual((await json('/api/version')).version,before);
  current=await json('/api/bootstrap');assert.deepEqual(current.notes.map(x=>[x.content,x.source]),[['爸爸不吃香菜','board'],['周五加班不回家吃','agent'],['这周爸妈来住三天','board'],['明晚有朋友来做客','board']]);
  assert.equal(trail()[0],'agent note_add 贴便签「周五加班不回家吃」');
  await json('/api/notes/'+fromChat.id,'DELETE');assert.equal(trail()[0],'board note_remove 撕掉便签「周五加班不回家吃」');
  const kept=cli('-c',"import sqlite3,os,json;c=sqlite3.connect(os.environ['KITCHEN_AGENT_HOME']+'/kitchen.db');print(json.dumps(c.execute('SELECT count(*),sum(id=\"stale\") FROM kitchen_notes').fetchone()))");
  assert.deepEqual(kept,[3,0]);
  assert.equal((await req('/api/notes','POST',{content:'需要登录'},false)).status,401);
  const cross=await fetch('http://127.0.0.1:18388/api/notes',{method:'POST',headers:{'x-clawchat-user-id':'bridge','content-type':'application/json',origin:'https://evil.example'},body:JSON.stringify({content:'跨站写入'})});
  assert.equal(cross.status,403);
 }finally{p.kill();await new Promise(r=>p.once('exit',r));rmSync(home,{recursive:true,force:true});}
});
