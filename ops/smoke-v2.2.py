#!/usr/bin/env python3
"""Run in the isolated staging profile, before cold-start sanitization."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import urllib.error
import urllib.request

ROOT = Path('/opt/data/workspace/simmer')
os.environ['KITCHEN_AGENT_HOME'] = '/opt/data/.kitchen-agent'
checks = []

def api(route, auth=True):
    request = urllib.request.Request('http://127.0.0.1:8787'+route,
        headers={'x-clawchat-user-id': 'staging-v22-smoke'} if auth else {})
    try:
        with urllib.request.urlopen(request, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

def data(route):
    status, raw = api(route)
    assert status == 200, (route, status)
    return json.loads(raw)

def cli(entity, action, payload):
    r = subprocess.run(['python3', str(ROOT/'pack-1-agent-orchestration/tools/kitchen_db.py'),
                        entity, action, json.dumps(payload, ensure_ascii=False)],
                       check=True, capture_output=True, text=True)
    result = json.loads(r.stdout)
    assert result['ok'], result
    return result

status, raw = api('/api/health', False)
assert status == 200 and json.loads(raw)['ok']
checks.append({'check': 'health', 'status': status})
assert api('/api/bootstrap', False)[0] == 401
boot = data('/api/bootstrap')
assert len(boot['recipes']) == 12 and boot['profile']['autoDishImage'] is True
checks.append({'check': 'bootstrap', 'recipes': [r['title']['zh'] for r in boot['recipes']],
               'autoDishImage': True, 'anonymous_status': 401})
before = data('/api/version')['version']
for name, zone, qty in [('西红柿','fridge','500g'), ('番茄','fridge','300g'),
                         ('番茄','freezer','200g'), ('青椒','fridge','200g'),
                         ('五花肉','fridge','500g'), ('牛腩','fridge','500g'),
                         ('鸡蛋','fridge','6个')]:
    cli('fridge','add',{'name_json':{'zh':name},'zone':zone,
                      'qty_json':{'metric':qty,'imperial':qty},'days_left':3})
boot = data('/api/bootstrap')
tomatoes = [x for x in boot['fridge'] if x['name'].get('zh')=='番茄']
assert len(tomatoes)==2
assert next(x for x in tomatoes if x['zone']=='fridge')['qty']['metric']=='800g'
expected = {'青椒':'🫑','五花肉':'🥓','牛腩':'🥩','鸡蛋':'🥚'}
for name, icon in expected.items():
    assert next(x for x in boot['fridge'] if x['name'].get('zh')==name)['icon']==icon
assert all(x['icon']=='🍅' for x in tomatoes)
assert data('/api/version')['version'] != before
checks.append({'check':'CLI writes reflected in API, same-zone merge, cross-zone isolation, exact emoji and version change',
               'fridge_rows':len(boot['fridge']),'merged_tomato':'800g','emoji':expected})
for recipe in ['r1','r3','d1']:
    cli('meal','plan',{'recipe_id':recipe,'note':'staging smoke only'})
cli('meal','plan',{'recipe_id':'r1','note':'dedup smoke'})
boot = data('/api/bootstrap')
assert {x['recipe_id'] for x in boot['todayPlan']}=={'r1','r3','d1'}
assert len(boot['todayPlan'])==3
recipe = next(x for x in boot['recipes'] if x['id']=='r1')
assert recipe['matchInfo']['missingList']==[], recipe['matchInfo']
checks.append({'check':'three planned meals, dedup and basic seasoning matching','todayPlan':len(boot['todayPlan']),
               'r1_missing':recipe['matchInfo']['missingList'],'r1_have':recipe['matchInfo']['haveList']})
image = cli('recipe','save-image',{'id':'r1','path':str(ROOT/'pack-2-liveware-dashboard/public/assets/dishes/roast_chicken.png')})
status, raw = api(image['url'])
assert status==200 and hashlib.sha256(raw).hexdigest()==hashlib.sha256((ROOT/'pack-2-liveware-dashboard/public/assets/dishes/roast_chicken.png').read_bytes()).hexdigest()
assert api(image['url'],False)[0]==401
checks.append({'check':'save-image same-origin authenticated image serving','url':image['url'],
               'status':status,'bytes':len(raw),'anonymous_status':401})
print(json.dumps({'ok':True,'checks':checks},ensure_ascii=False,indent=2))
