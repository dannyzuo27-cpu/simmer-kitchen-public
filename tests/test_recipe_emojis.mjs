import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn, spawnSync} from 'node:child_process';
import {mkdtempSync, readFileSync, writeFileSync, rmSync} from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import resolver from '../pack-2-liveware-dashboard/public/ingredient-emoji.js';
const schema='pack-1-agent-orchestration/schema/';
const rules=JSON.parse(readFileSync(schema+'ingredient-emojis.json'));
const dishRules=JSON.parse(readFileSync(schema+'recipe-emojis.json'));
const resolve=resolver.createRecipeEmojiResolver(rules,dishRules);
const starters=JSON.parse(readFileSync(schema+'starter_recipes.json'));
const cases=[['草莓蛋糕','dessert','🍰'],['酸菜鱼','main','🐟'],['未知甜品','dessert','🍮'],['未知节日菜','festival','🏮'],['未知菜','main','🍲'],['番茄意面','main','🍝'],['鸡蛋沙拉','main','🥗'],['玉米汤','main','🥣'],['牛肉面','main','🍜'],['馄饨','main','🥟'],['蛋炒饭','main','🍚']];
test('recipe resolver prefers dish types, then ingredients, then category; preserves starter icons',()=>{
 for(const [title,category,emoji] of cases)for(const stored of [undefined,'','🍲','✨'])
  assert.equal(resolve({zh:title},category,stored),stored==='✨'?'✨':emoji,title);
 for(const r of starters.filter(r=>r.emoji!=='🍲'))assert.equal(resolve(r.title,r.category,r.emoji),r.emoji,r.id);
});
test('recipe import persists smart emojis and leaves the 12 starter emojis intact',async()=>{
 const home=mkdtempSync(path.join(os.tmpdir(),'recipe-emojis-'));
 const fake=path.join(home,'scraper');
 // Substitute only the external scraper boundary; exercise HTTP import and SQLite insertion.
 writeFileSync(fake,'#!/usr/bin/env python3\nimport os\nprint(open(os.path.join(os.environ["KITCHEN_AGENT_HOME"],"scraped.json")).read())\n',{mode:0o700});
 const env={...process.env,KITCHEN_AGENT_HOME:home,KITCHEN_PYTHON:fake,PORT:'18386'};
 const seed=spawnSync('python3',[schema+'seed_recipes.py'],{env});assert.equal(seed.status,0,seed.stderr.toString());
 const server=spawn(process.execPath,['pack-2-liveware-dashboard/server/liveware-server.mjs'],{env,stdio:['ignore','pipe','pipe']});
 let errors='';server.stderr.on('data',b=>errors+=b);
 const request=async(route,body)=>{
  const r=await fetch('http://127.0.0.1:18386'+route,{method:body?'POST':'GET',headers:{'x-clawchat-user-id':'emoji-test','content-type':'application/json'},body:body?JSON.stringify(body):undefined});
  const data=await r.json();assert.ok(r.ok,JSON.stringify(data));return data;
 };
 try {
  for(let i=0;i<100;i++){try{await request('/api/health');break;}catch{if(i===99)throw Error(errors);await new Promise(r=>setTimeout(r,30));}}
  for(const [title,category,emoji] of cases)for(const stored of [undefined,'🍲','✨']){
   writeFileSync(path.join(home,'scraped.json'),JSON.stringify({recipe:{title:{zh:title},category,emoji:stored,ingredients:[{name:{zh:'盐'}}],steps:[{title:{zh:'煮熟'}}],prepList:['准备','洗净'],adapted:{},orig:{}}}));
   const result=await request('/api/recipes/import',{url:'https://example.com/recipe'});
   assert.equal(result.recipe.emoji,stored==='✨'?'✨':emoji,title);
   const boot=await request('/api/bootstrap');
   assert.equal(boot.recipes.find(r=>r.id===result.recipe.id).emoji,result.recipe.emoji);
  }
  const boot=await request('/api/bootstrap');
  for(const r of starters)assert.equal(boot.recipes.find(x=>x.id===r.id).emoji,r.emoji,r.id);
 } finally {
  server.kill();await new Promise(r=>server.once('exit',r));rmSync(home,{recursive:true,force:true});
 }
});
