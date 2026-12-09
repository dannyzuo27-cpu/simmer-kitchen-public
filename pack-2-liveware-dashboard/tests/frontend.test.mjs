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
 function element(id){ if(!elements.has(id))elements.set(id,{innerHTML:'',textContent:'',value:'',style:{},classList:{add(){},remove(){},contains(){return true;}},focus(){},appendChild(){},remove(){},setAttribute(){},removeAttribute(){}}); return elements.get(id); }
 const requests=[];const shop=[];
 let fail=false;
 const context={console,URL,crypto:{randomUUID:()=>String(Math.random()).slice(2)},setTimeout:()=>0,clearTimeout(){},setInterval:()=>0,clearInterval(){},document:{getElementById:element,createElement:()=>element(Math.random()),createDocumentFragment:()=>({appendChild(){}}),querySelectorAll:()=>[]},localStorage:{getItem:()=>null},fetch:async(url,options)=>{requests.push([url,options]); if(fail) return {ok:false,status:500,json:async()=>({ok:false,error:'test failure <img src=x>'})}; if(url==='/api/shop'&&options.method==='POST')shop.unshift(JSON.parse(options.body));if(url.startsWith('/api/shop/')&&options.method==='PATCH'){const item=shop.find(x=>x.id===url.split('/').at(-1));if(item)Object.assign(item,JSON.parse(options.body));} return {ok:true,json:async()=>url.endsWith('bootstrap')?{profile,diners:[],fridge:[],shop:JSON.parse(JSON.stringify(shop)),polaroids:[],recipes:vm.runInContext('state.recipes',ctx)}:{ok:true}};}};
 context.window=context;
 const ctx=vm.createContext(context);vm.runInContext(fs.readFileSync(root+'public/festival-clock.js','utf8'),ctx);vm.runInContext(source,ctx);ctx.ingredientEmojiRules=JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/ingredient-emojis.json','utf8'));ctx.starterRecipeEmojis=Object.fromEntries(JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/starter_recipes.json','utf8')).map(r=>[r.id,r.emoji]));ctx.recipeEmojiRules=JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/recipe-emojis.json','utf8'));vm.runInContext(fs.readFileSync(root+'public/ingredient-emoji.js','utf8'),ctx);ctx.basicSeasoningRules=JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/basic-seasonings.json','utf8'));vm.runInContext(fs.readFileSync(root+'public/basic-seasonings.js','utf8'),ctx);ctx.dietaryRules=JSON.parse(fs.readFileSync(root+'../pack-1-agent-orchestration/schema/dietary-rules.json','utf8'));vm.runInContext(fs.readFileSync(root+'public/dietary-check.js','utf8'),ctx);vm.runInContext(wiring,ctx);await tick();
 return {ctx,element,requests,fail:()=>{fail=true;},run:code=>vm.runInContext(code,ctx)};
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
 assert.match(a.element('app-scroll').innerHTML,/TONIGHT.S MENU/);assert.match(a.element('app-scroll').innerHTML,/removePlan\('plan1'\)/);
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
