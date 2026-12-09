import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
// Same artifact runs in a browser with no server; frozen dates catch seed countdowns and year rollover.
const code=()=>readFileSync('pack-2-liveware-dashboard/public/festival-clock.js','utf8');
function clock(){const ctx={};vm.runInNewContext(code(),ctx);return ctx.FestivalClock;}
test('real calendar dates, next occurrence and household timezone',()=>{
 const f=clock();
 for(const [id,today,date,days] of [
  ['xmas','2026-12-09','2026-12-25',16],['xmas','2026-12-25','2026-12-25',0],
  ['xmas','2026-12-26','2027-12-25',364],['cny','2026-12-09','2027-02-06',59],
  ['cny','2027-02-06','2027-02-06',0],['cny','2027-02-07','2028-01-26',353],
  ['qingming','2026-04-03','2026-04-05',2],['qingming','2028-04-01','2028-04-04',3],
  ['halloween','2026-12-09','2027-10-31',326]]){
  const got=f.nextFestival(id,today);assert.equal(got.festDate,date);assert.equal(got.daysToFest,days);
 }
 assert.equal(f.localToday('Asia/Shanghai',new Date('2026-12-24T16:30:00Z')),'2026-12-25');
 assert.equal(f.localToday('America/Los_Angeles',new Date('2026-12-24T16:30:00Z')),'2026-12-24');
 assert.equal(f.nextFestival('cny','2035-02-09'),null);
 for(const id of ['unknown','constructor','__proto__','toString']){
  assert.equal(f.nextFestival(id,'2026-12-09'),null);
  assert.equal(f.recipesForToday([{category:'festival',festId:id}],'2026-12-09')[0].daysToFest,null);
 }
});
test('offline recipes replace stale seed badges and select nearest festival first',()=>{
 const f=clock(),rows=[{id:'h',category:'festival',festId:'halloween',daysToFest:1,badge:{zh:'距万圣节 1 天'}},
  {id:'x',category:'festival',festId:'xmas',daysToFest:2,badge:{zh:'距圣诞 2 天'}}];
 const updated=f.recipesForToday(rows,'2026-12-09');
 assert.equal(updated[1].daysToFest,16);assert.match(updated[1].badge.zh,/16/);assert.match(updated[1].badge.en,/16d/);
 assert.equal(f.nearestFirst(updated)[0].id,'x');assert.equal(rows[1].daysToFest,2);
 assert.match(f.recipesForToday(rows,'2026-12-25')[1].badge.en,/Happy Christmas/);
 const unsupported=f.recipesForToday([{...rows[1],festId:'unknown'}],'2026-12-09')[0];
 assert.equal(unsupported.daysToFest,null);assert.equal(unsupported.festDate,null);assert.doesNotMatch(JSON.stringify(unsupported.badge),/2 天/);
});
