import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {mkdtempSync,writeFileSync,readFileSync,rmSync} from 'node:fs';
import os from 'node:os';
import path from 'node:path';

test('share imports forward URL, images/subtitles and reuse local cover; walls skip model',async()=>{
 const home=mkdtempSync(path.join(os.tmpdir(),'share-import-'));
 const python=path.join(home,'python-wrapper'),hermes=path.join(home,'hermes');
 writeFileSync(python,`#!/usr/bin/env python3
import os,sys,json
home=os.environ['KITCHEN_AGENT_HOME']
if sys.argv[1].endswith('scrape_recipe.py'):
 open(home+'/url.txt','w').write(sys.argv[-1])
 print(open(home+'/scraped.json').read())
else:os.execvp('python3',['python3']+sys.argv[1:])
`,{mode:0o700});
 writeFileSync(hermes,`#!/usr/bin/env python3
import os,sys,json
home=os.environ['KITCHEN_AGENT_HOME']
open(home+'/model.json','w').write(json.dumps({'args':sys.argv[1:],'prompt':sys.stdin.read()}))
print(json.dumps({'recipe':{'title':{'zh':'煎蛋'},'ingredients':[{'name':{'zh':'盐'},'qty':{'metric':'1g'}}],'steps':[{'title':{'zh':'煎熟'}}],'prepList':['洗净','备料'],'antiFail':{'zh':'煎熟'},'orig':{'salt':'少许'},'adapted':{'salt':'约1g'}}}))
`,{mode:0o700});
 const env={...process.env,KITCHEN_AGENT_HOME:home,KITCHEN_PYTHON:python,KITCHEN_HERMES:hermes,PORT:'18387'};
 assert.equal(spawnSync('python3',['pack-1-agent-orchestration/schema/seed_recipes.py'],{env}).status,0);
 const server=spawn(process.execPath,['pack-2-liveware-dashboard/server/liveware-server.mjs'],{env,stdio:['ignore','pipe','pipe']});
 let errors='';server.stderr.on('data',b=>errors+=b);
 const request=async(route,body)=>{const response=await fetch('http://127.0.0.1:18387'+route,{method:body?'POST':'GET',headers:{'x-clawchat-user-id':'share-test','content-type':'application/json'},body:body?JSON.stringify(body):undefined});return {status:response.status,data:await response.json()};};
 const fixture=data=>writeFileSync(path.join(home,'scraped.json'),JSON.stringify(data));
 try{
  for(let i=0;i<100;i++){try{await request('/api/health');break;}catch{if(i===99)throw Error(errors);await new Promise(r=>setTimeout(r,30));}}
  const cover=path.join(home,'cover.png'),second=path.join(home,'second.png');
  const png=Buffer.concat([Buffer.from('89504e470d0a1a0a0000000d49484452','hex'),Buffer.alloc(24)]);writeFileSync(cover,png);writeFileSync(second,png);
  fixture({status:'ok',tier:'xhs_images',source_url:'https://www.xiaohongshu.com/explore/id',material:{images:[cover,second],cover_image:cover,title:'煎蛋',description:'盐少许'},needs_agent_extraction:true});
  let result=await request('/api/recipes/import',{url:'【煎蛋】复制本段打开小红书 https://xhslink.com/a/XXX，去看看！'});
  assert.equal(result.status,200);assert.equal(result.data.ok,true);assert.match(result.data.recipe.asset_key,/^custom:/);
  assert.deepEqual(readFileSync(path.join(home,'dish-images',result.data.recipe.asset_key.slice(7))),png);
  assert.equal(result.data.recipe.source_url,'https://www.xiaohongshu.com/explore/id');assert.equal(result.data.recipe.orig.salt,'少许');
  assert.equal(readFileSync(path.join(home,'url.txt'),'utf8'),'https://xhslink.com/a/XXX');
  let model=JSON.parse(readFileSync(path.join(home,'model.json')));assert.equal(model.args[model.args.indexOf('--image')+1],cover);assert.ok(model.prompt.includes(second));assert.match(model.prompt,/EVERY material image/);assert.match(model.prompt,/concrete grams\/ml\/spoon/);
  fixture({status:'ok',tier:'xhs_subtitles',title:'汤',subtitles:[{text:'00:00:01,000 --> 00:00:02,000\nAdd salt'}],needs_agent_extraction:true});
  result=await request('/api/recipes/import',{url:'87 复制打开抖音，看看 https://v.douyin.com/iXXX/。'});
  assert.equal(result.data.ok,true);assert.equal(readFileSync(path.join(home,'url.txt'),'utf8'),'https://v.douyin.com/iXXX/');
  assert.equal(result.data.recipe.source_url,'https://v.douyin.com/iXXX/');
  model=JSON.parse(readFileSync(path.join(home,'model.json')));assert.ok(model.prompt.includes('Add salt'));assert.equal(model.args.includes('--image'),false);
  rmSync(path.join(home,'model.json'));fixture({status:'blocked',reason:'login_or_antibot',fallback:'ask_user_upload'});
  result=await request('/api/recipes/import',{url:'分享 https://xhslink.com/a/login。'});assert.equal(result.status,200);assert.equal(result.data.reason,'login_or_antibot');
  assert.throws(()=>readFileSync(path.join(home,'model.json')));
  result=await request('/api/recipes/import',{url:'没有链接'});assert.equal(result.status,400);
 }finally{server.kill();await new Promise(r=>server.once('exit',r));rmSync(home,{recursive:true,force:true});}
});
