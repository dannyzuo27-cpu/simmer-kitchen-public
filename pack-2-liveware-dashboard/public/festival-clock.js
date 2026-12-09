/* Pure calendar arithmetic shared by Liveware and its offline browser fallback. */
(function (root, factory) {
  const clock = factory();
  if (typeof module === 'object' && module.exports) module.exports = clock;
  else root.FestivalClock = clock;
})(globalThis, function () {
  'use strict';
  const cny = ['2026-02-17','2027-02-06','2028-01-26','2029-02-13','2030-02-03',
    '2031-01-23','2032-02-11','2033-01-31','2034-02-19','2035-02-08'];
  const labels = {
    cny: ['🧧','春节','Chinese New Year','团圆限定'],
    qingming: ['🌿','清明','Qingming','时令限定'],
    xmas: ['🎄','圣诞','Christmas','烘焙限定'],
    halloween: ['🎃','万圣节','Halloween','派对限定']
  };
  function localToday(timeZone, now = new Date()) {
    const parts = new Intl.DateTimeFormat('en-CA', { ...(timeZone ? {timeZone} : {}),
      year:'numeric', month:'2-digit', day:'2-digit' }).formatToParts(now);
    const values = Object.fromEntries(parts.map(p => [p.type,p.value]));
    return `${values.year}-${values.month}-${values.day}`;
  }
  function nextFestival(id, today) {
    if (!Object.prototype.hasOwnProperty.call(labels,id)) return null;
    const year = Number(today.slice(0,4));
    let dates;
    if (id === 'cny') dates = cny;
    else dates = [year, year+1].map(y => {
      if (id === 'xmas') return `${y}-12-25`;
      if (id === 'halloween') return `${y}-10-31`;
      const yy = y % 100, day = Math.floor(yy*0.2422+4.81)-Math.floor(yy/4);
      return `${y}-04-${String(day).padStart(2,'0')}`;
    });
    const festDate = dates.find(d => d >= today);
    if (!festDate) return null;
    return {festDate, daysToFest:Math.round((Date.parse(festDate+'T00:00:00Z')-Date.parse(today+'T00:00:00Z'))/86400000)};
  }
  function recipesForToday(recipes, today = localToday()) {
    return recipes.map(recipe => {
      if (recipe.category !== 'festival') return recipe;
      const next = nextFestival(recipe.festId,today);
      if (!next) return {...recipe, daysToFest:null, festDate:null, badge:{zh:'节日限定',en:'Festival special'}};
      const [emoji,zh,en,suffix] = labels[recipe.festId], days = next.daysToFest;
      return {...recipe,...next,badge:{
        zh: days === 0 ? `${emoji} 今天就是${zh}${recipe.festId === 'xmas' ? '节' : ''} · ${suffix}` : `${emoji} 距${zh}还有 ${days} 天 · ${suffix}`,
        en: days === 0 ? `${emoji} Happy ${en}!` : `${emoji} ${days}d to ${en}`
      }};
    });
  }
  const nearestFirst = recipes => [...recipes].sort((a,b) => (a.daysToFest ?? Infinity)-(b.daysToFest ?? Infinity));
  return {localToday,nextFestival,recipesForToday,nearestFirst};
});
