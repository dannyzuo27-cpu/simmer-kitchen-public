(function(root){
 function createBasicSeasoningResolver(rules){
  const clean=x=>String(x||'').normalize('NFKC').toLowerCase().replace(/[\s_-]+/g,'');
  const lookup=new Map(Object.entries(rules).flatMap(([key,aliases])=>aliases.map(a=>[clean(a),key])));
  return item=>{const name=item?.name||item?.name_json||item;return (name&&typeof name==='object'?Object.values(name):[name]).map(x=>lookup.get(clean(x))).find(Boolean)||null;};
 }
 if(typeof module!=='undefined')module.exports={createBasicSeasoningResolver};
 root.createBasicSeasoningResolver=createBasicSeasoningResolver;
})(globalThis);
