import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import resolver from '../pack-2-liveware-dashboard/public/ingredient-emoji.js';
const rules=JSON.parse(readFileSync(new URL('../pack-1-agent-orchestration/schema/ingredient-emojis.json',import.meta.url)));
const resolve=resolver.createIngredientEmojiResolver(rules);
test('all bilingual aliases agree across Python and JavaScript',()=>{
 const cases=rules.flatMap(rule=>rule.aliases.map(alias=>[alias,rule.emoji]));
 for(const [name,emoji] of cases)assert.equal(resolve({zh:name,en:name},'🛒'),emoji,name);
 const py=spawnSync('python3',['-c',`import importlib.util,json,sys
spec=importlib.util.spec_from_file_location('db','pack-1-agent-orchestration/tools/kitchen_db.py')
db=importlib.util.module_from_spec(spec);spec.loader.exec_module(db)
print(json.dumps([db.ingredient_emoji(n,'🛒') for n in json.load(sys.stdin)]))`],{input:JSON.stringify(cases.map(x=>x[0])),encoding:'utf8'});
 assert.equal(py.status,0,py.stderr);assert.deepEqual(JSON.parse(py.stdout),cases.map(x=>x[1]));
});
test('matching boundaries, normalization, plurals and explicit icons',()=>{
 for(const [name,expected] of [['GREEN_APPLES','🍏'],['五 花 肉！','🥓'],['green peppers','🫑'],['peaches','🍑'],['nutmeg','🛒'],['eggplant','🍆'],['paper towels','🧻'],['tomatoes','🍅']])assert.equal(resolve(name,null,'🛒'),expected,name);
 assert.equal(resolve('青椒','✨'),'✨');assert.equal(resolve('unknown',null,'🛒'),'🛒');
 assert.equal(resolve({zh:'未知',en:'Chicken breast'},'🥬'),'🍗');
});

test('longest aliases beat short substrings regardless of rule order',()=>{
 for(const [name,emoji] of [['小米辣','🌶️'],['青瓜','🥒'],['玉米','🌽'],['糯米','🍚'],['冬瓜','🥬'],['南瓜','🎃'],['西瓜','🍉'],['蛋糕','🍰'],['鸡蛋','🥚'],['二荆条','🌶️'],['尖椒','🌶️']]) {
  assert.equal(resolve(name),emoji,name);
  assert.equal(resolver.createIngredientEmojiResolver([...rules].reverse())(name),emoji,name);
 }
});
