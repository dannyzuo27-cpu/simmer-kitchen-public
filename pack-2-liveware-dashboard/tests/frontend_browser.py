from pathlib import Path
from playwright.sync_api import sync_playwright
import json
root=Path(__file__).resolve().parents[1] / 'public'
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True,executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',args=['--no-sandbox'])
 page=browser.new_page(viewport={'width':430,'height':900})
 errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 def route(req):
  url=req.request.url
  if '/api/bootstrap' in url:
   recipes=page.evaluate('state.recipes')
   req.fulfill(json={'profile':{},'recipes':recipes,'fridge':[],'diners':[],'shop':[],'polaroids':[]})
  elif '/api/' in url: req.fulfill(json={'ok':True,'advice':'先关火，少量加水。'})
  elif url.endswith('ingredient-emojis-data.js'):req.fulfill(body='globalThis.ingredientEmojiRules='+ (root.parents[1]/'pack-1-agent-orchestration/schema/ingredient-emojis.json').read_text()+';globalThis.recipeEmojiRules='+(root.parents[1]/'pack-1-agent-orchestration/schema/recipe-emojis.json').read_text()+';globalThis.starterRecipeEmojis='+json.dumps({r['id']:r['emoji'] for r in json.loads((root.parents[1]/'pack-1-agent-orchestration/schema/starter_recipes.json').read_text())})+';',content_type='application/javascript')
  elif url.endswith('ingredient-emoji.js'):req.fulfill(path=str(root/'ingredient-emoji.js'),content_type='application/javascript')
  elif url.endswith('app-wiring.js'):req.fulfill(path=str(root/'app-wiring.js'),content_type='application/javascript')
  elif url.startswith('http://127.0.0.1/'):req.fulfill(path=str(root/'index.html'),content_type='text/html')
  else:req.abort()
 page.route('**/*',route)
 page.goto('http://127.0.0.1/')
 page.wait_for_function('ready === true')
 for tab in ['today','fridge','recipes','shop']:page.evaluate('(tab)=>switchTab(tab)',tab)
 page.evaluate("openSheet('quickAdd')")
 assert page.locator('#sheet-content').inner_text().find('拍买菜小票')>=0
 page.evaluate('openInventory()');page.locator('#inventory-text').fill('<img src=x onerror=alert(1)>');page.evaluate('saveInventory()');page.wait_for_function('pending === false')
 page.evaluate("openFocusCook('r1','step')");page.get_by_role('button',name='🆘 急救').click();page.get_by_role('button',name='太咸了',exact=True).click();page.wait_for_function("document.getElementById('sos-advice').textContent.includes('先关火')")
 page.screenshot(path='/tmp/simmer-frontend-sos.png')
 assert not errors,errors
 print('Real Chromium: all tabs, quick drawer, text inventory, cooking SOS preset request/advice: PASS; no page errors')
 browser.close()
