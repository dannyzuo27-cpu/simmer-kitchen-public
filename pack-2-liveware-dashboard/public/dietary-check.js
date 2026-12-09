/* Deterministic ingredient screening. Rules are shared with the Python reviewer. */
(function(root) {
 'use strict';
 function texts(value) {
  if(typeof value==='string')return [value];
  if(Array.isArray(value))return value.flatMap(texts);
  return value&&typeof value==='object'?Object.values(value).flatMap(texts):[];
 }
 function matches(text,term) {
  const escaped=term.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
  return /[a-z]/i.test(term)?new RegExp('(?:^|[^a-z])'+escaped+'(?:s)?(?=$|[^a-z])','i').test(text):text.includes(term);
 }
 root.checkDietary=function(recipe,diners) {
  const rules=root.dietaryRules, countDiners=diners.filter(d=>d.active===true&&texts(d.hardRestrictions).length);
  if(!rules) return {count:countDiners.length,conflicts:[],unavailable:true};
  const values=[...texts(recipe.title),...(recipe.ingredients||[]).flatMap(i=>[...texts(i.name),...texts(i.id)])];
  const hits=Object.fromEntries(Object.entries(rules.groups).map(([group,terms])=>[group,[...new Set(terms.filter(term=>values.some(v=>matches(v,term))))]]));
  const conflicts=[];
  for(const diner of countDiners){
   const restrictions=texts(diner.hardRestrictions).flatMap(x=>x.toLowerCase().split(/[;,，；、\n()（）/]+|\s+(?:and|&)\s+/i)).map(x=>x.trim()).filter(Boolean);
   const keys=Object.keys(rules.aliases).filter(k=>rules.aliases[k].some(a=>restrictions.includes(a)));
   const forbidden=new Set(keys.flatMap(k=>rules.forbidden[k]));
   if(keys.includes('kosher')&&(hits.meat.length||hits.pork.length)&&hits.dairy.length){forbidden.add('meat');forbidden.add('dairy');}
   const items=[...new Set([...forbidden].flatMap(g=>hits[g]))];
   const unknown=restrictions.filter(r=>!Object.values(rules.aliases).flat().includes(r));
   for(const restriction of unknown)if(values.some(v=>matches(v,restriction)))items.push(restriction);
   if(items.length||unknown.length)conflicts.push({name:diner.name,items,unknown:unknown.length>0});
  }
  return {count:countDiners.length,conflicts};
 };
})(globalThis);
