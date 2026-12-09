"""Opt-in staging integration test. Mutates an initially empty staging database.
Run only against authorized staging; leaves inventory and a meal log for cleanup.
"""
from pathlib import Path
from playwright.sync_api import sync_playwright
import json, os
root=Path(__file__).resolve().parents[2]
base=os.environ.get('SIMMER_TEST_BASE_URL','http://127.0.0.1:18787').rstrip('/')
identity=os.environ.get('SIMMER_TEST_IDENTITY','stage-browser-test')
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True,executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',args=['--no-sandbox'])
 context=browser.new_context(viewport={'width':430,'height':932},extra_http_headers={'x-clawchat-user-id':identity},device_scale_factor=1)
 page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto(base+'/',wait_until='networkidle');page.wait_for_function('ready === true')
 baseline=page.request.get(base+'/api/bootstrap').json()
 assert len(baseline['recipes'])==12
 assert baseline['fridge']==[]
 page.screenshot(path=str(root/'ops/evidence/live-empty-today.png'))
 page.evaluate("switchTab('fridge')");page.screenshot(path=str(root/'ops/evidence/live-empty-fridge.png'))
 assert page.locator('.fridge-cavity').inner_text().find('第一份食材')>=0
 page.evaluate("openInventory()");page.locator('#inventory-text').fill('西兰花');page.evaluate('saveInventory()');page.wait_for_function('pending === false')
 after=page.request.get(base+'/api/bootstrap').json();assert len(after['fridge'])==1,after
 page.evaluate("switchTab('fridge')");page.screenshot(path=str(root/'ops/evidence/live-populated-fridge.png'))
 page.evaluate("addShopItem('鸡蛋')");page.wait_for_function('pending === false')
 page.evaluate('toggleShop(state.shop[0].id)');page.wait_for_function('pending === false')
 page.evaluate('restockShop()');page.wait_for_function('pending === false')
 after=page.request.get(base+'/api/bootstrap').json();assert len(after['fridge'])==2;assert after['shop']==[]
 page.evaluate("openFocusCook('r1','step')");page.get_by_role('button',name='🆘 急救').click();page.get_by_role('button',name='太咸了',exact=True).click();page.wait_for_function("document.getElementById('sos-advice').textContent.includes('关火')")
 page.screenshot(path=str(root/'ops/evidence/live-sos.png'));page.evaluate('closeSheet();finishCooking()');page.wait_for_function('pending === false')
 after=page.request.get(base+'/api/bootstrap').json();assert len(after['polaroids'])==1
 for tab in ['today','fridge','recipes','shop']:page.evaluate('(t)=>switchTab(t)',tab)
 page.evaluate("switchTab('today')");page.screenshot(path=str(root/'ops/evidence/live-populated-today.png'))
 assert not errors,errors
 report={'ok':True,'initial_recipes':len(baseline['recipes']),'initial_fridge':0,'final_fridge':len(after['fridge']),'final_shop':len(after['shop']),'final_meals':len(after['polaroids']),'page_errors':errors,'checks':['empty bootstrap','all tabs','inventory POST persistence','shop POST/PATCH','shop restock','SOS preset/advice','cook finish meal log'],'tailwind_loaded':page.evaluate("getComputedStyle(document.getElementById('bottom-nav')).display === 'flex'")}
 (root/'ops/evidence/live-browser-report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False));print(json.dumps(report,ensure_ascii=False));browser.close()
