/* REST adapter. The approved master stylesheet and navigation SVGs are unchanged. */
'use strict';
function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
const basicSeasoning=createBasicSeasoningResolver(globalThis.basicSeasoningRules || {});
const persisted = ['kitchenName','lang','unit','nearFestival','region','festivalIndex','diners','fridge','recipes','shop','polaroids'];
persisted.push('autoDishImage');
const profileKeys = [...persisted.slice(0,6),'autoDishImage'];
let ready = false, pending = false, currentSheet = null, inputSheetOpen = false;
const clone = value => JSON.parse(JSON.stringify(value));
function validateIds(value, dataOnly = false) {
  if (Array.isArray(value)) { value.forEach(child=>validateIds(child,dataOnly)); return; }
  if (!value || typeof value !== 'object') return;
  for (const [key, child] of Object.entries(value)) {
    if (!dataOnly && key === 'id' && !/^[a-zA-Z0-9_-]+$/.test(String(child))) throw new Error('Invalid record identifier');
    validateIds(child, dataOnly || key==='ingredients' || key==='ingredients_json');
  }
}
function escapedTree(value) {
  if (typeof value === 'string') return escapeHtml(value);
  if (Array.isArray(value)) return value.map(escapedTree);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k,v]) => [k, escapedTree(v)]));
  return value;
}
// Escape at the rendering boundary; retain original text in state and API payloads.
let rendering = 0;
for (const name of ['renderHeader','renderToday','renderFridge','renderRecipes','renderShop','buildFridgeListHtml','buildFridgeNotesHtml','buildRecipeListHtml','renderFocusCook','selectOrderStep','selectOrderAction','moveOrderAction','toggleOrderPrep','applyFestivalChrome','openSheet','regenerateSequence']) {
  const original = window[name];
  window[name] = function (...args) {
    if (name === 'openSheet') { currentSheet = args; if(args[0]==='thaw')return openThaw(); }
    if (rendering) return original.apply(this,args);
    const keys = ['kitchenName','diners','fridge','recipes','shop','polaroids','notes','fridgeSearch','recipeSearch','todayPlan','orderDishes','cookSequence','orderCookSequence','viewer_user_id'];
    const originals = Object.fromEntries(keys.map(k => [k,state[k]]));
    rendering++;
    try { keys.forEach(k => state[k] = escapedTree(state[k])); return original.apply(this,args); }
    finally { Object.assign(state, originals); rendering--; }
  };
}
const originalCloseSheet = closeSheet;
closeSheet = function () { currentSheet = null; inputSheetOpen = false; originalCloseSheet(); };
async function api(path, method = 'GET', body) {
  const response = await fetch('/api/' + path, {method, credentials:'same-origin', headers: body === undefined ? {} : {'Content-Type':'application/json'}, body: body === undefined ? undefined : JSON.stringify(body)});
  const data = await response.json();
  if (data.status === 'blocked') throw new Error(state.lang === 'zh' ? '链接需要登录，请上传食谱图片或文字' : 'Link blocked. Please upload recipe text or an image.');
  if (!response.ok || data.ok === false) throw new Error(data.error || `HTTP ${response.status}`);
  validateIds(data);
  return data;
}
function snapshot() { return clone(Object.fromEntries(persisted.map(k => [k,state[k]]))); }
function refresh() { render(); if(currentSheet) openSheet(...currentSheet); }
async function hydrate(silent = false) {
  const data = await api('bootstrap');
  if(silent && syncBlocked())return false;
  const profile = data.profile || {};
  state.autoDishImage=profile.autoDishImage !== false;
  // Statistics come only from the household profile; absent or invalid values
  // must never turn the approved badge into sample activity.
  for (const key of ['zero_waste_streak_days','total_saved_amount']) {
    const value = Number(profile[key] ?? 0);
    state[key] = Number.isFinite(value) && value >= 0 ? value : 0;
  }
  state.zero_waste_streak_days = Math.floor(state.zero_waste_streak_days);
  state.currency_symbol = typeof profile.currency_symbol === 'string' ? profile.currency_symbol : '¥';
  profileKeys.forEach(k => { if (profile[k] !== undefined) state[k] = profile[k]; });
  for (const key of ['diners','fridge','recipes','shop','polaroids']) state[key] = Array.isArray(data[key]) ? data[key] : [];
  const sequenceChanged=JSON.stringify(state.cookSequence)!==JSON.stringify(data.cookSequence);
  reconcileCookSequence(data.cookSequence || null);
  state.todayPlan = Array.isArray(data.todayPlan) ? data.todayPlan : [];
  state.serverToday = data.serverToday || data.todayDate || '';
  state.todayDate = state.serverToday;
  state.recipes = FestivalClock.recipesForToday(state.recipes, state.serverToday || FestivalClock.localToday());
  // Only notes still on the fridge door arrive; expiry is decided by the shared database.
  state.notes = Array.isArray(data.notes) ? data.notes : [];
  state.viewer_user_id = data.viewer_user_id || null;
  const scroll=document.getElementById('app-scroll'),top=scroll.scrollTop;
  if(silent){renderHeader();renderBottomNav();renderBody();}else refresh();
  if(sequenceChanged&&data.cookSequence?.state==='ready'&&data.cookSequence.matches)document.querySelector?.('[data-sequence-source=ready]')?.animate?.([{opacity:.35},{opacity:1}],{duration:600});
  if(silent){
    scroll.scrollTop=top;
    if(currentSheet?.[0]==='recipe')openSheet(...currentSheet); if(currentSheet?.[0]==='thaw')openThaw();
    if(!document.getElementById('focus-cook-overlay').classList.contains('hidden'))renderFocusCook();
  }
  if(data.version)lastVersion=data.version;
  return true;
}
async function commit(before, requests, reconcile = false) {
  pending = true;
  try {
    for (const [path, method, body] of requests) await api(path,method,body);
    if (reconcile) await hydrate();
    showToast(state.lang === 'zh' ? '已保存 ✓' : 'Saved ✓');
  } catch (error) {
    Object.assign(state,before); refresh();
    showToast((state.lang === 'zh' ? '保存失败，已还原：' : 'Save failed, restored: ') + error.message);
  } finally { pending = false; }
}
function canMutate() {
  if (!ready) { showLoadNotice(); showToast(state.lang === 'zh' ? '看板还没加载出来，正在重试…' : 'Dashboard has not loaded yet. Retrying…'); void retryInitialLoad(); return false; }
  if (pending) { showToast(state.lang === 'zh' ? '正在同步，请稍候' : 'Syncing, please wait'); return false; }
  return true;
}
// Existing interactions remain synchronous and optimistic. One transaction at a time
// keeps a failed request from rolling back a later successful user edit.
function wrapMutation(name, build, reconcile = false) {
  const original = window[name];
  window[name] = function (...args) {
    if (!canMutate()) return;
    const before = snapshot();
    original.apply(this,args);
    const after = snapshot();
    const requests = build(before,after,args);
    if (requests.length) void commit(before,requests,reconcile);
  };
}
function diffCollection(key, before, after) {
  const requests=[];
  for (const item of after[key]) {
    const old = before[key].find(x => x.id === item.id);
    if (!old) requests.push([key,'POST',item]);
    else {
      const changes = Object.fromEntries(Object.entries(item).filter(([field,value]) => field !== 'id' && JSON.stringify(old[field]) !== JSON.stringify(value)));
      if (Object.keys(changes).length) requests.push([key+'/'+encodeURIComponent(item.id),'PATCH',changes]);
    }
  }
  for (const item of before[key]) if (!after[key].some(x=>x.id===item.id)) requests.push([key+'/'+encodeURIComponent(item.id),'DELETE']);
  return requests;
}
for (const name of ['saveNewDiner','saveEditDiner','deleteDiner','toggleDiner','addDinerFav','removeDinerFav']) wrapMutation(name,(a,b)=>diffCollection('diners',a,b));
for (const name of ['setItemLevel','flipZone']) wrapMutation(name,(a,b)=>diffCollection('fridge',a,b));
for (const name of ['toggleShop','removeShopItem']) wrapMutation(name,(a,b)=>diffCollection('shop',a,b));
for (const name of ['saveKitchenName','toggleLang','toggleUnit','setRegion','toggleNearFestival','cycleFestival']) wrapMutation(name,(a,b)=>profileKeys.some(k=>JSON.stringify(a[k])!==JSON.stringify(b[k])) ? [['profile','PATCH',Object.fromEntries(profileKeys.map(k=>[k,b[k]]))]] : []);
function thawNotes() { return (state.notes || []).filter(n=>n.content.startsWith('🧊 睡前把冷冻室的「')); }
function hasThawNote() { return thawNotes().length > 0; }
async function toggleThaw() {
  if (!canMutate()) return;
  const notes=thawNotes(), item=state.fridge.find(x=>x.zone==='freezer'&&x.level>0);
  if (!notes.length && !item) { showToast(state.lang==='zh'?'冷冻室暂无需要解冻的食材':'No frozen ingredients to thaw'); return; }
  const requests=notes.length ? notes.map(n=>['notes/'+encodeURIComponent(n.id),'DELETE']) : [['notes','POST',{content:`🧊 睡前把冷冻室的「${String(item.name?.zh || item.name?.en || item.canonical_key || item.id).slice(0,100)}」挪到冷藏慢解冻`,days: 1}]];
  await commit(snapshot(),requests,true);
}
// Keep toggleThaw above for pages cached during a staged deployment.
function thawContent(item){return `🧊 睡前把冷冻室的「${String(item.name?.zh||item.name?.en||item.canonical_key||item.id).slice(0,100)}」挪到冷藏慢解冻`;}
function ingredientThawNotes(item){return thawNotes().filter(n=>n.content===thawContent(item));}
function openThaw(){
 const zh=state.lang==='zh';
 inputSheet(zh?'睡前解冻':'Thaw overnight',`<p class="text-xs text-slate-600">${zh?'睡前把食材从冷冻室挪到冷藏，明早就能用。':'Move it to the fridge tonight and it is ready in the morning.'}</p><div class="divide-y divide-dashed divide-slate-300">${state.fridge.filter(f=>f.zone==='freezer'&&f.level>0).map(item=>`<div class="flex items-center gap-2 py-3"><span class="flex-1 min-w-0 text-sm font-bold">🧊 ${escapeHtml(item.name?.[state.lang]||item.name?.zh||item.name?.en||'')}</span><button onclick="toggleIngredientThaw('${item.id}')" class="${buttonClass}">${ingredientThawNotes(item).length?(zh?'✓ 已安排':'✓ Planned'):(zh?'安排':'Plan')}</button></div>`).join('')}</div><p class="text-[11px] text-slate-500">${zh?'也可以直接跟小咕噜说「睡前记得解冻虾仁」。':'Or just ask Simmer: “thaw the shrimp tonight”.'}</p>`);
 currentSheet=['thaw'];
}
async function toggleIngredientThaw(id){
 if(!canMutate())return;
 const item=state.fridge.find(f=>f.id===id&&f.zone==='freezer'&&f.level>0);if(!item)return;
 const notes=ingredientThawNotes(item),remove=notes.length>0;
 pending=true;
 try{
  if(remove){for(const n of notes)await api('notes/'+encodeURIComponent(n.id),'DELETE');}
  else await api('notes','POST',{content:thawContent(item),days:1});
  await hydrate();
  showToast(state.lang==='zh'?(remove?'已撕掉解冻便签':'已贴解冻便签 ✓'):(remove?'Thaw note removed':'Thaw note pinned ✓'));
 }catch(e){showToast(e.message);}finally{pending=false;}
}
async function toggleVote(id) {
  if (!canMutate()) return;
  await commit(snapshot(),[['recipes/'+encodeURIComponent(id)+'/vote','POST',{}]],true);
}
function dietaryStatus(card) {
  const result=checkDietary(card,state.diners),zh=state.lang==='zh';
  if(result.unavailable)return `<span class="text-amber-800">${zh?'🛡️ 忌口检查暂不可用':'🛡️ Dietary check unavailable'}</span>`;
  if(!result.count)return `<button onclick="openSheet('diners')" class="text-slate-500 cursor-pointer">${zh?'🛡️ 尚未设置家人忌口':'🛡️ No household restrictions set'}</button>`;
  if(result.conflicts.length){
    const names=result.conflicts.map(c=>c.name?.[state.lang]||c.name?.zh||c.name?.en||'').join(zh?'、':', '),items=[...new Set(result.conflicts.flatMap(c=>c.items))].join(zh?'、':', ');
    const unknown=result.conflicts.some(c=>c.unknown);
    return `<span role="alert" class="text-[#D94832] font-bold">${zh?`⚠️ 忌口冲突：${names}（${items?'含'+items:''}${unknown?' 请核对未识别忌口':''}）`:`⚠️ Dietary conflict: ${names} (${items}${unknown?' Check unrecognized restrictions':''})`}</span>`;
  }
  return `<span class="text-[#1F6F54] font-semibold">${zh?`🛡️ 已核对 ${result.count} 位家人忌口 · 放心吃`:`🛡️ Checked ${result.count} diners’ restrictions`}</span>`;
}
wrapMutation('restockShop',(a)=>[['shop/restock','POST',{ids:a.shop.filter(x=>x.done).map(x=>x.id)}]],true);
wrapMutation('finishCooking',(a)=> {
  const recipe=a.recipes.find(r=>r.id===state.activeCookRecipeId);
  return [['cook/finish','POST',cookFinishBody(recipe,a.fridge,state.todayPlan.find(p=>p.recipe_id===recipe.id)?.id)]];
},true);
// Shared settlement payload; stock is deducted once per matching inventory row.
function cookFinishBody(recipe,fridge,planId) {
 const deducted=new Map();
 for(const ingredient of recipe.ingredients||[]){const f=fridge.find(f=>f.level>0&&ingredientMatches(f,ingredient));if(f)deducted.set(f.id,{id:f.id,levels:1});}
 return {recipe_id:recipe.id,deductions:[...deducted.values()],...(planId?{plan_id:planId}:{})};
}
function openOrderCook(mode='overview') {
 const seq=tonightSequence();
 if(!seq.dishes.length){showToast(state.lang==='zh'?'请先加菜并补充可用步骤':'Add dishes with usable instructions first');return;}
 if(seq.dishes.length===1){openFocusCook(seq.dishes[0].recipeId,mode);return;}
 closeSheet();
 // IDs retain menu membership across settlement; recipe fallback survives a refresh.
 state.orderCookSequence=clone(state.cookSequence||null);
 state.orderDishes=state.todayPlan.map(p=>({planId:p.id,recipeId:p.recipe_id,recipe:clone(state.recipes.find(r=>r.id===p.recipe_id)||p.recipe||null)}));
 state.orderPrepFocus=null;
 state.cookScope='order';state.orderActionIdx=0;state.orderPrepChecked={};state.orderDone={};state.orderTimerAction=null;
 if(state.timerOn){clearInterval(state.timerRef);state.timerOn=false;}
 state.cookView=mode;
 document.getElementById('focus-cook-overlay').classList.remove('hidden');renderFocusCook();
}
async function finishOrderDish(recipeId) {
 if(state.cookScope!=='order'||state.orderDone?.[recipeId]||!canMutate())return;
 const seq=orderSequence(),dish=seq.dishes.find(d=>d.recipeId===recipeId);
 if(!dish)return;
 pending=true;
 try {
   await api('cook/finish','POST',cookFinishBody(dish.recipe,state.fridge,dish.planId));
   state.orderDone[recipeId]=true;
   if(state.timerOn){clearInterval(state.timerRef);state.timerOn=false;}
   state.orderTimerAction=null;
   const left=seq.dishes.filter(d=>!state.orderDone[d.recipeId]).length;
   if(!left){closeFocusCook();state.tab='today';}
   else renderFocusCook();
   // Settlement is committed even if the subsequent read fails: never resubmit it.
   try {await hydrate();} catch(error){showToast((state.lang==='zh'?'出锅已保存，刷新失败：':'Dish saved; refresh failed: ')+error.message);return;}
   if(left)renderFocusCook();
   showToast(left?(state.lang==='zh'?`「${dish.recipe.title.zh||dish.recipe.title.en}」已出锅，还剩 ${left} 道`:`${dish.recipe.title.en||dish.recipe.title.zh} served, ${left} dishes left`):(state.lang==='zh'?'整单完成，开饭啦 🎉':'Full order complete. Enjoy! 🎉'));
 } catch(error){showToast((state.lang==='zh'?'出锅失败：':'Could not finish dish: ')+error.message);}
 finally {pending=false;if(state.cookScope==='order'&&!document.getElementById('focus-cook-overlay').classList.contains('hidden'))renderFocusCook();}
}
// Resolve custom recipe ingredients by their normalized name as well as legacy IDs.
function ingredientMatches(stock,ingredient) {
 const basic=basicSeasoning(ingredient);
 return (basic && basicSeasoning(stock)===basic) || stock.id===ingredient.id || stock.canonical_key===ingredient.id || (ingredient.name && canonicalIngredient(stock.name?.zh || stock.name?.en || stock.canonical_key)===canonicalIngredient(ingredient.name.zh || ingredient.name.en || ingredient.id));
}
function mergeQuantityText(a,b) {
 const re=/^\s*(\d+(?:\.\d+)?)\s*(.*?)\s*$/;const x=String(a||'').match(re),y=String(b||'').match(re);
 return x&&y&&x[2].toLowerCase()===y[2].toLowerCase()?String(Number((Number(x[1])+Number(y[1])).toPrecision(12)))+y[2]:[a,b].filter(Boolean).join(' + ');
}
addMissingToShop = function (id) {
 if(!canMutate())return;
 const dishes=state.todayPlan.length ? state.todayPlan.map(p=>state.recipes.find(r=>r.id===p.recipe_id)||p.recipe).filter(Boolean) : state.recipes.filter(r=>r.id===id);
 const missing=new Map();
 for(const r of dishes)for(const item of getRecipeMatchInfo(r).missingList){
  const key=canonicalIngredient(item.name.zh || item.name.en || item.id);
  const qty=item.qty?.[state.unit] || '1份',old=missing.get(key);
  if(old){old.qty_text=mergeQuantityText(old.qty_text,qty);}else missing.set(key,{id:'s_'+crypto.randomUUID(),canonical_key:key,name:item.name,qty_count:1,qty_text:qty,done:false,emoji:ingredientEmoji(item.name, null, '🛒'),note:{zh:'今晚出单缺料',en:'Tonight’s menu'}});
 }
 if(!missing.size){showToast(state.lang==='zh'?'所需食材已配齐 ✓':'All ingredients available ✓');return;}
 const before=snapshot();void commit(before,[...missing.values()].map(item=>['shop','POST',item]),true);
};
function parseShopInput(raw) {
 let name=String(raw||'').trim(),qty_count=1,qty_text=null;
 const count=name.match(/\s*[x×]\s*(\d+)\s*$/i);
 if(count){qty_count=Number(count[1]);name=name.slice(0,count.index).trim();}
 const spec=name.match(/\s+(\d+(?:\.\d+)?\s*(?:kg|g|ml|l|oz|lb|盒|袋|份|个|颗|瓶|包|斤|克|千克))\s*$/i);
 if(spec){qty_text=spec[1];name=name.slice(0,spec.index).trim();}
 return {name,qty_count,qty_text};
}
addShopItem=function(raw,note){
 if(!canMutate())return;
 const parsed=parseShopInput(raw);if(!parsed.name)return;
 if(!Number.isInteger(parsed.qty_count)||parsed.qty_count<1||parsed.qty_count>100000){showToast('数量需为 1–100000');return;}
 const before=snapshot(),item={id:'s_'+crypto.randomUUID(),name:{zh:parsed.name,en:parsed.name},canonical_key:canonicalIngredient(parsed.name),qty_count:parsed.qty_count,qty_text:parsed.qty_text,done:false,emoji:ingredientEmoji(parsed.name, null, '🛒'),note:{zh:note||'手动加购',en:note||'Manual add'}};
 state.shop.unshift(item);refresh();showToast(state.lang==='zh'?`已加入买菜单：${parsed.name}`:`Added to shop: ${parsed.name}`);
 void commit(before,[['shop','POST',item]],true);
};
function changeShopQty(id,delta){
 if(!canMutate())return;const item=state.shop.find(x=>x.id===id);if(!item)return;
 const qty=(item.qty_count||1)+delta;if(qty<1||qty>100000)return;
 const before=snapshot();item.qty_count=qty;refresh();void commit(before,[['shop/'+id,'PATCH',{qty_count:qty}]]);
}
function openShopInput(){inputSheet(state.lang==='zh'?'手动加买菜':'Add groceries',`<label for="sheet-shop-input" class="text-xs">${state.lang==='zh'?'食材与数量':'Ingredient and quantity'}</label><input id="sheet-shop-input" class="${fieldClass}" placeholder="鸡蛋 x2 / 五花肉 500g" onkeydown="if(event.key==='Enter'){handleQuickShopInput('sheet-shop-input');closeSheet();}"><button class="${buttonClass}" onclick="handleQuickShopInput('sheet-shop-input');closeSheet();">${state.lang==='zh'?'加购':'Add'}</button>`);}
function openShopQuantity(id){
 const item=state.shop.find(x=>x.id===id);if(!item)return;
 inputSheet(state.lang==='zh'?'调整数量和规格':'Quantity and specification',`<label for="shop-qty-count" class="text-xs">${state.lang==='zh'?'数量':'Count'}</label><input id="shop-qty-count" type="number" min="1" max="100000" value="${item.qty_count||1}" class="${fieldClass}"><label for="shop-qty-text" class="text-xs">${state.lang==='zh'?'每份规格（可选）':'Size per item (optional)'}</label><input id="shop-qty-text" value="${escapeHtml(item.qty_text||'')}" class="${fieldClass}" placeholder="500g / 2盒"><button class="${buttonClass}" onclick="saveShopQuantity('${id}')">${state.lang==='zh'?'保存':'Save'}</button>`);
}
function saveShopQuantity(id){
 if(!canMutate())return;const qty_count=Number(document.getElementById('shop-qty-count').value),qty_text=document.getElementById('shop-qty-text').value.trim()||null;
 if(!Number.isInteger(qty_count)||qty_count<1||qty_count>100000){showToast('数量需为 1–100000');return;}
 const before=snapshot();closeSheet();void commit(before,[['shop/'+id,'PATCH',{qty_count,qty_text}]],true);
}
function openPlanPicker(){
 const zh=state.lang==='zh';
 inputSheet(zh?'从菜谱本加菜':'Choose from cookbook',`<div class="max-h-80 overflow-y-auto divide-y divide-dashed divide-slate-300">${state.recipes.map(r=>{const selected=state.todayPlan.some(p=>p.recipe_id===r.id);return `<div class="flex items-center gap-2 py-3"><div class="flex-1 min-w-0"><div class="text-sm font-bold">${escapeHtml(r.title?.[state.lang]||'')}</div><div class="text-xs text-slate-600">${escapeHtml(r.time||'')} · ${escapeHtml(r.category||'')}</div></div><button onclick="addPlan('${r.id}')" ${selected?'disabled':''} class="${buttonClass} disabled:opacity-50">${selected?'✓':'+ '+(zh?'加菜':'Add')}</button></div>`;}).join('')||`<p class="text-xs text-slate-600">${zh?'把菜谱发给 ClawChat 小咕噜，整理后这里就能选菜。':'Send a recipe to Simmer in ClawChat to start your cookbook.'}</p>`}</div>`);
}
async function addPlan(recipe_id){
 if(!canMutate())return;
 pending=true;let saved=false;
 try{
  await api('plan','POST',{recipe_id});saved=true;closeSheet();state.tab='today';await hydrate();
  const plan=state.todayPlan.find(p=>p.recipe_id===recipe_id);
  const tile=plan&&(document.querySelector(`[data-plan-id="${plan.id}"]`) || document.querySelector(`[onclick="removePlan('${plan.id}')"]`)?.parentElement);
  if(!tile)throw new Error(state.lang==='zh'?'未能显示新加的菜，请刷新看板':'Could not display the added dish. Please reload.');
  tile.scrollIntoView({block:'center',behavior:'instant'});
  tile.animate?.([{backgroundColor:'#FEF3C7',outline:'2px solid #D97706'},{backgroundColor:'transparent',outline:'2px solid transparent'}],{duration:1800});
  showToast(state.lang==='zh'?'已加入今晚出单 ✓':'Added to tonight’s menu ✓');
 }catch(e){
  console.error('Tonight menu update failed',e);
  showToast((saved?(state.lang==='zh'?'加菜已保存，显示失败：':'Dish saved; display failed: '):'')+e.message);
 }finally{pending=false;}
}
async function removePlan(id){if(!canMutate())return;pending=true;try{await api('plan/'+id,'DELETE');await hydrate();}catch(e){showToast(e.message);}finally{pending=false;}}
// Fridge-door sticky notes are shared with ClawChat; the server drops expired ones.
const NOTE_MAX_LEN = 160;
const NOTE_LIFETIMES = [[3, '3 天后撤下', '3 days'], [7, '1 周', '1 week'], [30, '1 个月', '1 month'], [0, '长期保留', 'Keep']];
const noteChipClass = on => `px-2.5 py-1 rounded-md font-mono-tech text-[11px] font-semibold border border-amber-300/70 press cursor-pointer ${on ? 'bg-[#1E2022] text-[#FDFBF7]' : 'bg-[#FEF3C7] text-amber-950'}`;
function openNoteComposer() {
  const zh = state.lang === 'zh';
  state.noteDays = 3;
  inputSheet(zh ? '📌 写张冰箱门便签' : '📌 Fridge door note', `<textarea id="note-input" rows="3" maxlength="${NOTE_MAX_LEN}" class="${fieldClass} resize-none" placeholder="${zh ? '贴给全家人看，比如：明晚有朋友来做客' : 'Pin it for the whole family, e.g. Friends over tomorrow'}"></textarea><div class="flex gap-1.5 flex-wrap">${NOTE_LIFETIMES.map(([days, zhLabel, enLabel]) => `<button data-note-days="${days}" onclick="chooseNoteDays(${days},this)" class="${noteChipClass(days === 3)}">${zh ? zhLabel : enLabel}</button>`).join('')}</div><button class="${buttonClass}" onclick="saveNote()">${zh ? '贴到冰箱门' : 'Pin to fridge'}</button>`);
}
function chooseNoteDays(days, button) {
  state.noteDays = days;
  for (const chip of document.querySelectorAll('[data-note-days]')) chip.className = noteChipClass(chip === button);
}
async function saveNote() {
  if (!canMutate()) return;
  const content = (document.getElementById('note-input')?.value || '').trim(), days = state.noteDays ?? 3;
  if (!content) { showToast(state.lang === 'zh' ? '先写点内容吧' : 'Write something first'); return; }
  pending = true;
  try {
    await api('notes', 'POST', days ? { content, days } : { content, pinned: true });
    closeSheet(); await hydrate();
    showToast(state.lang === 'zh' ? '便签已贴上冰箱门 ✓' : 'Note pinned to the fridge ✓');
  } catch (error) { showToast(error.message); }
  finally { pending = false; }
}
async function removeNote(id) {
  if (!canMutate()) return;
  pending = true;
  try { await api('notes/' + encodeURIComponent(id), 'DELETE'); await hydrate(); showToast(state.lang === 'zh' ? '便签已撕掉' : 'Note torn off'); }
  catch (error) { showToast(error.message); }
  finally { pending = false; }
}
function emptyFridgeCard() {
  return `<div class="relative rounded-2xl fridge-cavity p-3.5"><div class="fridge-led-glow absolute top-0 inset-x-0 h-8 pointer-events-none"></div><button onclick="openInventory()" class="relative acrylic-box rounded-xl p-5 w-full text-center cursor-pointer"><div class="text-2xl">🧊</div><div class="text-sm font-bold mt-2">${state.lang==='zh'?'冰箱准备好迎接第一份食材':'Ready for your first ingredient'}</div><div class="text-xs text-slate-500 mt-2">${state.lang==='zh'?'点此手动添加，或在 ClawChat 发小票、语音入库':'Tap to add food, or send receipts and voice notes in ClawChat'}</div></button><div class="glass-shelf h-2 mt-3 rounded-full"></div></div>`;
}
function assetImage(item, kind) {
  if(kind!=='dish') return ingredientEmoji(item.name, item.icon);
  const fallback=item.emoji && item.emoji===globalThis.starterRecipeEmojis?.[item.id]
    ? item.emoji : recipeEmoji(item.title || item.title_json, item.category, item.emoji);
  const key=String(item.asset_key || '');
  let url;
  if(/^custom:[a-zA-Z0-9_-]+\.(png|jpg|jpeg|webp)$/.test(key))url='/api/dish-images/'+key.slice(7);
  else if(/^(?:dishes\/)?[a-zA-Z0-9_-]+\.png$/.test(key))url='/assets/dishes/'+key.replace(/^dishes\//,'');
  if(!url)return fallback;
  return `<span class="inline-flex items-center justify-center relative" style="width:1.4em;height:1.4em"><img src="${url}" alt="" class="w-full h-full object-contain rounded-lg" onerror="this.hidden=true;this.nextElementSibling.hidden=false"><span hidden>${fallback}</span></span>`;
}
function toggleAutoDishImage(){
 if(!canMutate())return;
 const before=snapshot();state.autoDishImage=state.autoDishImage===false;refresh();
 void commit(before,[['profile','PATCH',{autoDishImage:state.autoDishImage}]]);
}

function inputSheet(title, body) {
  currentSheet=null; inputSheetOpen=true;
  document.getElementById('sheet-content').innerHTML=`<div class="w-10 h-1 rounded-full bg-slate-300 mx-auto mb-3.5"></div><div class="space-y-3"><div class="text-sm font-bold">${title}</div>${body}</div>`;
  document.getElementById('sheet-backdrop').classList.remove('hidden');
}
const fieldClass='w-full p-3 rounded-xl bg-[#EEF1F4] text-sm outline-none';
const buttonClass='px-3 py-2 rounded-xl bg-[#1E2022] text-white text-xs font-bold cursor-pointer';
function openImport() {
  inputSheet('🔗 菜谱链接 / Recipe URL',`<input id="recipe-url" type="url" class="${fieldClass}" placeholder="https://…"><button class="${buttonClass}" onclick="importRecipe()">导入 / Import</button>`);
}
async function importRecipe() {
  if(!canMutate())return;
  const url=document.getElementById('recipe-url').value.trim();
  try { const parsed=new URL(url); if(!['http:','https:'].includes(parsed.protocol))throw Error(); } catch {showToast('请输入有效的 HTTP / HTTPS 链接');return;}
  pending=true;
  try {
    const data=await api('recipes/import','POST',{url});
    if(data.status==='blocked' || data.blocked) {showToast('链接需要登录，请上传食谱图片或文字');return;}
    closeSheet(); await hydrate(); showToast('菜谱已导入 ✓');
  }catch(e){showToast(e.message);}finally{pending=false;}
}
function openInventory() {
 const zh=state.lang==='zh';
 inputSheet(zh?'+ 手动添加食材':'+ Add ingredient',`<label for="inventory-text" class="text-xs">${zh?'食材名称':'Ingredient name'}</label><input id="inventory-text" required class="${fieldClass}" placeholder="${zh?'例如：五花肉':'Ingredient'}"><label for="inventory-zone" class="text-xs">${zh?'存放温区':'Storage zone'}</label><select id="inventory-zone" class="${fieldClass}" onchange="document.getElementById('inventory-days').value=({fridge:3,freezer:90,pantry:180})[this.value]"><option value="fridge">${zh?'冷藏':'Fridge'} 4°C</option><option value="freezer">${zh?'冷冻':'Freezer'} -18°C</option><option value="pantry">${zh?'常温':'Pantry'} 22°C</option></select><div class="grid grid-cols-2 gap-2"><label class="text-xs">${zh?'数量':'Amount'}<input id="inventory-qty" value="1份" class="${fieldClass} mt-1"></label><label class="text-xs">${zh?'预计保质天数':'Days remaining'}<input id="inventory-days" type="number" min="0" max="3650" value="3" class="${fieldClass} mt-1"></label></div><button class="${buttonClass}" onclick="saveInventory()">${zh?'入库':'Save'}</button>`);
}
function startInventoryVoice() {
 const Recognition=window.SpeechRecognition || window.webkitSpeechRecognition;
 if(!Recognition){showToast('当前浏览器不支持语音，请输入文字');return;}
 const recognition=new Recognition(); recognition.lang=state.lang==='zh'?'zh-CN':'en-US';
 recognition.onresult=e=>{const field=document.getElementById('inventory-text');if(field)field.value=e.results[0][0].transcript;};
 recognition.onerror=()=>showToast('语音未完成，请重试或输入文字');
 try{recognition.start();}catch(e){showToast(e.message);}
}
// Fixed, bilingual aliases keep manual inventory aligned with starter recipes
// and the manifest without asking a model to invent ingredient identifiers.
function canonicalIngredient(text) {
 const aliases = [
  ['spinach', /菠菜|\bspinach\b/i],
  ['tofu', /豆腐|\btofu\b/i],
  ['chicken', /鸡腿|鸡肉|雞腿|雞肉|\bchicken\b/i],
  ['broccoli', /西兰花|西蘭花|\bbroccoli\b/i],
  ['milk', /牛奶|鲜奶|鮮奶|\bmilk\b/i],
  ['shrimp', /虾|蝦|\b(?:shrimp|prawns?)\b/i],
  ['eggs', /鸡蛋|雞蛋|\beggs?\b/i],
  ['ramen', /拉面|拉麵|泡面|泡麵|速食面|速食麵|\bramen\b|\binstant noodles?\b/i],
  ['mushroom', /香菇|花菇|蘑菇|\b(?:mushrooms?|shiitake)\b/i],
  ['pasta', /意面|意麵|意大利面|義大利麵|\b(?:pasta|spaghetti)\b/i]
 ];
 const builtin=aliases.find(([,pattern]) => pattern.test(text))?.[0];
 const key=String(text||'').normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu,'');
 return builtin || ({'西红柿':'番茄','西紅柿':'番茄','tomato':'番茄','tomatoes':'番茄','马铃薯':'土豆','馬鈴薯':'土豆','potato':'土豆','potatoes':'土豆'}[key] || key);
}
function saveInventory() {
 if(!canMutate())return;
 const text=document.getElementById('inventory-text').value.trim();if(!text){showToast(state.lang==='zh'?'请填写食材名称':'Enter an ingredient name');return;}
 const before=snapshot();
 const id='f_'+crypto.randomUUID();
 const zone=document.getElementById('inventory-zone').value||'fridge',qty=document.getElementById('inventory-qty').value.trim()||'1份';
 const days=Number(document.getElementById('inventory-days').value||({fridge:3,freezer:90,pantry:180})[zone]);
 if(!Number.isInteger(days)||days<0||days>3650){showToast('保质天数需为 0–3650');return;}
 const item={id,canonical_key:canonicalIngredient(text),name:{zh:text,en:text},qty:{metric:qty,imperial:qty},icon:ingredientEmoji(text),zone,shelf:({fridge:'mid',freezer:'freeze',pantry:'pantry'})[zone],days,level:4};
 state.fridge.unshift(item);closeSheet();refresh();void commit(before,[['fridge','POST',item]],true);
}
async function uploadReceipt(input) {
 const file=input.files[0];if(!file)return;
 if(!canMutate()){input.value='';return;}
 if(!file.type.startsWith('image/')){showToast('请选择图片');input.value='';return;}
 pending=true;showToast('正在识别小票…');
 try {
 const data_url=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file);});
 await api('fridge/scan-receipt','POST',{data_url});closeSheet();await hydrate();showToast('小票已入库 ✓');
 }catch(e){showToast(e.message);}finally{pending=false;input.value='';}
}
function openSos() {
 inputSheet('🆘 烹饪急救 / Cooking SOS',`<div class="flex gap-2">${['太咸了','糊底了','缺调料'].map(text=>`<button class="${buttonClass}" onclick="requestSos('${text}')">${text}</button>`).join('')}</div><input id="sos-text" class="${fieldClass}" placeholder="发生了什么？ / What happened?"><button class="${buttonClass}" onclick="requestSos()">求助 / Help</button><div id="sos-advice" class="text-sm whitespace-pre-wrap"></div>`);
 // The half sheet sits above the focused cooking view.
 document.getElementById('sheet-backdrop').style.zIndex='100';
}
async function requestSos(preset) {
 const problem=preset || document.getElementById('sos-text').value.trim();if(!problem)return;
 const advice=document.getElementById('sos-advice');advice.textContent='正在寻找补救办法…';
 try{const data=await api('cook/sos','POST',{recipe_id:state.activeCookRecipeId,step_index:state.focusStepIdx,problem});advice.textContent=data.advice || '';}
 catch(e){advice.textContent=e.message;}
}
let lastVersion=null, checkingVersion=false;
function syncBlocked(){return document.visibilityState!=='visible'||pending||(inputSheetOpen&&currentSheet?.[0]!=='thaw')||(currentSheet?.[0]==='diners'&&(state.addingDiner||state.editingDinerId))||state.editingKitchenName||['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName);}
async function checkVersion(){
 if(!ready){await retryInitialLoad();return;}
 if(checkingVersion||syncBlocked())return;
 checkingVersion=true;
 try{
  const data=await api('version');if(syncBlocked())return;
  if(state.serverToday===null||(lastVersion!==null&&data.version!==lastVersion)){
   const scroll=document.getElementById('app-scroll'),top=scroll.scrollTop;
   const applied=await hydrate(true);if(applied===false)return;scroll.scrollTop=top;
  }
  lastVersion=data.version;
 }catch{
  state.serverToday=null;
  state.recipes=FestivalClock.recipesForToday(state.recipes);
  if(!syncBlocked()){renderHeader();renderBody();applyFestivalChrome();}
 }finally{checkingVersion=false;}
}
setInterval(checkVersion,3000);
document.addEventListener?.('visibilitychange',()=>{if(document.visibilityState==='visible')void checkVersion();});
let initialLoad=null;
function showLoadNotice(){document.getElementById('dashboard-load-notice')?.classList.remove('hidden');}
function retryInitialLoad(){
 if(ready)return Promise.resolve();
 if(initialLoad)return initialLoad;
 initialLoad=hydrate().then(()=>{
  ready=true;
  document.getElementById('dashboard-load-notice')?.classList.add('hidden');
 }).catch(()=>showLoadNotice()).finally(()=>{initialLoad=null;});
 return initialLoad;
}
try{render();}catch{showLoadNotice();}
void retryInitialLoad();

// Snapshot original records first; selectOrderStep owns the escaped render boundary.
function openOrderStep(index) { openOrderCook('step');if(state.cookScope==='order')selectOrderStep(index); }

// Preserve the open order's recipe snapshot and align focus by plan + original step.
function reconcileCookSequence(record) {
 const open=state.cookScope==='order'&&Array.isArray(state.orderDishes);
 let current=null;
 if(open){const old=orderSteps(orderSequence());current=Number.isInteger(state.orderPrepFocus)?old[state.orderPrepFocus]:old.find(a=>!a.isPrep&&a.actionIndex===state.orderActionIdx);}
 state.cookSequence=record;
 if(!open||record?.state!=='ready'||!record.matches)return;
 const ids=state.orderDishes.map(d=>d.planId).sort();
 if(JSON.stringify(record.payload?.dishes?.map(d=>d.dish).sort())!==JSON.stringify(ids))return;
 state.orderCookSequence=clone(record);
 const steps=orderSteps(orderSequence()),index=steps.findIndex(a=>a.planId===current?.planId&&!!a.isPrep===!!current?.isPrep&&(a.isPrep?JSON.stringify(a.stepIndexes)===JSON.stringify(current.stepIndexes):a.stepIndex===current.stepIndex));
 const target=steps[index<0?0:index];state.orderPrepFocus=target?.isPrep?(index<0?0:index):null;
 state.orderActionIdx=target?.actionIndex??0;
}
async function regenerateSequence() {
 // A second click while the request is pending is silent, as is successful sync.
 if(!ready||pending)return;
 pending=true;
 try{await api('sequence/regenerate','POST',{});await hydrate();}
 catch(error){showToast(state.lang==='zh'?'重排失败，请稍后重试。':'Could not replan. Please try again.');}
 finally{pending=false;}
}
