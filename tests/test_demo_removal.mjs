import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const publicDir='pack-2-liveware-dashboard/public/';
test('dietary checker detects bilingual hard restrictions, active diners and meat/dairy',()=>{
 const ctx={};vm.createContext(ctx);
 ctx.dietaryRules=JSON.parse(readFileSync('pack-1-agent-orchestration/schema/dietary-rules.json','utf8'));
 vm.runInContext(readFileSync(publicDir+'dietary-check.js','utf8'),ctx);
 const check=(name,restriction,active=true)=>ctx.checkDietary({title:{zh:name},ingredients:[]},[{active,name:{zh:'家人'},hardRestrictions:[restriction]}]);
 for(const [name,restriction] of [['五花肉','halal'],['虾仁','seafood_allergy'],['Shrimp','shellfish_allergy'],['Beef with milk','kosher'],['鸡蛋','vegan'],['牛肉','vegetarian'],['面粉','gluten_free'],['花生','nut_allergy'],['奶油','dairy_allergy'],['Eggs','egg_allergy'],['猪肉','清真'],['Spaghetti','gluten_free'],['Buttermilk','dairy_allergy'],['Cod','seafood_allergy'],['Sesame tofu','halal; sesame allergy']])assert.equal(check(name,restriction).conflicts.length,1,name);
 assert.equal(check('豆腐','vegan').conflicts.length,0);
 assert.equal(check('鸡蛋','vegetarian').conflicts.length,0);
 assert.equal(check('五花肉','halal',false).count,0);
 assert.equal(check('nutmeg with eggplant','nut_allergy').conflicts.length,0);
});
test('production template uses real votes, dietary status, note state and truthful empty states',()=>{
 const html=readFileSync(publicDir+'index.html','utf8'),wiring=readFileSync(publicDir+'app-wiring.js','utf8');
 assert.doesNotMatch(html,/state\.myVoted|150 kcal|state\.thawChecked/);
 assert.match(html,/dietaryStatus\(card\)/);assert.match(html,/toggleVote\('/);
 assert.match(html,/Finish your first dish to log a warm meal memory/);
 assert.match(wiring,/days: 1/);assert.match(wiring,/recipes\/.*\/vote/);
});
