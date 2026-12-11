import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';
const root=fileURLToPath(new URL('../',import.meta.url));
const html=fs.readFileSync(root+'public/index.html','utf8');
const master=fs.readFileSync(root+'public/ui_master_reference.html','utf8');
const source=html.match(/<script>\s*\/\/[\s\S]*?<\/script>/)[0].replace(/^<script>/,'').replace(/<\/script>$/,'');
const wiring=fs.readFileSync(root+'public/app-wiring.js','utf8');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
async function app(profile = {}) {
 const elements=new Map();
 function element(id){ if(!elements.has(id))elements.set(id,{innerHTML:'',textContent:'',value:'',style:{},classList:{hidden:true,add(name){if(name==='hidden')this.hidden=true;},remove(name){if(name==='hidden')this.hidden=false;},contains(name){return name==='hidden'&&this.hidden;}},focus(){},appendChild(){},remove(){},setAttribute(){},removeAttribute(){}}); return elements.get(id); }
 const requests=[];const shop=[];const settledPlans=new Set();
 let fail=false;
 const context={console,URL,crypto:{randomUUID:()=>String(Math.random()).slice(2)},setTimeout:()=>0,clearTimeout(){},setInterval:()=>0,clearInterval(){},document:{getElementById:element,createElement:()=>element(Math.random()),createDocumentFragment:()=>({appendChild(){}}),querySelectorAll:()=>[]},localStorage:{getItem:()=>null},fetch:async(url,options)=>{requests.push([url,options]); if(fail) return {ok:false,status:500,json:async()=>({ok:false,error:'test failure <img src=x>'})}; if(url==='/api/cook/finish')settledPlans.add(JSON.parse(options.body).plan_id);if(url==='/api/shop'&&options.method==='POST')shop.unshift(JSON.parse(options.body));if(url.startsWith('/api/shop/')&&options.method==='PATCH'){const item=shop.find(x=>x.id===url.split('/').at(-1));if(item)Object.assign(item,JSON.parse(options.body));} return {ok:true,json:async()=>url.endsWith('bootstrap')?{profile,todayPlan:vm.runInContext('state.todayPlan',ctx).filter(p=>!settledPlans.has(p.id)),diners:[],fridge:[],shop:JSON.parse(JSON.stringify(shop)),polaroids:[],recipes:vm.runInContext('state.recipes',ctx)}:{ok:true}};}};
 context.window=context;
 const ctx=vm.createContext(context);vm.runInContext(fs.readFileSync(root+'public/festival-clock.js','utf8'),ctx);vm.runInContext(source,ctx);ctx.ingredientEmojiRules=JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/ingredient-emojis.json','utf8'));ctx.starterRecipeEmojis=Object.fromEntries(JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/starter_recipes.json','utf8')).map(r=>[r.id,r.emoji]));ctx.recipeEmojiRules=JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/recipe-emojis.json','utf8'));vm.runInContext(fs.readFileSync(root+'public/ingredient-emoji.js','utf8'),ctx);ctx.basicSeasoningRules=JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/basic-seasonings.json','utf8'));vm.runInContext(fs.readFileSync(root+'public/basic-seasonings.js','utf8'),ctx);ctx.dietaryRules=JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/dietary-rules.json','utf8'));vm.runInContext(fs.readFileSync(root+'public/dietary-check.js','utf8'),ctx);vm.runInContext(wiring,ctx);await tick();
 return {ctx,element,requests,fail:()=>{fail=true;},run:code=>vm.runInContext(code,ctx)};
}
// Valid agent fixture for legacy presentation/settlement tests. Production still
// validates and applies it; rule output alone must never expose a home checklist.
function readyOrder(a) {
 a.run(`{
 const base=buildCookSequence(state.todayPlan.map(p=>({planId:p.id,recipe:state.recipes.find(r=>r.id===p.recipe_id)})));
 const payload={v:1,totalMinutes:base.totalMinutes,summary:null,
 dishes:base.dishes.map(d=>({dish:d.planId,start:d.startAt,finish:d.finishAt,canWait:d.canWait})),
 steps:[...base.prep.map(p=>({dish:p.planId,prep:p.steps.map((_,i)=>i),minutes:p.minutes})),...base.actions.map(x=>({dish:x.planId,step:x.stepIndex,at:base.dishes.find(d=>d.planId===x.planId).startAt,minutes:x.minutes,handsOff:x.kind==='hands-off'}))]};
 state.cookSequence={state:'ready',matches:true,payload};renderBody();
 }`);
 assert.equal(a.run('tonightSequence().source'),'agent');
}
test('approved CSS and complete SVG navigation preserved',()=>{
 assert.equal(html.match(/<style>[\s\S]*?<\/style>/)[0],master.match(/<style>[\s\S]*?<\/style>/)[0]);
 assert.equal(html.split('    function renderBottomNav()')[1].split('    function renderToday()')[0],master.split('    function renderBottomNav()')[1].split('    function renderToday()')[0]);
});
test('cold bootstrap has no sample household, renders all original tabs and cooking',async()=>{
 const a=await app(); assert.equal(a.run('state.diners.length+state.fridge.length+state.shop.length+state.polaroids.length'),0);
 assert.equal(a.run('state.recipes.length'),12);
 for(const tab of ['today','fridge','recipes','shop'])a.run(`switchTab('${tab}')`);
 assert.match(a.run('buildFridgeListHtml()'),/fridge-cavity/);
 a.run("openFocusCook('r1','step')");assert.match(a.element('focus-cook-overlay').innerHTML,/🆘 急救/);
 for(const sheet of ['diners','settings','quickAdd'])a.run(`openSheet('${sheet}')`);
 assert.equal(a.requests[0][0],'/api/bootstrap');
});
test('optimistic shop mutation persists and failed mutation rolls back',async()=>{
 const a=await app();a.run("addShopItem('苹果')");assert.equal(a.run('state.shop.length'),1);await tick();
 assert.equal(a.requests.findLast(x=>x[0]==='/api/shop')[1].method,'POST');
 a.fail();a.run('toggleShop(state.shop[0].id)');assert.equal(a.run('state.shop[0].done'),true);await tick();assert.equal(a.run('state.shop[0].done'),false);
 assert.match(a.element('toast-slot').innerHTML,/&lt;img/);
});
test('untrusted record text escaped in rendering and unsafe identifiers rejected',async()=>{
 const a=await app();a.run(`state.fridge.push({id:'safe',name:{zh:'<img src=x onerror=alert(1)>',en:'bad'},qty:{metric:'1',imperial:'1'},zone:'fridge',days:1,level:3,icon:'<svg onload=alert(1)>'});switchTab('fridge')`);
 assert.doesNotMatch(a.element('app-scroll').innerHTML,/<img src=x|<svg onload/);
 assert.match(a.element('app-scroll').innerHTML,/&lt;img/);
 assert.throws(()=>a.run(`validateIds({id:"x');alert(1)//"})`));
 assert.equal(a.run('state.fridge[0].name.zh'),'<img src=x onerror=alert(1)>');
});
test('profile, diner and fridge edits persist; canonical ingredient cooking deductions match',async()=>{
 const a=await app();
 a.run('toggleLang()');await tick();assert.equal(a.requests.at(-1)[0],'/api/profile');assert.ok(!('diners' in JSON.parse(a.requests.at(-1)[1].body)));
 a.element('new-diner-name').value='Family';a.element('new-diner-role').value='Balanced';a.run('saveNewDiner()');await tick();assert.equal(a.requests.at(-1)[0],'/api/diners');
 a.run("state.fridge.push({id:'uuid1',canonical_key:'eggs',name:{zh:'鸡蛋',en:'Eggs'},qty:{metric:'1',imperial:'1'},zone:'fridge',shelf:'mid',days:1,level:4,icon:'🍗'})");
 a.run("setItemLevel('uuid1',3)");await tick();assert.equal(a.requests.at(-1)[0],'/api/fridge/uuid1');
 a.run("openFocusCook('r1','step');finishCooking()");await tick();
 const request=a.requests.find(x=>x[0]==='/api/cook/finish');assert.ok(request);assert.deepEqual(JSON.parse(request[1].body).deductions,[{id:'uuid1',levels:1}]);
});

test('header statistics hydrate from household profile and cold defaults show zero',async()=>{
 const empty=await app();
 assert.match(empty.element('streak-pill').innerHTML,/零浪费第 0 天 · 已省 ¥0/);
 assert.doesNotMatch(empty.element('app-scroll').innerHTML,/🧔🏻👍|👴🏻👍|👩🏻❤️/);
 const populated=await app({zero_waste_streak_days:9,total_saved_amount:42.5,currency_symbol:'€'});
 assert.match(populated.element('streak-pill').innerHTML,/零浪费第 9 天 · 已省 €42.5/);
 populated.run("state.lang='en';renderHeader()");
 assert.match(populated.element('streak-pill').innerHTML,/ZERO WASTE D9 · SAVED €42.5/);
 const invalid=await app({zero_waste_streak_days:'<img src=x>',total_saved_amount:-5,currency_symbol:'<svg onload=alert(1)>'});
 assert.equal(invalid.run('state.zero_waste_streak_days'),0);
 assert.equal(invalid.run('state.total_saved_amount'),0);
 assert.doesNotMatch(invalid.element('streak-pill').innerHTML,/<svg onload/);
});
test('quick inventory preserves canonical food identity and conservative fresh expiry',async()=>{
 const a=await app();
 const examples={spinach:['小菠菜','Spinach'],tofu:['嫩豆腐','silken tofu'],chicken:['鸡腿肉','Chicken thigh'],broccoli:['西兰花','Broccoli'],milk:['鲜牛奶','Fresh milk'],shrimp:['冻虾仁','Frozen shrimp'],eggs:['鸡蛋','Eggs'],ramen:['豚骨速食面','Ramen'],mushroom:['东北干花菇','Dried shiitake'],pasta:['全麦意面','Whole pasta']};
 for(const [canonical,inputs] of Object.entries(examples))for(const text of inputs){
   a.element('inventory-text').value=text;a.run('saveInventory()');await tick();
   const request=a.requests.findLast(x=>x[0]==='/api/fridge' && x[1].method==='POST');
   const item=JSON.parse(request[1].body);assert.equal(item.canonical_key,canonical,text);assert.equal(item.days,3);
 }
 a.element('inventory-text').value='unknown fresh food';a.run('saveInventory()');await tick();
 assert.equal(JSON.parse(a.requests.findLast(x=>x[0]==='/api/fridge')[1].body).days,3);
});
test('level-only fridge PATCH excludes days and unchanged fields; explicit day change is retained',async()=>{
 const a=await app();
 a.run("state.fridge.push({id:'f1',canonical_key:'tofu',name:{zh:'豆腐',en:'Tofu'},qty:{metric:'1',imperial:'1'},zone:'fridge',shelf:'mid',days:1,level:4,icon:'⬜'})");
 a.run("setItemLevel('f1',2)");await tick();
 assert.deepEqual(JSON.parse(a.requests.at(-1)[1].body),{level:2});
 a.run("flipZone('f1')");await tick();
 assert.deepEqual(JSON.parse(a.requests.at(-1)[1].body),{zone:'freezer',days:90});
});
test('recipe missing ingredients retain canonical identity in shopping POST',async()=>{
 const a=await app();a.run("addMissingToShop('r1')");await tick();
 const posts=a.requests.filter(x=>x[0]==='/api/shop').map(x=>JSON.parse(x[1].body));
 assert.ok(posts.length>0);
 assert.deepEqual(posts.map(x=>x.canonical_key),Array.from(a.run("state.recipes.find(r=>r.id==='r1').ingredients.filter(i=>!basicSeasoning(i)).map(i=>canonicalIngredient(i.name.zh))")));
});
test('toast escapes malicious user text at the rendering boundary',async()=>{
 const a=await app();a.run(`addShopItem('<img src=x onerror=alert(1)>')`);
 assert.doesNotMatch(a.element('toast-slot').innerHTML,/<img src=x/);
 assert.match(a.element('toast-slot').innerHTML,/&lt;img src=x onerror=alert\(1\)&gt;/);
 await tick();
});

test('manual inventory drawer submits arbitrary food, zone, amount and expiry',async()=>{
 const a=await app();a.run('openInventory()');assert.match(a.element('sheet-content').innerHTML,/inventory-zone/);
 a.element('inventory-text').value='五花肉';a.element('inventory-zone').value='freezer';a.element('inventory-qty').value='500g';a.element('inventory-days').value='60';
 a.run('saveInventory()');await tick();
 const item=JSON.parse(a.requests.findLast(x=>x[0]==='/api/fridge'&&x[1].method==='POST')[1].body);
 assert.equal(item.canonical_key,'五花肉');assert.equal(item.zone,'freezer');assert.equal(item.qty.metric,'500g');assert.equal(item.days,60);
 assert.equal(a.requests.at(-1)[0],'/api/bootstrap');
});
test('shopping parses counts/specifications and stepper PATCH never drops below one',async()=>{
 const a=await app();a.run("addShopItem('鸡蛋 x2')");await tick();
 let post=JSON.parse(a.requests.findLast(x=>x[0]==='/api/shop')[1].body);assert.equal(post.name.zh,'鸡蛋');assert.equal(post.qty_count,2);
 a.run("addShopItem('五花肉 500g')");await tick();post=JSON.parse(a.requests.findLast(x=>x[0]==='/api/shop')[1].body);assert.equal(post.qty_text,'500g');assert.equal(post.qty_count,1);
 a.run("state.shop=[{id:'count1',name:{zh:'菜',en:'Food'},note:{zh:'',en:''},qty_count:1,done:false}];changeShopQty('count1',-1)");await tick();assert.equal(a.requests.filter(x=>x[0]==='/api/shop/count1').length,0);
 a.run("changeShopQty('count1',1)");await tick();assert.equal(JSON.parse(a.requests.findLast(x=>x[0]==='/api/shop/count1')[1].body).qty_count,2);
 a.run("state.shop=[{id:'count1',name:{zh:'菜',en:'Food'},note:{zh:'',en:''},qty_count:2,qty_text:'500g',done:false}];switchTab('shop')");assert.match(a.element('app-scroll').innerHTML,/500g/);assert.match(a.element('app-scroll').innerHTML,/changeShopQty/);
});
test('tonight menu renders multiple courses and missing amounts aggregate across dishes',async()=>{
 const a=await app();
 a.run("state.todayPlan=[{id:'plan1',recipe_id:'r1',note:''},{id:'plan2',recipe_id:'r6',note:''}];renderBody()");
 assert.match(a.element('app-scroll').innerHTML,/今晚整单/);assert.match(a.element('app-scroll').innerHTML,/removePlan\('plan1'\)/);
 a.run("addMissingToShop('r1')");await tick();
 const posts=a.requests.filter(x=>x[0]==='/api/shop').map(x=>JSON.parse(x[1].body));
 assert.equal(posts.filter(x=>x.canonical_key==='番茄').length,1);assert.equal(posts.find(x=>x.canonical_key==='番茄').qty_text,'4个');
 a.run('openPlanPicker()');assert.match(a.element('sheet-content').innerHTML,/addPlan/);
});
test('silent sync changes only on new versions and protects input drawers and scroll',async()=>{
 const a=await app();
 a.run(`document.visibilityState='visible';globalThis.syncReads=0;globalThis.versionText='v1';globalThis.hydrates=0;api=async()=>{syncReads++;return {version:versionText};};hydrate=async()=>{hydrates++;document.getElementById('app-scroll').scrollTop=0;};ready=true;`);
 a.element('app-scroll').scrollTop=117;
 await a.run('checkVersion()');assert.equal(a.run('hydrates'),0);
 a.run("versionText='v2'");await a.run('checkVersion()');assert.equal(a.run('hydrates'),1);assert.equal(a.element('app-scroll').scrollTop,117);
 await a.run('checkVersion()');assert.equal(a.run('hydrates'),1);
 a.run("openInventory();versionText='v3'");await a.run('checkVersion()');assert.equal(a.run('hydrates'),1);
 a.run('closeSheet()');await a.run('checkVersion()');assert.equal(a.run('hydrates'),2);
 a.run("document.visibilityState='hidden';versionText='v4'");await a.run('checkVersion()');assert.equal(a.run('hydrates'),2);
});

test('cooking deducts one available row per ingredient across zones and old duplicates',async()=>{
 const a=await app();a.run(`state.fridge=['first','duplicate','frozen'].map((id,i)=>({id,canonical_key:'eggs',name:{zh:'鸡蛋',en:'Eggs'},qty:{metric:'1份',imperial:'1'},zone:i===2?'freezer':'fridge',shelf:'mid',days:2,level:4,icon:'🍗'}));openFocusCook('r1','step');finishCooking()`);await tick();
 const request=a.requests.find(x=>x[0]==='/api/cook/finish');assert.deepEqual(JSON.parse(request[1].body).deductions,[{id:'first',levels:1}]);
});
test('in-flight silent bootstrap does not overwrite a newly opened input drawer',async()=>{
 const a=await app();
 a.run(`document.visibilityState='visible';globalThis.releaseBootstrap=null;api=()=>new Promise(resolve=>releaseBootstrap=resolve);globalThis.loading=hydrate(true);openInventory();state.fridgeSearch='typing';releaseBootstrap({profile:{kitchenName:{zh:'Remote',en:'Remote'}},diners:[],fridge:[],shop:[],recipes:[],polaroids:[]});`);
 await a.run('loading');assert.notEqual(a.run('state.kitchenName.zh'),'Remote');assert.equal(a.run('state.fridgeSearch'),'typing');
});
test('family input drawer blocks polling even when no input has focus',async()=>{
 const a=await app();a.run(`document.visibilityState='visible';globalThis.reads=0;api=async()=>{reads++;return {version:'x'};};openSheet('diners');state.addingDiner=true;`);
 await a.run('checkVersion()');assert.equal(a.run('reads'),0);
});

test('Chinese ingredient identities are allowed while record IDs remain safe',async()=>{
 const a=await app();assert.doesNotThrow(()=>a.run("validateIds({recipes:[{id:'r1',ingredients:[{id:'番茄',name:{zh:'番茄'}}]}]})"));
 assert.throws(()=>a.run("validateIds({recipes:[{id:\"bad');alert(1)//\"}]})"));
});

test('ingredient render fallbacks and grocery add use specific bilingual emojis',async()=>{
 const a=await app();
 for(const [name,emoji] of [['青椒','🫑'],['Pork belly','🥓'],['青苹果','🍏'],['Shrimp','🦐'],['Rice','🍚'],['Eggplant','🍆']]){
  assert.equal(a.run(`assetImage({name:{en:${JSON.stringify(name)}},icon:'🥬'},'ingredient')`),emoji);
  a.run(`addShopItem(${JSON.stringify(name)})`);await tick();
  assert.equal(JSON.parse(a.requests.findLast(x=>x[0]==='/api/shop')[1].body).emoji,emoji);
 }
 assert.equal(a.run("assetImage({canonical_key:'milk',icon:'🥬',name:{zh:'牛奶'}},'ingredient')"),'🥛');
 a.run("state.shop=[{id:'legacy',name:{zh:'牛腩'},emoji:'🛒',qty_count:1,note:{zh:'',en:''}}];switchTab('shop')");
 assert.match(a.element('app-scroll').innerHTML,/🥩/);
});

test('legacy ingredient asset keys always use bilingual emoji rules',async()=>{
 const a=await app();
 const rules=JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/ingredient-emojis.json','utf8'));
 for(const key of ['spinach','tofu','chicken','broccoli','milk','shrimp','eggs','ramen','mushroom','pasta']){
  const rule=rules.find(r=>r.aliases.includes(key==='eggs'?'egg':key));
  assert.ok(rule, key);
  for(const name of [{en:key},{zh:rule.aliases.find(alias=>/[^\x00-\x7F]/.test(alias))}]){
   assert.equal(a.run(`assetImage({id:'ing_${key}',canonical_key:'${key}',asset_key:'ing_${key}',name:${JSON.stringify(name)},icon:'🥬'},'ingredient')`),rule.emoji);
  }
 }
 assert.equal(a.run("assetImage({asset_key:'ing_broccoli',name:{zh:'青椒'},icon:'🥬'},'ingredient')"),'🫑');
 assert.equal(a.run("assetImage({asset_key:'ing_milk',name:{en:'Unknown food'},icon:'🥬'},'ingredient')"),'🥬');
});

test('dish artwork resolves preset/custom paths and gracefully falls back without assuming new files exist',async()=>{
 const a=await app();
 const manifest=JSON.parse(fs.readFileSync(root+'assets_manifest.json','utf8'));
 assert.equal(manifest.assets.length,13);
 for(const asset of manifest.assets.slice(1)){
  const key=asset.outputPath.replace('public/assets/','');
  const html=a.run(`assetImage(${JSON.stringify({asset_key:key,emoji:asset.replacesEmoji})},'dish')`);
  assert.ok(html.includes('/assets/'+key));assert.match(html,/onerror=/);
  assert.ok(html.includes('<span hidden>'+asset.replacesEmoji+'</span>'));
 }
 for(const [key,url] of [['custom:recipe_1.png','/api/dish-images/recipe_1.png'],['dishes/roast_chicken.png','/assets/dishes/roast_chicken.png'],['roast_chicken.png','/assets/dishes/roast_chicken.png']]){
  assert.ok(a.run(`assetImage({asset_key:${JSON.stringify(key)},emoji:'🍽️'},'dish')`).includes(url));
 }
 for(const key of ['custom:../secret.png','dishes/../secret.png','unknown',''])assert.equal(a.run(`assetImage({asset_key:${JSON.stringify(key)},emoji:'🍽️'},'dish')`),'🍽️');
});
test('pantry basics are stocked by default, explicit empty stock returns to missing and shopping',async()=>{
 const a=await app();
 a.run(`state.recipes=[{id:'basics',ingredients:['蒜','姜','盐','生抽','食用油','冰糖','料酒'].map((name,i)=>({id:'b'+i,name:{zh:name},qty:{metric:'1份'}}))}];state.fridge=[];state.todayPlan=[]`);
 assert.equal(a.run("getRecipeMatchInfo(state.recipes[0]).missingList.length"),0);
 assert.equal(a.run("getRecipeMatchInfo(state.recipes[0]).haveList.every(x=>x.pantryBasic)"),true);
 a.run("addMissingToShop('basics')");await tick();assert.equal(a.requests.filter(x=>x[0]==='/api/shop').length,0);
 a.run("state.fridge=[{id:'empty',name:{en:'garlic'},level:0,zone:'low'}]");
 assert.equal(a.run("getRecipeMatchInfo(state.recipes[0]).missingList.length"),1);
 a.run("addMissingToShop('basics')");await tick();
 const posts=a.requests.filter(x=>x[0]==='/api/shop');assert.equal(posts.length,1);assert.equal(JSON.parse(posts[0][1].body).name.zh,'蒜');
 assert.equal(a.run("basicSeasoning({name:{en:'green pepper'}})"),null);
});
test('AI cover switch defaults on and persists an explicit false',async()=>{
 const a=await app();a.run("openSheet('settings')");assert.match(a.element('sheet-content').innerHTML,/auto-dish-image/);
 assert.equal(a.run('state.autoDishImage'),true);a.run('toggleAutoDishImage()');await tick();
 assert.equal(a.run('state.autoDishImage'),false);assert.deepEqual(JSON.parse(a.requests.at(-1)[1].body),{autoDishImage:false});
});

test('dish assets resolve title and category while preserving custom emojis',async()=>{
 const a=await app();
 for(const r of JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/starter_recipes.json','utf8'))) {
  assert.equal(a.run(`assetImage(${JSON.stringify({...r,asset_key:null})},'dish')`),r.emoji,r.id);
 }
 for(const [title,category,expected] of [['草莓蛋糕','dessert','🍰'],['酸菜鱼','main','🐟'],['未知甜品','dessert','🍮'],['未知节日菜','festival','🏮'],['番茄意面','main','🍝'],['鸡蛋沙拉','main','🥗'],['玉米汤','main','🥣'],['牛肉面','main','🍜'],['馄饨','main','🥟'],['蛋炒饭','main','🍚']]) {
  for(const emoji of [undefined,'','🍲','✨']) {
   const item={title:{zh:title},category,emoji};
   assert.equal(a.run(`assetImage(${JSON.stringify(item)},'dish')`),emoji==='✨'?'✨':expected,title);
   const image=a.run(`assetImage(${JSON.stringify({...item,asset_key:'custom:test.png'})},'dish')`);
   assert.ok(image.includes(`<span hidden>${emoji==='✨'?'✨':expected}</span>`));
  }
 }
});

test('fridge notes render safely on both tabs with localized expiry and absent bootstrap fallback',async()=>{
 const a=await app();assert.equal(a.run('state.notes.length'),0);
 assert.equal(a.run('buildFridgeNotesHtml()'),'');
 a.run(`state.todayDate='2026-12-09';state.notes=[{id:'n1',content:'<img src=x onerror=alert(1)>',expires_on:'2026-12-12'},{id:'n2',content:'Tomorrow',expires_on:'2026-12-10'}]`);
 for(const tab of ['today','fridge']){
  a.run(`switchTab('${tab}')`);const output=a.element('app-scroll').innerHTML;
  assert.match(output,/&lt;img/);assert.doesNotMatch(output,/<img src=x/);
 }
 a.run("state.lang='en'");assert.match(a.run('buildFridgeNotesHtml()'),/3d left/);assert.match(a.run('buildFridgeNotesHtml()'),/Off tomorrow/);
 a.run("state.notes=[];switchTab('today')");assert.doesNotMatch(a.element('app-scroll').innerHTML,/removeNote\('/);
});
test('note composer posts default and pinned notes, ignores empty content and tears notes off',async()=>{
 const a=await app();a.run('openNoteComposer()');assert.match(a.element('sheet-content').innerHTML,/id="note-input"/);
 a.element('note-input').value='  Family dinner  ';await a.run('saveNote()');
 let request=a.requests.findLast(x=>x[0]==='/api/notes');assert.equal(request[1].method,'POST');assert.deepEqual(JSON.parse(request[1].body),{content:'Family dinner',days:3});
 a.run('openNoteComposer();state.noteDays=0');a.element('note-input').value='Keep this';await a.run('saveNote()');
 request=a.requests.findLast(x=>x[0]==='/api/notes');assert.deepEqual(JSON.parse(request[1].body),{content:'Keep this',pinned:true});
 const count=a.requests.length;a.element('note-input').value='   ';await a.run('saveNote()');assert.equal(a.requests.length,count);
 await a.run("removeNote('n1')");request=a.requests.find(x=>x[0]==='/api/notes/n1');assert.equal(request[1].method,'DELETE');
});

test('festival mode uses the nearest real date even without backend clock fields',async()=>{
 const a=await app();
 a.run("state.serverToday='2026-12-09';state.region='all';state.festivalIndex=0");
 assert.equal(a.run('getCurrentFestival().festId'),'xmas');
 assert.equal(a.run('getCurrentFestival().daysToFest'),16);
 assert.match(a.run('getCurrentFestival().badge.zh'),/16/);
 a.run("state.serverToday='2026-12-25'");
 assert.equal(a.run('getCurrentFestival().daysToFest'),0);
});

test('enabling festival mode resets a previously cycled festival to the nearest',async()=>{
 const a=await app();
 a.run("state.serverToday='2026-12-09';state.region='all';state.festivalIndex=2;state.nearFestival=false;toggleNearFestival(true)");
 assert.equal(a.run('getCurrentFestival().festId'),'xmas');
});

test('failed polling discards a stale server date and falls back to browser today',async()=>{
 const a=await app();
 a.run("document.visibilityState='visible';state.serverToday='2000-01-01';state.region='all';state.festivalIndex=0");
 a.fail();await a.run('checkVersion()');
 assert.equal(a.run('getCurrentFestival().festDate'),a.run("FestivalClock.nearestFirst(FestivalClock.recipesForToday(state.recipes,FestivalClock.localToday()).filter(r=>r.category==='festival'))[0].festDate"));
 assert.equal(a.run('state.serverToday'),null);
});

test('dietary status renders red conflict, checks only active diners and invites setup',async()=>{
 const a=await app();
 a.run("state.diners=[{active:true,name:{zh:'家人'},hardRestrictions:['halal']}]");
 assert.match(a.run("dietaryStatus(state.recipes.find(r=>r.id==='r3'))"),/text-\[#D94832\].*忌口冲突：家人/);
 assert.match(a.run("dietaryStatus(state.recipes.find(r=>r.id==='r1'))"),/已核对 1 位家人忌口/);
 a.run('state.diners[0].active=false');
 assert.match(a.run('dietaryStatus(state.recipes[0])'),/openSheet.*尚未设置家人忌口/);
});
test('thaw button posts named one-day note, derives checked state and deletes on cancellation',async()=>{
 const a=await app();a.run("state.fridge=[{id:'frozen',zone:'freezer',level:4,name:{zh:'五花肉'}}]");
 await a.run('toggleThaw()');
 const post=a.requests.find(x=>x[0]==='/api/notes');assert.equal(post[1].method,'POST');
 const note=JSON.parse(post[1].body);assert.equal(note.days,1);assert.match(note.content,/五花肉/);
 a.run(`state.notes=[{id:'thaw',content:${JSON.stringify(note.content)}}]`);
 assert.equal(a.run('hasThawNote()'),true);await a.run('toggleThaw()');
 assert.equal(a.requests.find(x=>x[0]==='/api/notes/thaw')[1].method,'DELETE');
 a.run('state.notes=[];state.fridge=[]');const n=a.requests.length;await a.run('toggleThaw()');assert.equal(a.requests.length,n);
});
test('meal empty state and absent calories render without invented nutrition',async()=>{
 const a=await app();assert.match(a.run('renderToday()'),/做完第一顿点「出锅打卡」/);
 a.run("state.lang='en';state.courseMode='dessert'");
 assert.match(a.run('renderToday()'),/Finish your first dish/);assert.doesNotMatch(a.run('renderToday()'),/150 kcal/);
});

test('order sequence acceptance r4 r1 r3 is deterministic across languages',async()=>{
 const a=await app();
 const s=a.run(`buildCookSequence(['r4','r1','r3'].map(id=>({planId:'p_'+id,recipe:state.recipes.find(r=>r.id===id)})))`);
 assert.deepEqual(Array.from(s.dishes,d=>[d.recipe.id,d.startAt,d.finishAt,d.canWait]),[['r4',0,15,true],['r3',0,15,false],['r1',8,18,false]]);
 assert.equal(s.totalMinutes,18);
 assert.deepEqual(Array.from(s.prep,d=>d.recipeId),['r3','r4','r1']);
 assert.deepEqual(Array.from(s.actions,d=>[d.recipeId,d.stepIndex]),[['r4',1],['r4',2],['r3',1],['r3',2],['r1',1],['r1',2]]);
 assert.equal(s.actions[1].kind,'hands-off');assert.equal(s.actions[1].minutes,5);assert.equal(s.actions[1].atMinute,null);
 assert.equal(s.actions[1].during.recipeId,'r3');assert.equal(s.actions[1].during.stepIndex,1);
 assert.equal(s.actions[3].kind,'active');assert.equal(s.actions[3].minutes,2);assert.equal(s.actions[4].atMinute,8);
 assert.deepEqual(Array.from(s.finish,d=>[d.recipeId,d.finishAt]),[['r4',15],['r3',15],['r1',18]]);
 a.run("state.lang='en'");assert.equal(JSON.stringify(a.run(`buildCookSequence(['r4','r1','r3'].map(id=>({planId:'p_'+id,recipe:state.recipes.find(r=>r.id===id)})))`)),JSON.stringify(s));
});
test('tonight order ticket replaces recommendation for two schedulable dishes',async()=>{
 const a=await app();a.run("state.todayPlan=['r4','r1','r3'].map(id=>({id:'p_'+id,recipe_id:id}));renderBody()");
 const ticket=a.element('app-scroll').innerHTML;
 assert.match(ticket,/今晚整单/);assert.match(ticket,/data-order-planning="pending"/);assert.doesNotMatch(ticket,/data-order-step|openOrderCook/);assert.doesNotMatch(ticket,/shuffleDinner\(\)/);
 a.run("state.todayPlan.length=1;renderBody()");assert.match(a.element('app-scroll').innerHTML,/shuffleDinner\(\)/);
 a.run("state.courseMode='dessert';state.recipes=state.recipes.filter(r=>r.category==='main');state.todayPlan=['r4','r1'].map(id=>({id:'p_'+id,recipe_id:id}));renderBody()");assert.match(a.element('app-scroll').innerHTML,/今晚整单/);
});

test('sequence handles missing data, English, durations and equal-time serving rules',async()=>{
 const a=await app();
 a.run(`function dish(id,text='Fry until ready',extra={}){return {planId:'p_'+id,recipe:{id,title:{en:id},steps:[{title:{en:text}}],...extra}}}`);
 const seq=code=>JSON.parse(JSON.stringify(a.run(code)));
 let s=seq("buildCookSequence([dish('one')])");assert.equal(s.totalMinutes,15);assert.equal(s.dishes[0].estimated,true);assert.equal(s.actions[0].minutes,null);assert.equal(s.actions[0].atMinute,0);
 s=seq("buildCookSequence([dish('a'),dish('b'),dish('c')])");assert.deepEqual(s.dishes.map(d=>d.finishAt),[15,18,21]);assert.deepEqual(s.dishes.map(d=>d.startAt),[0,3,6]);
 s=seq("buildCookSequence([dish('a','Simmer 5 minutes'),dish('b','Steam 3 min')])");assert.equal(s.totalMinutes,15);assert.deepEqual(s.finish.map(d=>d.finishAt),[15,15]);assert.ok(s.finish.every(d=>d.canWait));
 s=seq("buildCookSequence([dish('short','Fry',{time:'25 min'}),dish('long','Roast',{time:'1h30m'})])");assert.deepEqual(s.dishes.map(d=>d.totalMinutes),[90,25]);assert.ok(s.dishes.every(d=>!d.estimated));
 s=seq("buildCookSequence([{}, {recipe:{steps:[]}},dish('bad',''),dish('partial','', {steps:[{desc:{en:'Fry 2 min'}}]})])");assert.equal(s.skipped.length,3);assert.equal(s.dishes.length,1);assert.equal(s.actions[0].minutes,2);
 assert.equal(a.run("minutesIn('5 min, 10 minutes, 半小时, 一小时')"),60);
 assert.equal(a.run("isHandsOff('煮沸5分钟')"),false);assert.equal(a.run("isHandsOff('煮开')"),false);assert.equal(a.run("isHandsOff('煮2分钟')"),false);assert.equal(a.run("isHandsOff('小火煮3分钟')"),true);assert.equal(a.run("isHandsOff('煮汤。另炒菜5分钟')"),false);
 s=seq("buildCookSequence([dish('x','Fry',{steps:[{title:{en:'Marinate 5 minutes'}},{title:{en:'Fry 2 min'}},{title:{en:'Serve'}}]})])");assert.equal(s.prep[0].handsOff,true);assert.equal(s.prep[0].minutes,5);assert.equal(s.dishes[0].canWait,false);assert.deepEqual(s.actions.map(x=>x.atMinute),[0,2]);
 s=seq("buildCookSequence([dish('dessert','Bake',{category:'dessert'}),dish('main','Stew',{category:'main'})])");assert.deepEqual(s.dishes.map(d=>d.recipeId),['main','dessert']);
 s=seq("buildCookSequence([dish('salad','Chop vegetables')])");assert.equal(s.prep[0].steps.length,1);assert.equal(s.actions.length,0);
});
test('order render escapes text, isolates malformed recipes and preserves snapshot progress',async()=>{
 const a=await app();a.run(`state.recipes.find(r=>r.id==='r4').title.zh='<img src=x onerror=alert(1)>';state.todayPlan=['r4','r1','r3'].map(id=>({id:'p_'+id,recipe_id:id}));state.recipes.find(r=>r.id==='r3').steps=null;renderBody()`);
 assert.match(a.element('app-scroll').innerHTML,/&lt;img/);assert.doesNotMatch(a.element('app-scroll').innerHTML,/<img src=x/);assert.match(a.element('app-scroll').innerHTML,/未排入顺序/);
 a.run('openOrderCook();selectOrderAction(1)');assert.equal(a.run('state.cookScope'),'order');assert.equal(a.run('state.orderDishes.length'),3);
 assert.doesNotMatch(a.element('focus-cook-overlay').innerHTML,/<img src=x/);assert.match(a.element('focus-cook-overlay').innerHTML,/&lt;img/);
 a.run("state.orderPrepChecked['r4:0']=true;state.timerSec=42");await a.run('hydrate(true)');
 assert.equal(a.run('state.orderActionIdx'),1);assert.equal(a.run('state.timerSec'),42);assert.equal(a.run("state.orderPrepChecked['r4:0']"),true);
 a.run('openOrderCook()');assert.doesNotMatch(a.run("state.orderDishes[0].recipe.title.zh"),/&lt;/);
 a.run("state.todayPlan=[{id:'p_r1',recipe_id:'r1'}];openOrderCook()");assert.equal(a.run('state.cookScope'),'dish');
});
test('order settlement sends plan and deductions, prevents duplicates, keeps remaining dishes',async()=>{
 const a=await app();a.run(`state.todayPlan=['r4','r1','r3'].map(id=>({id:'p_'+id,recipe_id:id}));state.fridge=[{id:'tofu-stock',canonical_key:'tofu',level:3}];openOrderCook();selectOrderAction(1)`);
 const first=a.run("finishOrderDish('r4')");const duplicate=a.run("finishOrderDish('r4')");await Promise.all([first,duplicate]);
 let posts=a.requests.filter(x=>x[0]==='/api/cook/finish');assert.equal(posts.length,1);
 assert.deepEqual(JSON.parse(posts[0][1].body),{recipe_id:'r4',plan_id:'p_r4',deductions:[{id:'tofu-stock',levels:1}]});
 assert.equal(a.run('state.todayPlan.length'),2);assert.equal(a.run('state.orderDishes.length'),3);assert.equal(a.element('focus-cook-overlay').classList.contains('hidden'),false);
 assert.match(a.element('focus-cook-overlay').innerHTML,/已出锅 1\/3/);a.run("state.cookView='overview';renderFocusCook()");assert.match(a.element('focus-cook-overlay').innerHTML,/✓/);
 await a.run("finishOrderDish('r4')");assert.equal(a.requests.filter(x=>x[0]==='/api/cook/finish').length,1);
 a.run('selectOrderAction(3)');assert.equal(a.run('state.activeCookRecipeId'),'r3');assert.equal(a.run('state.focusStepIdx'),2);
 await a.run("requestSos('太咸了')");const sos=JSON.parse(a.requests.findLast(x=>x[0]==='/api/cook/sos')[1].body);assert.equal(sos.recipe_id,'r3');assert.equal(sos.step_index,2);
 await a.run("finishOrderDish('r3')");await a.run("finishOrderDish('r1')");assert.equal(a.element('focus-cook-overlay').classList.contains('hidden'),true);assert.equal(a.run('state.todayPlan.length'),0);
});
test('failed order settlement preserves state and single dish settlement includes plan_id',async()=>{
 const a=await app();a.run("state.todayPlan=['r4','r1'].map(id=>({id:'p_'+id,recipe_id:id}));openOrderCook()");a.fail();await a.run("finishOrderDish('r4')");assert.equal(a.run('Object.keys(state.orderDone).length'),0);assert.equal(a.run('state.todayPlan.length'),2);assert.match(a.element('toast-slot').innerHTML,/出锅失败/);
 const b=await app();b.run("state.todayPlan=[{id:'plan_r1',recipe_id:'r1'}];openFocusCook('r1');finishCooking()");await tick();assert.equal(JSON.parse(b.requests.find(x=>x[0]==='/api/cook/finish')[1].body).plan_id,'plan_r1');
});

test('numbered ticket and shared overview expose every real step and direct entry',async()=>{
 const a=await app();a.run("state.todayPlan=['r4','r1','r3'].map(id=>({id:'p_'+id,recipe_id:id}));renderBody()");
 readyOrder(a);
 const ticket=a.element('app-scroll').innerHTML;
 assert.match(ticket,/3 道菜 · 9 步/);assert.match(ticket,/现在先做/);assert.match(ticket,/第 8 分钟<\/span><wbr><span class="whitespace-nowrap">下锅<\/span>/);
 assert.equal((ticket.match(/现在下锅/g)||[]).length,2);
 assert.equal((ticket.match(/aria-label="移出今晚出单"/g)||[]).length,3);
 assert.deepEqual([...ticket.matchAll(/data-order-step="(\d+)"/g)].map(m=>Number(m[1])),[1,2,3,4,5,6,7,8,9]);
 assert.doesNotMatch(ticket,/↳/);assert.ok(!ticket.includes(a.run("cookLabel(state.recipes.find(r=>r.id==='r4').steps[2].desc)")));
 assert.match(ticket,/这 5 分钟不用看火，接着做第 6 步/);
 a.run('openOrderStep(0)');assert.equal(a.run('state.activeCookRecipeId'),'r3');assert.match(a.element('focus-cook-overlay').innerHTML,/第 1 步 \/ 共 9 步/);
 for(let i=0;i<9;i++){a.run(`selectOrderStep(${i})`);assert.match(a.element('focus-cook-overlay').innerHTML,new RegExp(`第 ${i+1} 步 / 共 9 步`));}
 let focus=a.element('focus-cook-overlay').innerHTML;assert.match(focus,/data-order-progress/);assert.match(focus,/接下来/);
 a.run("state.cookView='overview';renderFocusCook()");focus=a.element('focus-cook-overlay').innerHTML;
 assert.doesNotMatch(focus,/opacity-60/);assert.ok(focus.indexOf('🛑')>focus.indexOf('data-order-step="5"'));assert.ok(focus.indexOf('🛑')<focus.indexOf('data-order-step="6"'));
 a.run("state.lang='en';renderBody();selectOrderStep(4)");assert.match(a.element('app-scroll').innerHTML,/DO THIS FIRST/);assert.match(a.element('focus-cook-overlay').innerHTML,/Step 5 of 9/);assert.match(a.element('focus-cook-overlay').innerHTML,/Hands-off for 5 min/);
});

test('order progress reflects completion and forward navigation, not direct jumps',async()=>{
 const a=await app();a.run("state.todayPlan=['r4','r1','r3'].map(id=>({id:'p_'+id,recipe_id:id}));openOrderStep(8)");
 const progress=()=>a.element('focus-cook-overlay').innerHTML.split('data-order-progress>')[1].split('</div>')[0];
 assert.doesNotMatch(progress(),/bg-\[#1E2022\]/);
 a.run('selectOrderStep(0);moveOrderAction(1)');assert.equal(a.run("state.orderPrepChecked['r3:0']"),true);assert.match(progress(),/bg-\[#1E2022\]/);
});

 test('compact ticket prep titles preserve full overview text and short serving labels',async()=>{
 const a=await app();a.run("state.todayPlan=['r4','r1','r3'].map(id=>({id:'p_'+id,recipe_id:id}));renderBody()");
 readyOrder(a);
 const ticket=a.element('app-scroll').innerHTML;
 const full=a.run("cookLabel(state.recipes.find(r=>r.id==='r3').prepList[0])");
 assert.match(ticket,/<b>青椒炒肉丝<\/b>&nbsp;· 切丝腌肉/);assert.ok(!ticket.includes(full));
 assert.match(ticket,/data-order-first-text[^>]*>青椒炒肉丝&nbsp;· 切丝腌肉/);
 a.run('openOrderCook()');assert.ok(a.element('focus-cook-overlay').innerHTML.includes(full));
 a.run('selectOrderStep(4)');let focus=a.element('focus-cook-overlay').innerHTML;
 assert.match(focus,/青椒炒肉丝&nbsp;· 滑炒肉丝/);assert.match(focus,/📸 家常红烧豆腐&nbsp;· 出锅/);assert.doesNotMatch(focus,/block truncate/);assert.doesNotMatch(focus,/扣库存/);
 a.run("state.lang='en';renderFocusCook()");assert.match(a.element('focus-cook-overlay').innerHTML,/📸 Serve /);assert.doesNotMatch(a.element('focus-cook-overlay').innerHTML,/Update stock/);
 a.run("state.lang='zh'");assert.equal(a.run("orderStepText(tonightSequence(),{...orderSteps(tonightSequence())[0],steps:[{title:{zh:'切丝'}},{title:{zh:'腌肉'}}]},true)"),'切丝、腌肉');
 assert.equal(a.run("orderStepText(tonightSequence(),{...orderSteps(tonightSequence())[0],steps:[{title:{zh:''}}]},true)"),full);
 });

test('agent order adapter, safe fallback, text boundary and silent replan',async()=>{
 const a=await app();
 a.run(`state.todayPlan=['r4','r1','r3'].map((id,i)=>({id:'plan'+i,recipe_id:id}));
 const base=tonightSequence();
 const payload={v:1,totalMinutes:40,summary:'<img src=x onerror=alert(1)>',steps:[],dishes:[]};
 [...base.dishes].reverse().forEach(d=>{
   payload.dishes.push({dish:d.planId,start:0,finish:40,canWait:false});
   d.recipe.steps.forEach((s,i)=>payload.steps.push({dish:d.planId,step:i,at:i,handsOff:false,note:i===0?'<img src=x onerror=alert(1)>':null}));
 });
 state.cookSequence={state:'ready',matches:true,payload};renderBody();`);
 assert.match(a.element('app-scroll').innerHTML,/顺序由小咕噜排的，请结合火候调整。/);
 a.run("state.lang='en';renderBody()");assert.match(a.element('app-scroll').innerHTML,/Arranged by Simmer; adjust to your own stove\./);a.run("state.lang='zh';renderBody()");
 assert.equal(a.run('tonightSequence().source'),'agent');assert.equal(a.run('tonightSequence().totalMinutes'),40);
 assert.match(a.element('app-scroll').innerHTML,/小咕噜排的/);assert.match(a.element('app-scroll').innerHTML,/&lt;img src=x onerror=alert\(1\)&gt;/);assert.doesNotMatch(a.element('app-scroll').innerHTML,/<img src=x/);
 const expected=a.run('state.cookSequence.payload.dishes[0].dish');assert.equal(a.run('tonightSequence().dishes[0].planId'),expected);
 a.run("openOrderCook('step')");assert.match(a.element('focus-cook-overlay').innerHTML,/data-order-note/);assert.doesNotMatch(a.element('focus-cook-overlay').innerHTML,/<img src=x/);
 a.run("state.cookView='overview';renderFocusCook()");assert.match(a.element('focus-cook-overlay').innerHTML,/data-order-note/);
 for(const state of ['pending','failed']){
   a.run(`state.cookSequence.state='${state}';renderBody()`);assert.doesNotMatch(a.element('app-scroll').innerHTML,/data-order-step|按步骤文字估排/);assert.equal(a.run('tonightSequence().source'),undefined);assert.match(a.element('app-scroll').innerHTML,new RegExp(state==='pending'?'正在排':'没排出来'));
 }
 a.run("state.cookSequence.state='ready';state.cookSequence.matches=false;renderBody()");assert.equal(a.run('tonightSequence().source'),undefined);assert.doesNotMatch(a.element('app-scroll').innerHTML,/data-order-step|按步骤文字估排/);
 a.run("state.lang='en';renderBody()");assert.doesNotMatch(a.element('app-scroll').innerHTML,/data-order-step|Estimated from instructions/);a.run("state.lang='zh'");
 for(const bad of [null,{},[],{v:1,steps:[{}],dishes:[]},{v:1,totalMinutes:40,summary:[],steps:[],dishes:[]}]){
   a.run(`state.cookSequence={state:'ready',matches:true,payload:${JSON.stringify(bad)}};renderBody()`);assert.equal(a.run('tonightSequence().source'),undefined);
 }
 a.run("state.lang='en';state.cookSequence={state:'pending',matches:true};renderBody()");assert.match(a.element('app-scroll').innerHTML,/Simmer is planning/);
 a.run("state.cookSequence.state='failed';renderBody()");assert.match(a.element('app-scroll').innerHTML,/Simmer could not plan|Ask Simmer to replan/);
 const toast=a.element('toast-slot').innerHTML;await a.run('regenerateSequence()');assert.equal(a.element('toast-slot').innerHTML,toast);
 const request=a.requests.find(x=>x[0]==='/api/sequence/regenerate');assert.equal(request[1].method,'POST');assert.equal(request[1].body,'{}');
});

test('failed replan has human bilingual copy regardless of raw API error',async()=>{
 const a=await app();a.fail();
 for(const [lang,text] of [['zh','重排失败，请稍后重试。'],['en','Could not replan. Please try again.']]){
 a.run(`state.lang='${lang}'`);await a.run('regenerateSequence()');assert.ok(a.element('toast-slot').innerHTML.includes(text));
 }
});


test('recognizable names and sequence summary render completely without truncation',async()=>{
 const a=await app();
 a.run("state.recipes[0].title={zh:'番茄土豆炖牛腩',en:'Braised Beef Brisket with Tomato and Potato'};state.todayPlan=state.recipes.slice(0,2).map(r=>({id:'p_'+r.id,recipe_id:r.id}));renderBody()");
 readyOrder(a);
 const ticket=a.element('app-scroll').innerHTML;
 assert.match(ticket,/grid-cols-2[^>]*data-order-tiles/);
 assert.match(ticket,/番茄土豆炖牛腩/);
 assert.match(ticket,/data-order-first-text[^>]*class="[^"]*full-name/);
 assert.doesNotMatch(ticket.match(/data-order-first-text[^>]*>/)[0],/truncate|text-ellipsis|line-clamp/);
 a.run("openOrderCook('step');selectOrderStep(orderSteps(orderSequence()).findIndex(a=>a.isLast))");
 const serving=a.element('focus-cook-overlay').innerHTML.match(/<button onclick="finishOrderDish[\s\S]*?<\/button>/)[0];assert.doesNotMatch(serving,/truncate|text-ellipsis|line-clamp|overflow-hidden|whitespace-nowrap/);
 for(const match of ticket.matchAll(/<[^>]+(?:data-order-first-text|data-full-name)[^>]*>/g))assert.doesNotMatch(match[0],/truncate|text-ellipsis|line-clamp/);
 // Each original clipping site is checked, including views outside the ticket.
 for(const expression of ['item.name[state.lang]','p.title[state.lang]','d.name[state.lang]',"assetImage(r, 'dish')} ${r.title[state.lang]",'orderName(seq,d.recipeId)']){
  const lines=html.split('\n').filter(line=>line.includes(expression)&&line.includes('class='));
  assert.ok(lines.length,expression);for(const line of lines)assert.doesNotMatch(line,/truncate|text-ellipsis|line-clamp/,expression);
 }
 const name='新鲜有机甜玉米粒';
 a.run(`state.fridge=[{id:'food',name:{zh:'${name}',en:'Organic Sweet Corn Kernels'},qty:{metric:'1',imperial:'1'},zone:'fridge',days:4,level:4}];state.polaroids=[{title:{zh:'番茄土豆炖牛腩',en:'Braised Beef Brisket with Tomato and Potato'},note:'',emoji:'🍲',rot:'',day:'Fri'}];state.diners=[{id:'person',name:{zh:'名字很长的家庭成员',en:'Alexandra Montgomery'},role:{zh:'均衡',en:'Balanced'},favorites:[],emoji:'👩',bg:'bg-white',active:true}];`);
 function fullName(output,name){
  const tags=[...output.matchAll(/<[^>]*class="([^"]*)"[^>]*>([^<]*)(?=<)/g)].filter(m=>m[2].includes(name));
  assert.ok(tags.length,`rendered name: ${name}`);
  for(const tag of tags)assert.doesNotMatch(tag[1],/truncate|text-ellipsis|line-clamp/);
 }
 fullName(a.run('renderToday()'),name);fullName(a.run('renderToday()'),'番茄土豆炖牛腩');fullName(a.run('buildFridgeListHtml()'),name);
 a.run("openSheet('diners')");fullName(a.element('sheet-content').innerHTML,'名字很长的家庭成员');
 a.run("openFocusCook(state.recipes[0].id,'overview')");assert.ok(a.element('focus-cook-overlay').innerHTML.includes('番茄土豆炖牛腩'));assert.match(a.element('focus-cook-overlay').innerHTML,/class="full-name text-xs font-bold/);
 assert.doesNotMatch(a.run("sequenceSummary({source:'agent',summary:'完整说明'.repeat(15)})"),/line-clamp/);
 a.run("state.todayPlan.push({id:'p3',recipe_id:state.recipes[2].id});renderBody()");assert.match(a.element('app-scroll').innerHTML,/grid-cols-3[^>]*data-order-tiles/);
});


test('grouped agent steps keep prep where it happens and cook in time order',async()=>{
 const a=await app();
 a.run(`state.todayPlan=['r1','r3'].map((id,i)=>({id:'p'+i,recipe_id:id}));
 const base=tonightSequence();
 const payload={v:1,totalMinutes:25,summary:'一起上桌',steps:[
 {dish:'p0',prep:[0],minutes:3},{dish:'p0',step:1,at:3,minutes:20,handsOff:true},
 {dish:'p0',step:2,at:23,minutes:2,handsOff:false},{dish:'p1',prep:[0],minutes:3},
 {dish:'p1',step:1,at:19,minutes:4,handsOff:false},{dish:'p1',step:2,at:23,minutes:2,handsOff:false}],
 dishes:[{dish:'p0',start:3,finish:25,canWait:true},{dish:'p1',start:19,finish:25,canWait:false}]};
 globalThis.seq=applyAgentSequence(base,payload);`);
 assert.equal(a.run('seq.source'),'agent');
 assert.deepEqual(Array.from(a.run('seq.actions.map(a=>a.atMinute)')),[3,19,23,23]);
 assert.deepEqual(Array.from(a.run('orderSteps(seq).map(a=>a.planId+":"+(a.isPrep?"prep":a.stepIndex))')),['p0:prep','p0:1','p1:prep','p1:1','p0:2','p1:2']);
 assert.deepEqual(Array.from(a.run('orderSteps(seq).filter(a=>!a.isPrep).map(a=>orderPhase(seq,a).name+orderPhase(seq,a).time)')),['开火第 3 分钟','第 19 分钟','第 23 分钟','第 23 分钟']);
});


test('home ticket never exposes rule steps while waiting or after unusable agent output',async()=>{
 const a=await app();a.run("state.todayPlan=['r4','r1','r3'].map(id=>({id:'p_'+id,recipe_id:id}))");
 const records=[null,{state:'pending',matches:true},{state:'ready',matches:false},{state:'failed',matches:false},{state:'failed',matches:true},{state:'ready',matches:true,payload:null},{state:'ready',matches:true,payload:{v:1,totalMinutes:20,summary:null,dishes:[],steps:[]}}];
 for(const lang of ['zh','en'])for(const record of records){
   a.run(`state.lang='${lang}';state.cookSequence=${JSON.stringify(record)};renderBody()`);
   const ticket=a.run('renderOrderTicket(tonightSequence())');
   const failed=record?.matches&&['failed','ready'].includes(record.state);
   assert.match(ticket,failed?/data-order-planning="failed"/:/data-order-planning="pending"/);
   assert.doesNotMatch(ticket,/data-order-step|data-order-first|data-order-serving|openOrderCook|openOrderStep|现在先做|开始跟做|DO THIS FIRST|Start cooking|默认顺序|default order|按步骤文字估排|Estimated from instructions|现在下锅|第 \d+ 分钟下锅|Start now|Start at minute|text-3xl|\d+ 分钟|\d+ min/);
   assert.match(ticket,/3 (道菜|dishes)/);assert.equal((ticket.match(/onclick="removePlan/g)||[]).length,3);
   assert.match(ticket,/openPlanPicker/);assert.match(ticket,/addMissingToShop/);
   if(failed){assert.match(ticket,lang==='zh'?/小咕噜这次没排出来。/:/Simmer could not plan this time\./);assert.match(ticket,lang==='zh'?/↻ 让小咕噜重排/:/↻ Ask Simmer to replan/);assert.match(ticket,lang==='zh'?/再试一次通常就能排出来。/:/Trying again usually works\./);assert.match(ticket,/min-h-12/);}
   else {assert.match(ticket,lang==='zh'?/小咕噜正在排今晚的顺序…/:/Simmer is planning tonight&#39;s order…|Simmer is planning tonight's order…/);assert.match(ticket,lang==='zh'?/通常要二三十秒，排好了会自动出现在这里。/:/Usually about half a minute\. It appears here automatically\./);assert.match(ticket,/animate-pulse/);}
 }
});


test('matching ready orders with missing dish or step references show retry only',async()=>{
 const a=await app();a.run("state.todayPlan=['r4','r1','r3'].map(id=>({id:'p_'+id,recipe_id:id}))");
 for(const mutation of ["state.cookSequence.payload.steps[0].prep=[999]","state.cookSequence.payload.steps[0].dish='missing-plan'","state.cookSequence.payload.steps.pop()"]){
   readyOrder(a);a.run(mutation+';renderBody()');
   const ticket=a.run('renderOrderTicket(tonightSequence())');
   assert.match(ticket,/data-order-planning="failed"/);assert.match(ticket,/data-sequence-source="failed"/);
   assert.doesNotMatch(ticket,/data-order-step|openOrderCook|默认顺序|按步骤文字估排/);
 }
});
