"""Real browser regression for v2 controls and agent-to-dashboard synchronization."""
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.request

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

ROOT=Path(__file__).resolve().parents[1]
NODE='/opt/homebrew/opt/node@22/bin/node'

def offline_hermes(home):
    fake=Path(home)/'hermes-offline'
    (Path(home)/'hermes-mode').write_text('offline')
    fake.write_text("#!/usr/bin/env python3\nimport os,json\nfrom pathlib import Path\nassert (Path(os.environ['KITCHEN_AGENT_HOME'])/'hermes-mode').read_text()=='offline'\nprint(json.dumps({'v':0}))\n")
    fake.chmod(0o700)
    return str(fake)


READY_ORDER_JS="""()=>{
 const base=buildCookSequence(state.todayPlan.map(p=>({planId:p.id,recipe:state.recipes.find(r=>r.id===p.recipe_id)})));
 state.cookSequence={state:'ready',matches:true,payload:{v:1,totalMinutes:base.totalMinutes,summary:null,
 dishes:base.dishes.map(d=>({dish:d.planId,start:d.startAt,finish:d.finishAt,canWait:d.canWait})),
 steps:[...base.prep.map(p=>({dish:p.planId,prep:p.steps.map((_,i)=>i),minutes:p.minutes})),...base.actions.map(x=>({dish:x.planId,step:x.stepIndex,at:base.dishes.find(d=>d.planId===x.planId).startAt,minutes:x.minutes,handsOff:x.kind==='hands-off'}))]}};
 renderBody();
}"""

@unittest.skipUnless(sync_playwright, 'Playwright is required for browser verification')
class DashboardBrowserTests(unittest.TestCase):
    def test_names_wrap_without_clipping_at_mobile_widths(self):
        """Real text geometry, isolated data, optional actual instance HTML bytes."""
        with tempfile.TemporaryDirectory(prefix='simmer-names-') as home:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            env={**os.environ,'KITCHEN_AGENT_HOME':home,'PORT':str(port),'KITCHEN_HERMES':offline_hermes(home)}
            subprocess.run(['python3','pack-1-agent-orchestration/schema/seed_recipes.py'],env=env,cwd=ROOT,check=True,capture_output=True)
            server=subprocess.Popen([NODE,'pack-2-liveware-dashboard/server/liveware-server.mjs'],env=env,cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                url=f'http://127.0.0.1:{port}'
                for _ in range(200):
                    try:urllib.request.urlopen(url+'/api/health',timeout=1);break
                    except OSError:time.sleep(.05)
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(headless=True,channel='chrome')
                    failures=[]
                    for width,height in [(390,844),(430,932),(360,800)]:
                        page=browser.new_page(viewport={'width':width,'height':height},device_scale_factor=2,extra_http_headers={'x-clawchat-user-id':'names-test'})
                        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                        page.add_init_script("window.nameTestIntervals=[];const interval=window.setInterval;window.setInterval=(...args)=>{const id=interval(...args);window.nameTestIntervals.push(id);return id;}")
                        served=os.environ.get('SIMMER_ACCEPTANCE_HTML')
                        if served:page.route(url+'/',lambda route:route.fulfill(status=200,content_type='text/html',body=Path(served).read_bytes()))
                        page.goto(url,wait_until='networkidle');page.wait_for_function('ready')
                        # Prevent background hydration from replacing in-memory presentation fixtures.
                        page.evaluate('window.nameTestIntervals.forEach(clearInterval)')
                        page.route('**/api/**',lambda route:route.abort())
                        page.evaluate("""()=>{
                          const names=['可乐鸡翅','番茄土豆炖牛腩','香菇土豆红烧鸡腿','番茄土豆胡萝卜慢炖牛腩煲'];
                          state.recipes.slice(0,4).forEach((r,i)=>r.title={zh:names[i],en:'Braised Beef Brisket with Tomato and Potato'});
                          state.fridge=[{id:'names1',name:{zh:'鸡蛋',en:'Eggs'},qty:{metric:'2',imperial:'2'},zone:'fridge',shelf:'mid',days:4,level:4,icon:'🥚'}, {id:'names2',name:{zh:'新鲜有机甜玉米粒',en:'Organic Fresh Refrigerated Broccoli'},qty:{metric:'1',imperial:'1'},zone:'fridge',shelf:'mid',days:4,level:4,icon:'🥦'}];
                          state.diners=[{id:'names-diner',name:{zh:'名字很长的家庭成员',en:'Alexandra Catherine Montgomery'},role:{zh:'均衡',en:'Balanced'},emoji:'👩',bg:'bg-white',active:true,favorites:[]}];
                          state.cookSequence=null;state.todayPlan=state.recipes.slice(0,3).map(r=>({id:'p_'+r.id,recipe_id:r.id}));renderBody();
                        }""")
                        shots=Path('/tmp/zk-tools/shots/names');shots.mkdir(parents=True,exist_ok=True)
                        def check(label):
                            result=page.evaluate("""()=>{
                              const names=state.recipes.slice(0,4).map(r=>r.title[state.lang]).concat(state.fridge.map(f=>f.name[state.lang]),state.diners.map(d=>d.name[state.lang]));
                              const bad=[];let checked=0;
                              for(const el of document.querySelectorAll('#app-scroll *,#sheet-content *,#focus-cook-overlay *')){
                                if(!el.getClientRects().length||el.closest('[aria-hidden=true]'))continue;
                                const text=el.textContent.trim();
                                if(el.classList.contains('truncate')&&el.previousElementSibling?.tagName==='H3')continue; // Explicitly retained ingredient preview summary.
                                if(!names.some(n=>text.includes(n))||[...el.children].some(c=>names.some(n=>c.textContent.includes(n))))continue;
                                if(el.closest('[style*="display: none"]'))continue;
                                checked++;const cs=getComputedStyle(el),r=document.createRange();r.selectNodeContents(el);
                                const rects=[...r.getClientRects()],box=el.getBoundingClientRect();
                                if(el.scrollWidth>el.clientWidth+1||cs.textOverflow==='ellipsis'||el.scrollHeight>el.clientHeight+1||rects.some(r=>r.bottom>box.bottom+1||r.right>box.right+1))bad.push({text,classes:el.className,w:[el.scrollWidth,el.clientWidth],h:[el.scrollHeight,el.clientHeight]});
                              }
                              for(const el of document.querySelectorAll('[data-order-wait-next],[data-order-first-text],[data-order-step] button>span.full-name')){
                                const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);let node,previous=null;
                                while(node=walker.nextNode())for(let i=0;i<node.length;i++){
                                  const ch=node.data[i];if(/\\s/.test(ch))continue;
                                  const range=document.createRange();range.setStart(node,i);range.setEnd(node,i+1);const rect=range.getBoundingClientRect();
                                  if(ch==='·'&&previous&&Math.abs(rect.top-previous.top)>2)bad.push('separator starts a line');
                                  previous=rect;
                                }
                              }
                              const tiles=[...document.querySelectorAll('[data-order-tiles]>div')].map(e=>e.getBoundingClientRect());
                              for(const a of tiles)for(const b of tiles)if(Math.abs(a.top-b.top)<1&&Math.abs(a.height-b.height)>1)bad.push('unequal tiles');
                              if(document.documentElement.scrollWidth>innerWidth)bad.push('page overflow');
                              return {checked,bad};
                            }""")
                            if result['bad']:
                                failures.append({'width':width,'view':label,**result});print('name geometry failure:',json.dumps(failures[-1],ensure_ascii=False),flush=True)
                            self.assertGreater(result['checked'],0,label)
                        def shot(name,ticket=False):
                            if width!=390 and not(width==360 and name=='1-ticket-three'):return
                            name=('6-ticket-360' if width==360 else name)+'.png'
                            if ticket:
                                style=page.add_style_tag(content='body{overflow:visible!important} #phone-shell{height:auto!important;overflow:visible!important} #app-scroll{overflow:visible!important;flex:none!important} #bottom-nav{display:none!important}')
                                page.locator('.ticket-print').first.screenshot(path=str(shots/name));style.evaluate('(el)=>el.remove()')
                            else:page.screenshot(path=str(shots/name))
                        page.evaluate(READY_ORDER_JS)
                        self.assertEqual(page.evaluate('tonightSequence().source'),'agent')
                        check('three dishes');shot('1-ticket-three',True)
                        summary='先准备好所有食材再依次下锅，炖煮期间处理其他菜，按步骤完成后一起上桌。'*2
                        page.evaluate("text=>{state.cookSequence.payload.summary=text;renderBody()}",summary)
                        summary_el=page.locator('[data-sequence-summary] p')
                        self.assertEqual(summary_el.inner_text(),'💬 '+summary)
                        self.assertTrue(summary_el.evaluate("el=>el.scrollHeight<=el.clientHeight+1&&getComputedStyle(el).webkitLineClamp==='none'"))
                        page.evaluate("document.querySelector('[data-sequence-summary]').remove()")
                        if width==390:page.locator('[data-order-first]').screenshot(path=str(shots/'3-first-action.png'))
                        page.evaluate('state.todayPlan=state.todayPlan.slice(0,2)');page.evaluate(READY_ORDER_JS);check('two dishes');shot('2-ticket-two',True)
                        self.assertEqual(page.locator('[data-order-tiles]').evaluate('el=>getComputedStyle(el).gridTemplateColumns.split(" ").length'),2)
                        page.evaluate("openOrderCook('step');selectOrderStep(orderSteps(orderSequence()).findIndex(a=>a.isLast))");check('serve');shot('4-serving-button')
                        serve_button=page.locator('button[onclick^="finishOrderDish"]')
                        self.assertGreaterEqual(serve_button.bounding_box()['height'],48)
                        self.assertLessEqual(serve_button.bounding_box()['y']+serve_button.bounding_box()['height'],height)
                        page.evaluate("state.cookView='overview';renderFocusCook()");check('order overview')
                        page.evaluate("closeFocusCook();state.lang='en';renderBody()");check('English');shot('5-ticket-english',True)
                        page.evaluate("state.lang='zh';state.todayPlan=state.recipes.slice(0,4).map(r=>({id:'p_'+r.id,recipe_id:r.id}));renderBody()");check('four dishes')
                        self.assertEqual(page.locator('[data-order-tiles]').evaluate('el=>getComputedStyle(el).gridTemplateColumns.split(" ").length'),2)
                        page.evaluate("document.getElementById('app-scroll').innerHTML=renderTonightMenu()");check('tonight menu rows')
                        page.evaluate("switchTab('recipes')");check('recipes');shot('7-recipes')
                        page.evaluate("openPlanPicker()");check('recipe picker');page.evaluate('closeSheet()')
                        page.evaluate("switchTab('fridge')");check('fridge');shot('8-fridge')
                        page.evaluate("openSheet('diners')");check('diners')
                        page.evaluate("closeSheet();openFocusCook(state.recipes[0].id,'overview')");check('single cook')
                        page.evaluate("closeFocusCook();state.lang='en';openSheet('diners')");check('English diner');page.evaluate("closeSheet();switchTab('fridge')");check('English fridge')
                        self.assertEqual(errors,[]);page.close()
                    browser.close()
                    print('name geometry:',json.dumps(failures,ensure_ascii=False))
                    self.assertEqual(failures,[])
            finally:server.terminate();server.wait(timeout=10)

    def test_add_menu_visible_at_click_position(self):
        """Suggestion -> r6 -> r5 -> invalid/ready -> serve -> r2, with real HTTP."""
        with tempfile.TemporaryDirectory(prefix='simmer-add-') as home:
            h=Path(home)
            fake=h/'hermes'
            fake.write_text("""#!/usr/bin/env python3
import os,sys,json,time,sqlite3
from pathlib import Path
sys.stdin.read()
h=Path(os.environ['KITCHEN_AGENT_HOME']); marker=h/'attempt'
attempt=int(marker.read_text()) if marker.exists() else 0
marker.write_text(str(attempt+1));time.sleep(23 if attempt==0 else 21)
if attempt==0:print('{"v":0}');sys.exit()
c=sqlite3.connect(h/'kitchen.db');c.row_factory=sqlite3.Row
rows=c.execute("SELECT p.id,r.steps_json FROM planned_meals p JOIN recipes r ON r.id=p.recipe_id WHERE p.settled=0").fetchall()
p={'v':1,'totalMinutes':60,'summary':'一起上桌','steps':[],'dishes':[]}
for r in rows:
 n=len(json.loads(r['steps_json']));p['dishes'].append({'dish':r['id'],'start':0,'finish':60,'canWait':False})
 p['steps'] += [{'dish':r['id'],'step':i,'at':i,'handsOff':False} for i in range(n)]
print(json.dumps(p))
""")
            fake.chmod(0o700)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            env={**os.environ,'KITCHEN_AGENT_HOME':home,'PORT':str(port),'KITCHEN_HERMES':str(fake)}
            subprocess.run(['python3','pack-1-agent-orchestration/schema/seed_recipes.py'],env=env,cwd=ROOT,check=True,capture_output=True)
            with (h/'server.log').open('w') as log:
                server=subprocess.Popen([NODE,'pack-2-liveware-dashboard/server/liveware-server.mjs'],env=env,cwd=ROOT,stdout=log,stderr=log)
                try:
                    url=f'http://127.0.0.1:{port}'
                    for _ in range(200):
                        try:urllib.request.urlopen(url+'/api/health',timeout=1);break
                        except OSError:time.sleep(.05)
                    with sync_playwright() as pw:
                        browser=pw.chromium.launch(headless=True,channel='chrome')
                        failures=[]
                        for width,height in [(390,844),(430,932)]:
                            page=browser.new_page(viewport={'width':width,'height':height},device_scale_factor=2,extra_http_headers={'x-clawchat-user-id':'add-test'})
                            errors=[];requests=[]
                            page.on('pageerror',lambda error:errors.append(str(error)))
                            page.on('response',lambda r:requests.append({'url':r.url.split('/api/')[-1],'status':r.status}) if '/api/plan' in r.url else None)
                            served=os.environ.get('SIMMER_ACCEPTANCE_HTML')
                            if served:page.route(url+'/',lambda route:route.fulfill(status=200,content_type='text/html',body=Path(served).read_bytes()))
                            page.goto(url,wait_until='networkidle');page.wait_for_function('ready')
                            page.evaluate('async()=>{for(const p of state.todayPlan)await api("plan/"+p.id,"DELETE");for(const recipe_id of ["r4","r1","r3"]){await api("plan","POST",{recipe_id});await hydrate();const p=state.todayPlan.find(p=>p.recipe_id===recipe_id);if(p)await api("cook/finish","POST",{recipe_id,plan_id:p.id});}await hydrate();}')
                            shots=Path('/tmp/zk-tools/shots/add')/str(width);shots.mkdir(parents=True,exist_ok=True)
                            def record(label,rid=None):
                                page.screenshot(path=str(shots/(label+'.png')))
                                info=page.evaluate("""()=>({plans:state.todayPlan.map(p=>p.recipe_id),pending,lastVersion,scroll:document.getElementById('app-scroll').scrollTop,sequence:state.cookSequence?.state})""")
                                if rid:
                                    # Check actual visible geometry, not Playwright's offscreen is_visible().
                                    visible=page.evaluate("""rid=>{const p=state.todayPlan.find(p=>p.recipe_id===rid);if(!p)return false;const el=Array.from(document.querySelectorAll('button')).find(el=>el.getAttribute('onclick')===`removePlan('${p.id}')`);const b=el?.parentElement?.getBoundingClientRect();const a=document.getElementById('app-scroll').getBoundingClientRect();return !!b&&b.top>=a.top&&b.bottom<=a.bottom;}""",rid)
                                    info['visible']=visible
                                    if not visible:failures.append(label+' added dish outside viewport')
                                print('add path:',json.dumps({'viewport':width,'step':label,**info,'requests':requests,'errors':errors}))
                            record('0-empty')
                            suggestion=page.get_by_role('button',name='+ 加入今晚出单',exact=True)
                            rid=page.evaluate("document.querySelector('button[onclick^=\"addPlan(\"]').getAttribute('onclick').match(/addPlan\('([^']+)'/)[1]")
                            suggestion.click();page.wait_for_function('!pending');record('1-suggestion',rid)
                            self.assertIn(rid,page.evaluate('state.todayPlan.map(p=>p.recipe_id)'), 'Re-adding a served dish must create a visible new order')
                            page.evaluate('async()=>{for(const p of state.todayPlan)await api("plan/"+p.id,"DELETE");await hydrate();}')
                            for i,rid in enumerate(['r6','r5']):
                                page.get_by_role('button',name='+ 从菜谱本加菜',exact=True).click()
                                page.locator(f"#sheet-content button[onclick=\"addPlan('{rid}')\"]").click()
                                page.wait_for_function('!pending');record(str(i+2)+'-'+rid,rid)
                            page.wait_for_timeout(70000);record('4-after-70s','r5')
                            self.assertEqual(page.evaluate('state.cookSequence.state'),'ready', (h/'server.log').read_text())
                            for rid in ['r6','r5']:
                                page.evaluate("async rid=>{const p=state.todayPlan.find(p=>p.recipe_id===rid);await api('cook/finish','POST',{recipe_id:rid,plan_id:p.id});await hydrate();}",rid)
                            page.get_by_role('button',name='+ 从菜谱本加菜',exact=True).click()
                            page.locator("#sheet-content button[onclick=\"addPlan('r2')\"]").click();page.wait_for_function('!pending');record('5-r2','r2')
                            self.assertEqual(errors,[])
                            page.close()
                        browser.close()
                        self.assertEqual(failures,[])
                finally:
                    server.terminate();server.wait(timeout=10)

    def test_thaw_is_per_ingredient_and_only_on_fridge_page(self):
        with tempfile.TemporaryDirectory(prefix='simmer-thaw-') as home:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            env={**os.environ,'KITCHEN_AGENT_HOME':home,'PORT':str(port),'KITCHEN_HERMES':offline_hermes(home)}
            def cli(*args):
                r=subprocess.run(['python3',*args],cwd=ROOT,env=env,check=True,capture_output=True,text=True)
                return json.loads(r.stdout)
            cli('pack-1-agent-orchestration/schema/seed_recipes.py')
            for id,name in [('shrimp','冷冻虾仁'),('beef','牛腩')]:
                cli('pack-1-agent-orchestration/tools/kitchen_db.py','fridge','add',json.dumps({'id':id,'name_json':{'zh':name,'en':id},'zone':'freezer','level':4}))
            server=subprocess.Popen([NODE,'pack-2-liveware-dashboard/server/liveware-server.mjs'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                url=f'http://127.0.0.1:{port}'
                for _ in range(200):
                    try:urllib.request.urlopen(url+'/api/health',timeout=1);break
                    except OSError:time.sleep(.05)
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(headless=True,channel='chrome')
                    page=browser.new_page(viewport={'width':390,'height':844},device_scale_factor=2,extra_http_headers={'x-clawchat-user-id':'thaw-test'})
                    page.goto(url,wait_until='networkidle');page.wait_for_function('ready')
                    self.assertEqual(page.locator('button[onclick="toggleThaw();"]').count(),0)
                    shots=Path('/tmp/zk-tools/shots/thaw');shots.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(shots/'1-home.png'))
                    page.evaluate("switchTab('fridge')")
                    page.get_by_role('button',name='📌 安排解冻',exact=True).scroll_into_view_if_needed()
                    page.screenshot(path=str(shots/'2-freezer.png'))
                    page.get_by_role('button',name='📌 安排解冻',exact=True).click()
                    self.assertIn('睡前把食材从冷冻室挪到冷藏，明早就能用。',page.locator('#sheet-content').inner_text())
                    page.locator("button[onclick=\"toggleIngredientThaw('shrimp')\"]").click();page.wait_for_function('!pending')
                    self.assertEqual(page.evaluate('state.notes.length'),1)
                    self.assertEqual(page.evaluate('state.notes[0].content'),'🧊 睡前把冷冻室的「冷冻虾仁」挪到冷藏慢解冻')
                    self.assertIn('✓ 已安排',page.locator('#sheet-content').inner_text())
                    self.assertIn('也可以直接跟小咕噜说「睡前记得解冻虾仁」。',page.locator('#sheet-content').inner_text())
                    page.screenshot(path=str(shots/'3-drawer.png'))
                    page.evaluate("closeSheet();switchTab('today')")
                    self.assertIn('🧊 睡前把冷冻室的「冷冻虾仁」挪到冷藏慢解冻',page.locator('#app-scroll').inner_text())
                    page.evaluate("state.lang='en';switchTab('fridge')")
                    page.get_by_role('button',name='📌 Thaw overnight',exact=True).click()
                    self.assertIn('Move it to the fridge tonight and it is ready in the morning.',page.locator('#sheet-content').inner_text())
                    self.assertIn('✓ Planned',page.locator('#sheet-content').inner_text())
                    page.locator("button[onclick=\"toggleIngredientThaw('beef')\"]").click();page.wait_for_function('!pending')
                    page.locator("button[onclick=\"toggleIngredientThaw('shrimp')\"]").click();page.wait_for_function('!pending')
                    self.assertEqual(page.evaluate('state.notes.map(n=>n.content)'),['🧊 睡前把冷冻室的「牛腩」挪到冷藏慢解冻'])
                    page.evaluate("async()=>{closeSheet();for(const f of state.fridge)await api('fridge/'+f.id,'PATCH',{level:0});await hydrate();}")
                    self.assertEqual(page.get_by_role('button',name='📌 Thaw overnight',exact=True).count(),0)
                    browser.close()
            finally:server.terminate();server.wait(timeout=10)

    def test_unloaded_dashboard_recovers_and_script_crash_stays_visible(self):
        with tempfile.TemporaryDirectory(prefix='simmer-recovery-') as home:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
            env={**os.environ,'KITCHEN_AGENT_HOME':home,'PORT':str(port),'KITCHEN_HERMES':offline_hermes(home)}
            seeded=subprocess.run(['python3','pack-1-agent-orchestration/schema/seed_recipes.py'],cwd=ROOT,env=env,capture_output=True)
            self.assertEqual(seeded.returncode,0)
            server=subprocess.Popen([NODE,'pack-2-liveware-dashboard/server/liveware-server.mjs'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                url=f'http://127.0.0.1:{port}'
                for _ in range(200):
                    try:
                        urllib.request.urlopen(url+'/api/health',timeout=1);break
                    except OSError:time.sleep(.05)
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(headless=True,channel='chrome')
                    page=browser.new_page(extra_http_headers={'x-clawchat-user-id':'recovery-test'})
                    # Old cached code can throw before registering any of its recovery logic.
                    page.route('**/app-wiring*.js',lambda route:route.fulfill(status=200,content_type='application/javascript',body='throw new ReferenceError("dietaryStatus is not defined");'))
                    page.goto(url,wait_until='networkidle')
                    banner=page.locator('#dashboard-load-notice')
                    banner.wait_for(state='visible',timeout=9000)
                    self.assertTrue(banner.get_by_role('button',name='重新加载',exact=True).is_visible())
                    page.wait_for_timeout(1000)
                    self.assertTrue(banner.is_visible())
                    page.unroute('**/app-wiring*.js')
                    # A failed first bootstrap stays visible and mutations request recovery.
                    fail={'active':True}
                    def bootstrap(route):
                        if fail['active']:route.fulfill(status=500,content_type='application/json',body='{"ok":false,"error":"temporary failure"}')
                        else:route.continue_()
                    page.route('**/api/bootstrap',bootstrap)
                    page.reload(wait_until='networkidle')
                    banner.wait_for(state='visible',timeout=9000)
                    self.assertFalse(page.evaluate('ready'))
                    page.evaluate("switchTab('fridge');openInventory()")
                    page.locator('#inventory-text').fill('鸡蛋')
                    page.get_by_role('button',name='入库',exact=True).click()
                    self.assertNotIn('正在同步，请稍候',page.locator('#toast-slot').inner_text())
                    self.assertTrue(banner.is_visible())
                    fail['active']=False
                    page.wait_for_function('ready===true',timeout=9000)
                    banner.wait_for(state='hidden',timeout=3000)
                    page.evaluate('closeSheet()')
                    # A transient initial render error must not prevent bootstrap either.
                    page.unroute('**/api/bootstrap')
                    def render_crash(route):
                        response=route.fetch()
                        code=response.text().replace('try{render();}', 'const savedRender=render;let failRender=true;render=function(){if(failRender){failRender=false;throw new ReferenceError("initial render");}return savedRender();};try{render();}')
                        route.fulfill(response=response,body=code)
                    page.route('**/app-wiring*.js',render_crash)
                    page.reload(wait_until='networkidle')
                    page.wait_for_function('ready===true',timeout=9000)
                    banner.wait_for(state='hidden',timeout=3000)
                    browser.close()
            finally:
                server.terminate();server.wait(timeout=10)

    def test_full_order_sequence_and_per_dish_settlement(self):
        with tempfile.TemporaryDirectory(prefix='simmer-order-browser-') as home:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
            env={**os.environ,'KITCHEN_AGENT_HOME':home,'PORT':str(port),'KITCHEN_HERMES':offline_hermes(home)}
            def cli(*args):
                result=subprocess.run(['python3',*args],cwd=ROOT,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)
                return json.loads(result.stdout)
            cli('pack-1-agent-orchestration/schema/seed_recipes.py')
            cli('pack-1-agent-orchestration/tools/kitchen_db.py','fridge','add',json.dumps({'name_json':{'zh':'豆腐'},'level':4}))
            with open(Path(home)/'server.log','w') as log:
                server=subprocess.Popen([NODE,'pack-2-liveware-dashboard/server/liveware-server.mjs'],cwd=ROOT,env=env,stdout=log,stderr=log)
                try:
                    url=f'http://127.0.0.1:{port}'
                    for _ in range(100):
                        try:
                            urllib.request.urlopen(url+'/api/health',timeout=1);break
                        except OSError:time.sleep(.05)
                    with sync_playwright() as browser_api:
                        browser=browser_api.chromium.launch(headless=True,channel='chrome')
                        page=browser.new_page(viewport={'width':390,'height':844},device_scale_factor=2,extra_http_headers={'x-clawchat-user-id':'order-test'})
                        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                        page.goto(url,wait_until='networkidle');page.wait_for_function('ready===true')
                        for recipe_id in ('r4','r1','r3'):
                            page.get_by_role('button',name='+ 从菜谱本加菜',exact=True).click()
                            page.locator(f"#sheet-content button[onclick=\"addPlan('{recipe_id}')\"]").click()
                            page.wait_for_function('!pending')
                        page.wait_for_function("state.cookSequence?.state==='failed'",timeout=15000)
                        # Persist a validated ready fixture in this isolated household so
                        # normal polling and settlement exercise the real snapshot path.
                        page.evaluate(READY_ORDER_JS)
                        result=subprocess.run(['python3','pack-1-agent-orchestration/tools/kitchen_db.py','sequence','set','-'],input=json.dumps({'payload':page.evaluate('state.cookSequence.payload')}),env=env,cwd=ROOT,capture_output=True,text=True)
                        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                        page.evaluate('hydrate()');page.wait_for_function("tonightSequence().source==='agent'")
                        first_text=page.locator('[data-order-first-text]')
                        self.assertIn('青椒炒肉丝 · 切丝腌肉',first_text.inner_text().replace('\u00a0',' '))
                        self.assertTrue(first_text.evaluate('(el)=>el.scrollWidth<=el.clientWidth+1 && el.scrollHeight<=el.clientHeight+1 && getComputedStyle(el).textOverflow!=="ellipsis"'))
                        text=page.locator('.thermal-ticket').inner_text()
                        self.assertIn('今晚整单',text);self.assertIn('18 分钟',text)
                        self.assertIn('备菜 · 开火前',text);self.assertIn('现在先做',text)
                        self.assertEqual(page.evaluate('tonightSequence().dishes.map(d=>d.recipeId)'),['r4','r3','r1'])
                        self.assertEqual(page.evaluate('tonightSequence().prep.map(d=>d.recipeId)'),['r3','r4','r1'])
                        self.assertEqual(page.locator('script[src]').evaluate_all('(ns)=>ns.filter(n=>!n.src.startsWith("https:")).length'),8)
                        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),390)
                        artifacts=Path('/tmp/zk-tools/shots/after2');artifacts.mkdir(parents=True,exist_ok=True)
                        page.wait_for_timeout(2400)
                        page.locator('.ticket-print').first.evaluate('(el)=>el.scrollIntoView({block:"start"})')
                        page.screenshot(path=str(artifacts/'1-home-first-screen.png'))
                        # Expand only clipping ancestors during the element capture, preserving ticket width.
                        capture_style=page.add_style_tag(content='body{overflow:visible!important} #phone-shell{height:auto!important;overflow:visible!important} #app-scroll{overflow:visible!important;flex:none!important} #bottom-nav{display:none!important}')
                        page.locator('.ticket-print').first.screenshot(path=str(artifacts/'2-whole-ticket.png'))
                        capture_style.evaluate('(el)=>el.remove()')
                        page.evaluate("document.getElementById('phone-shell').scrollTop=0")
                        page.locator('button[onclick="openOrderStep(0)"]').first.click()
                        overlay=page.locator('#focus-cook-overlay')
                        self.assertIn('第 1 步 / 共 9 步',overlay.inner_text())
                        self.assertEqual(page.evaluate('state.activeCookRecipeId'),'r3')
                        self.assertGreaterEqual(overlay.locator('button[onclick="closeFocusCook()"]').bounding_box()['y'],0)
                        page.screenshot(path=str(artifacts/'5-step-normal.png'))
                        page.locator('button[onclick="closeFocusCook()"]').click()
                        page.locator('[data-order-step="4"] button[onclick="openOrderStep(3)"]').click()
                        self.assertIn('第 4 步 / 共 9 步',overlay.inner_text())
                        page.screenshot(path=str(artifacts/'5-step-normal.png'))
                        page.locator('button[onclick="closeFocusCook()"]').click()
                        page.evaluate("state.lang='en';renderBody()")
                        self.assertIn('DO THIS FIRST',page.locator('.ticket-print').first.inner_text())
                        page.evaluate("state.lang='zh';renderBody()")
                        page.get_by_role('button',name='🔥 开始跟做',exact=True).click()
                        self.assertTrue(overlay.is_visible())
                        page.screenshot(path=str(artifacts/'3-overview-top.png'))
                        overlay.locator('[data-order-serving]').evaluate('(el)=>el.scrollIntoView({block:"end"})')
                        page.screenshot(path=str(artifacts/'4-overview-bottom.png'))
                        page.evaluate("state.lang='en';renderFocusCook()")
                        self.assertIn('Prep before cooking',overlay.inner_text())
                        page.evaluate("state.lang='zh';renderFocusCook()")
                        before=page.evaluate("state.fridge.find(f=>f.name.zh==='豆腐').level")
                        # Follow the actual action map to the last action, then use the visible finish control.
                        page.locator('[data-order-step="5"] button[onclick="selectOrderStep(4)"]').click()
                        self.assertEqual(page.evaluate('state.activeCookRecipeId'),'r4')
                        self.assertIn('05:00',overlay.inner_text())
                        page.wait_for_timeout(250)
                        serve=overlay.locator('button[onclick="finishOrderDish(\'r4\')"]')
                        self.assertEqual(serve.inner_text().replace('\u00a0',' '),'📸 家常红烧豆腐 · 出锅')
                        self.assertGreaterEqual(serve.bounding_box()['height'],48)
                        self.assertTrue(serve.locator('span').evaluate('(el)=>el.scrollWidth<=el.clientWidth+1 && el.scrollHeight<=el.clientHeight+1 && getComputedStyle(el).textOverflow!=="ellipsis"'))
                        page.screenshot(path=str(artifacts/'6-step-wait.png'))
                        self.assertGreaterEqual(overlay.locator('button[onclick="closeFocusCook()"]').bounding_box()['y'],0)
                        page.locator('button[onclick="finishOrderDish(\'r4\')"]').click();page.wait_for_function('!pending')
                        self.assertTrue(overlay.is_visible())
                        self.assertEqual(page.evaluate("state.fridge.find(f=>f.name.zh==='豆腐').level"),before-1)
                        self.assertEqual(page.evaluate('state.todayPlan.map(p=>p.recipe_id)'),['r1','r3'])
                        self.assertEqual(page.evaluate('orderSequence().dishes.length'),3)
                        self.assertIn('已出锅 1/3',overlay.inner_text())
                        page.wait_for_timeout(2400)
                        page.screenshot(path=str(artifacts/'7-after-serving-one.png'))
                        # Silent bootstrap preserves the action and prep checks after settlement.
                        page.evaluate("state.orderPrepChecked['r3:0']=true;hydrate(true)")
                        page.wait_for_function("state.orderPrepChecked['r3:0']===true")
                        for idx,recipe_id in ((3,'r3'),(5,'r1')):
                            page.evaluate(f'selectOrderAction({idx})')
                            self.assertEqual(page.evaluate('state.activeCookRecipeId'),recipe_id)
                            page.locator(f"button[onclick=\"finishOrderDish('{recipe_id}')\"]").click();page.wait_for_function('!pending')
                        self.assertFalse(overlay.is_visible());self.assertEqual(page.evaluate('state.todayPlan.length'),0)
                        self.assertGreaterEqual(page.evaluate('state.polaroids.length'),3)
                        self.assertEqual(len(page.request.get(url+'/api/bootstrap').json()['polaroids']),3)
                        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),390)
                        self.assertEqual(errors,[])
                        browser.close()
                finally:
                    server.terminate();server.wait(timeout=10)

    def test_controls_and_live_cli_sync(self):
        with tempfile.TemporaryDirectory(prefix='simmer-browser-') as home:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
            env={**os.environ,'KITCHEN_AGENT_HOME':home,'PORT':str(port),'KITCHEN_HERMES':offline_hermes(home)}
            def cli(*args):
                result=subprocess.run(['python3',*args],cwd=ROOT,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                return json.loads(result.stdout)
            cli('pack-1-agent-orchestration/schema/seed_recipes.py')
            with open(Path(home)/'server.log','w') as log:
                server=subprocess.Popen([NODE,'pack-2-liveware-dashboard/server/liveware-server.mjs'],cwd=ROOT,env=env,stdout=log,stderr=log)
                try:
                    url=f'http://127.0.0.1:{port}'
                    for _ in range(100):
                        try:
                            urllib.request.urlopen(url+'/api/health',timeout=1);break
                        except OSError:time.sleep(.05)
                    with sync_playwright() as browser_api:
                        browser=browser_api.chromium.launch(headless=True,channel='chrome')
                        page=browser.new_page(viewport={'width':390,'height':844},device_scale_factor=1,extra_http_headers={'x-clawchat-user-id':'browser-test'})
                        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                        page.goto(url,wait_until='networkidle')
                        page.wait_for_function('ready===true')
                        import re, hashlib
                        urls=page.locator('script[src]').evaluate_all('(nodes)=>nodes.map(n=>n.getAttribute("src")).filter(s=>!s.startsWith("https:"))')
                        self.assertEqual(len(urls),8)
                        for script in urls:
                            match=re.fullmatch(r'[\w-]+\.([a-f0-9]{12})\.js',script)
                            self.assertIsNotNone(match,script)
                            response=page.request.get(url+'/'+script)
                            self.assertEqual(response.status,200)
                            self.assertEqual(hashlib.sha256(response.body()).hexdigest()[:12],match[1])
                        page.locator('button[onclick="switchTab(\'fridge\')"]').last.click()
                        for recipe_id in ('r1','r6'):
                            page.get_by_role('button',name='+ 添加',exact=True).click()
                            page.locator('#inventory-text').fill('五花肉')
                            page.locator('#inventory-zone').select_option('freezer')
                            self.assertEqual(page.locator('#inventory-days').input_value(),'90')
                            page.locator('#inventory-qty').fill('500g')
                            page.get_by_role('button',name='入库',exact=True).click()
                            page.wait_for_function('!pending')
                        self.assertEqual(page.evaluate('state.fridge.length'),1)
                        self.assertEqual(page.evaluate('state.fridge[0].qty.metric'),'1000g')
                        self.assertEqual(page.evaluate('state.fridge[0].zone'),'freezer')
                        self.assertEqual(page.evaluate('state.fridge[0].icon'),'🥓')
                        self.assertIn('🥓',page.locator('#app-scroll').inner_text())
                        page.locator('button[onclick="switchTab(\'today\')"]').last.click()
                        for recipe_id in ('r1','r6'):
                            page.get_by_role('button',name='+ 从菜谱本加菜',exact=True).click()
                            page.locator(f"button[onclick=\"addPlan('{recipe_id}')\"]").click()
                            page.wait_for_function('!pending')
                        self.assertEqual(page.evaluate('state.todayPlan.length'),2)
                        page.get_by_role('button',name='+ 整单缺料一键加购',exact=True).click()
                        page.wait_for_function('!pending')
                        self.assertEqual(page.evaluate("state.shop.find(x=>x.canonical_key==='番茄').qty_text"),'4个')
                        page.locator('button[onclick="switchTab(\'shop\')"]').last.click()
                        page.locator('#shop-manual-input').fill('鸡蛋 x2')
                        page.locator('#shop-manual-input').press('Enter');page.wait_for_function('!pending')
                        self.assertEqual(page.evaluate("state.shop.find(x=>x.canonical_key==='eggs').qty_count"),3)
                        self.assertEqual(page.evaluate("state.shop.find(x=>x.canonical_key==='eggs').emoji"),'🥚')
                        page.get_by_text('鸡蛋',exact=True).locator('../..').get_by_role('button',name='增加数量',exact=True).click();page.wait_for_function('!pending')
                        self.assertEqual(page.evaluate("state.shop.find(x=>x.canonical_key==='eggs').qty_count"),4)
                        # A real CLI write between bootstrap and the next poll must appear.
                        cli('pack-1-agent-orchestration/tools/kitchen_db.py','meal','plan',json.dumps({'recipe_id':'r3'}))
                        page.wait_for_function('state.todayPlan.length===3',timeout=8000)
                        page.locator('button[onclick="switchTab(\'fridge\')"]').last.click()
                        page.get_by_role('button',name='+ 添加',exact=True).click()
                        page.locator('#inventory-text').fill('正在输入')
                        cli('pack-1-agent-orchestration/tools/kitchen_db.py','fridge','add',json.dumps({'name_json':{'zh':'青椒'}}))
                        page.wait_for_timeout(3300)
                        self.assertEqual(page.locator('#inventory-text').input_value(),'正在输入')
                        self.assertFalse(page.evaluate("state.fridge.some(x=>x.name.zh==='青椒')"))
                        page.evaluate('closeSheet()');page.wait_for_function("state.fridge.some(x=>x.name.zh==='青椒')",timeout=8000)
                        # Silent synchronization keeps an active cooking step and timer intact.
                        page.evaluate("openFocusCook('r1','step');state.focusStepIdx=1;toggleTimer();renderFocusCook()")
                        cli('pack-1-agent-orchestration/tools/kitchen_db.py','shop','add',json.dumps({'name_json':{'zh':'牛腩'},'qty_count':2}))
                        page.wait_for_function("state.shop.some(x=>x.name.zh==='牛腩')",timeout=8000)
                        self.assertEqual(page.evaluate('state.focusStepIdx'),1)
                        self.assertTrue(page.evaluate('state.timerOn'))
                        self.assertTrue(page.locator('#focus-cook-overlay').is_visible())
                        page.evaluate('closeFocusCook()')
                        # Evidence covers legacy artwork keys and arbitrary ingredients using emojis.
                        for name in ('牛奶','西兰花','青苹果','胡萝卜','虾仁'):
                            cli('pack-1-agent-orchestration/tools/kitchen_db.py','fridge','add',json.dumps({'name_json':{'zh':name,'en':name}}))
                        for name in ('香蕉','青椒','纸巾'):
                            cli('pack-1-agent-orchestration/tools/kitchen_db.py','shop','add',json.dumps({'name_json':{'zh':name,'en':name}}))
                        page.evaluate('hydrate()');page.wait_for_function("state.shop.some(x=>x.name.zh==='纸巾')")
                        self.assertEqual(page.evaluate("state.fridge.find(x=>x.name.zh==='青椒').icon"),'🫑')
                        artifacts=ROOT/'ops/evidence/simmer-v2';artifacts.mkdir(parents=True,exist_ok=True)
                        for tab in ('today','fridge','shop'):
                            page.evaluate(f"switchTab('{tab}')")
                            if tab in ('fridge','shop'):
                                self.assertEqual(page.locator('#app-scroll img[src*="/assets/ingredients/"]').count(),0)
                                self.assertIn('🫑',page.locator('#app-scroll').inner_text())
                            if tab == 'fridge':
                                for emoji in ('🥛','🥦','🍏','🥕','🦐'):
                                    self.assertIn(emoji,page.locator('#app-scroll').inner_text())
                            if tab == 'today':
                                dishes=page.locator('#app-scroll img[src^="/assets/dishes/"]')
                                if page.evaluate('tonightSequence().dishes.length>=2'):
                                    self.assertEqual(page.locator('[data-order-tiles] > div').count(),page.evaluate('tonightSequence().dishes.length'))
                                else:
                                    self.assertGreater(dishes.count(),0)
                                for image in dishes.all():
                                    status=page.request.get(url+image.get_attribute('src')).status
                                    if status==200:
                                        self.assertTrue(image.evaluate('(img)=>img.complete && img.naturalWidth>0'))
                                    else:
                                        self.assertEqual(status,404)
                                        self.assertTrue(image.evaluate('(img)=>img.hidden && !img.nextElementSibling.hidden && !!img.nextElementSibling.textContent'))
                            page.screenshot(path=str(artifacts/f'{tab}-mobile.png'))
                            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),390)
                        page.set_viewport_size({'width':1280,'height':900})
                        page.evaluate("switchTab('today')")
                        page.screenshot(path=str(artifacts/'today-desktop.png'))
                        # Existing preset art and local custom art both load; open detail follows CLI writes.
                        page.evaluate("openSheet('recipe','r1')")
                        cli('pack-1-agent-orchestration/tools/kitchen_db.py','recipe','update',json.dumps({'id':'r1','asset_key':'dishes/roast_chicken.png'}))
                        page.wait_for_function("document.querySelector('#sheet-content img[src=\"/assets/dishes/roast_chicken.png\"]')?.naturalWidth>0",timeout=8000)
                        result=cli('pack-1-agent-orchestration/tools/kitchen_db.py','recipe','save-image','r1',str(ROOT/'pack-2-liveware-dashboard/public/assets/dishes/roast_chicken.png'))
                        self.assertEqual(result['url'],'/api/dish-images/r1.png')
                        page.wait_for_function("document.querySelector('#sheet-content img[src=\"/api/dish-images/r1.png\"]')?.naturalWidth>0",timeout=8000)
                        cli('pack-1-agent-orchestration/tools/kitchen_db.py','recipe','update',json.dumps({'id':'r1','asset_key':'custom:absent.png'}))
                        page.wait_for_function("(()=>{const img=document.querySelector('#sheet-content img[src=\"/api/dish-images/absent.png\"]');return img?.hidden && !img.nextElementSibling.hidden && img.nextElementSibling.textContent==='🍅';})()",timeout=8000)
                        # Accessible settings toggle, actual PATCH persistence, both responsive widths.
                        page.set_viewport_size({'width':390,'height':844})
                        page.evaluate("openSheet('settings')")
                        switch=page.get_by_role('switch',name='AI 自动生成新菜品图')
                        self.assertTrue(switch.is_checked())
                        page.screenshot(path=str(artifacts/'settings-mobile.png'))
                        switch.uncheck();page.wait_for_function('!pending')
                        self.assertFalse(page.request.get(url+'/api/bootstrap').json()['profile']['autoDishImage'])
                        page.reload(wait_until='networkidle');page.wait_for_function('ready===true')
                        page.evaluate("openSheet('settings')")
                        self.assertFalse(page.get_by_role('switch').is_checked())
                        page.evaluate('toggleLang()');page.wait_for_function('!pending')
                        self.assertIn('Uses free CSP for text-only recipes (~$0.04/img), toggle off anytime',page.locator('#sheet-content').inner_text())
                        page.set_viewport_size({'width':1280,'height':900})
                        page.screenshot(path=str(artifacts/'settings-desktop.png'))
                        page.evaluate("toggleLang();closeSheet();switchTab('fridge')")
                        page.wait_for_function('!pending')
                        page.set_viewport_size({'width':390,'height':844})
                        page.get_by_role('button',name='+ 写一张',exact=True).click()
                        page.locator('#note-input').fill('明晚朋友来做客')
                        page.get_by_role('button',name='贴到冰箱门',exact=True).click()
                        page.wait_for_function('!pending')
                        self.assertTrue(page.get_by_text('明晚朋友来做客',exact=True).is_visible())
                        note=cli('pack-1-agent-orchestration/tools/kitchen_db.py','note','add',json.dumps({'content':'周五加班不回家吃'}))['data']
                        page.wait_for_function("state.notes.some(x=>x.content==='周五加班不回家吃')",timeout=8000)
                        page.screenshot(path=str(artifacts/'fridge-notes-mobile.png'))
                        page.evaluate("switchTab('today')")
                        self.assertTrue(page.get_by_text('周五加班不回家吃',exact=True).is_visible())
                        page.screenshot(path=str(artifacts/'today-notes-mobile.png'))
                        page.locator(f"button[onclick=\"removeNote('{note['id']}')\"]").click()
                        page.wait_for_function('!pending')
                        self.assertEqual(page.get_by_text('周五加班不回家吃',exact=True).count(),0)
                        self.assertEqual(errors,[])
                        browser.close()
                finally:
                    server.terminate();server.wait(timeout=5)



    def test_grouped_agent_order_time_and_screenshots(self):
        with tempfile.TemporaryDirectory(prefix='simmer-order-time-') as home:
            h=Path(home);fake=h/'hermes'
            fake.write_text("#!/usr/bin/env python3\nimport sys,json\nprompt=sys.stdin.read()\nds=json.loads(prompt.split('数据：',1)[1].split('\\n上次的 JSON：')[0])['dishes']\na,b=ds[0]['planId'],ds[1]['planId']\np={'v':1,'totalMinutes':25,'summary':'鸡翅先炖上，番茄炒蛋最后现炒，两菜一起上桌','steps':[\n{'dish':a,'prep':[0],'minutes':3},{'dish':b,'prep':[0],'minutes':3,'note':'趁炖鸡翅的空当备料'},\n{'dish':a,'step':1,'at':3,'minutes':20,'handsOff':True},{'dish':a,'step':2,'at':23,'minutes':2,'handsOff':False},\n{'dish':b,'step':1,'at':19,'minutes':4,'handsOff':False},{'dish':b,'step':2,'at':23,'minutes':2,'handsOff':False}],\n'dishes':[{'dish':a,'start':3,'finish':25,'canWait':True},{'dish':b,'start':19,'finish':25,'canWait':False}]}\nprint(json.dumps(p,ensure_ascii=False))\n");fake.chmod(0o700)
            with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            env={**os.environ,'KITCHEN_AGENT_HOME':home,'PORT':str(port),'KITCHEN_HERMES':str(fake)}
            def cli(*args):
                r=subprocess.run(['python3','pack-1-agent-orchestration/tools/kitchen_db.py',*args],env=env,cwd=ROOT,capture_output=True,text=True)
                self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            subprocess.run(['python3','pack-1-agent-orchestration/schema/seed_recipes.py'],env=env,cwd=ROOT,check=True,capture_output=True)
            for rid,name,titles in [('r1','可乐鸡翅',['处理鸡翅','炖鸡翅','收汁']),('r3','番茄炒蛋',['切番茄打蛋','炒番茄','鸡蛋回锅'])]:
                cli('recipe','update',json.dumps({'id':rid,'title_json':{'zh':name},'emoji':'🍗' if rid=='r1' else '🍅','prep_list_json':[{'zh':titles[0]}],'anti_fail_json':{'zh':'注意火候'},'steps_json':[{'title':{'zh':t},'desc':{'zh':t}} for t in titles]},ensure_ascii=False))
            server=subprocess.Popen([NODE,'pack-2-liveware-dashboard/server/liveware-server.mjs'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                url=f'http://127.0.0.1:{port}'
                for _ in range(200):
                    try:urllib.request.urlopen(url+'/api/health',timeout=1);break
                    except OSError:time.sleep(.05)
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(headless=True,channel='chrome')
                    page=browser.new_page(viewport={'width':390,'height':844},device_scale_factor=2,extra_http_headers={'x-clawchat-user-id':'order-time-test'})
                    for rid in ['r1','r3']:self.assertEqual(page.request.post(url+'/api/plan',data={'recipe_id':rid}).status,201)
                    served=os.environ.get('SIMMER_ACCEPTANCE_HTML')
                    if served:page.route(url+'/',lambda route:route.fulfill(status=200,content_type='text/html; charset=utf-8',body=Path(served).read_bytes()))
                    page.goto(url,wait_until='networkidle');page.wait_for_function("ready && state.cookSequence?.state==='ready'",timeout=20000)
                    expected=['可乐鸡翅','番茄炒蛋','可乐鸡翅','番茄炒蛋','可乐鸡翅','番茄炒蛋']
                    for overview in [False,True]:
                        if overview:page.evaluate("openOrderCook('overview')")
                        container=page.locator('#focus-cook-overlay' if overview else '.ticket-print').first
                        rows=container.locator('[data-order-step]')
                        self.assertEqual(rows.count(),6)
                        for i,name in enumerate(expected):
                            self.assertEqual(rows.nth(i).get_attribute('data-order-step'),str(i+1));self.assertIn(name,rows.nth(i).inner_text())
                        import re
                        self.assertEqual(re.findall(r'第 (\d+) 分钟',container.locator('[data-order-checklist]').inner_text()),['3','19','23'])
                        artifacts=Path('/tmp/zk-tools/shots/order-time');artifacts.mkdir(parents=True,exist_ok=True)
                        if overview:page.screenshot(path=str(artifacts/'2-overview.png'))
                        else:
                            style=page.add_style_tag(content='body{overflow:visible!important} #phone-shell{height:auto!important;overflow:visible!important} #app-scroll{overflow:visible!important;flex:none!important} #bottom-nav{display:none!important}')
                            container.screenshot(path=str(artifacts/'1-whole-ticket.png'));style.evaluate('(el)=>el.remove()')
                    self.assertEqual(page.evaluate('orderSequence().actions.map(a=>a.atMinute)'),[3,19,23,23])
                    browser.close()
            finally:server.terminate();server.wait(timeout=10)

    def test_agent_order_transition_replan_and_screenshots(self):
        with tempfile.TemporaryDirectory(prefix='simmer-agent-browser-') as home:
            h=Path(home)
            fake=h/'hermes'
            fake.write_text('''#!/usr/bin/env python3
import sys,json,os,time
from pathlib import Path
h=Path(os.environ['KITCHEN_AGENT_HOME']);prompt=sys.stdin.read();mode=(h/'mode').read_text()
if mode=='failed':
 with (h/'failed-attempts').open('a') as f:f.write('invalid\\n')
 print('{"v":2}');sys.exit()
time.sleep(10)
dishes=json.loads(prompt.split('数据：',1)[1].split('\\n上次的 JSON：')[0])['dishes']
p={'v':1,'totalMinutes':18,'summary':'豆腐先炖，空当炒肉丝，番茄炒蛋最后下锅。','steps':[],'dishes':[]}
for d in dishes:
 p['steps'].append({'dish':d['planId'],'prep':[0],'minutes':2,'note':'先把锅具摆好'})
for d in dishes:
 p['dishes'].append({'dish':d['planId'],'start':0,'finish':18,'canWait':True})
 for s in d['steps'][1:]:p['steps'].append({'dish':d['planId'],'step':s['i'],'at':s['i']-1,'handsOff':d['title']['zh']=='家常红烧豆腐','note':'留意火候，准备装盘'})
if mode=='badref':p['steps'][0]['prep']=[999]
print(json.dumps(p,ensure_ascii=False))
''');fake.chmod(0o700);(h/'mode').write_text('ready')
            with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            env={**os.environ,'KITCHEN_AGENT_HOME':home,'PORT':str(port),'KITCHEN_HERMES':str(fake)}
            subprocess.run(['python3','pack-1-agent-orchestration/schema/seed_recipes.py'],env=env,cwd=ROOT,check=True,capture_output=True)
            server=subprocess.Popen([NODE,'pack-2-liveware-dashboard/server/liveware-server.mjs'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                url=f'http://127.0.0.1:{port}'
                for _ in range(200):
                    try:urllib.request.urlopen(url+'/api/health',timeout=1);break
                    except OSError:time.sleep(.05)
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(headless=True,channel='chrome')
                    page=browser.new_page(viewport={'width':390,'height':844},device_scale_factor=2,extra_http_headers={'x-clawchat-user-id':'agent-browser-test'})
                    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    requests=[];page.on('request',lambda r:requests.append(r.url) if r.url.endswith('/api/sequence/regenerate') else None)
                    # Observe DOM writes before any page script runs; no callable return
                    # from evaluate can accidentally invoke showToast(null).
                    page.add_init_script('''window.__toasts=[];new MutationObserver(ms=>{for(const m of ms){if(m.target.id==='toast-slot'&&m.addedNodes.length)window.__toasts.push([...m.addedNodes].map(n=>n.textContent).join(''));}}).observe(document,{subtree:true,childList:true});''')
                    # Optional acceptance input: actual instance-served HTML, against
                    # this isolated server and its fingerprinted scripts.
                    served=os.environ.get('SIMMER_ACCEPTANCE_HTML')
                    if served:
                        page.route(url+'/',lambda route:route.fulfill(status=200,content_type='text/html; charset=utf-8',body=Path(served).read_bytes()))
                    page.goto(url,wait_until='networkidle');page.wait_for_function('ready')
                    # Start the ten-second observation after navigation, so CDN or
                    # browser startup cannot consume the fake planner's sleep.
                    for recipe in ['r4','r1','r3']:
                        self.assertEqual(page.request.post(url+'/api/plan',data={'recipe_id':recipe}).status,201)
                    page.evaluate('hydrate()');page.wait_for_function('state.todayPlan.length===3')
                    artifacts=Path('/tmp/zk-tools/shots/waiting');artifacts.mkdir(parents=True,exist_ok=True)
                    def ticket_shot(name):
                        style=page.add_style_tag(content='body{overflow:visible!important} #phone-shell{height:auto!important;overflow:visible!important} #app-scroll{overflow:visible!important;flex:none!important} #bottom-nav{display:none!important}')
                        page.locator('.ticket-print').first.screenshot(path=str(artifacts/name));style.evaluate('(el)=>el.remove()')
                    self.assertIn('正在排',page.locator('.ticket-print').first.inner_text())
                    hidden_checks=[]
                    def hidden_steps():
                        ticket=page.locator('.ticket-print').first
                        self.assertEqual(ticket.locator('[data-order-step],[data-order-first],[data-order-serving]').count(),0)
                        self.assertNotIn('开始跟做',ticket.inner_text());self.assertNotIn('默认顺序',ticket.inner_text())
                        self.assertNotIn('现在下锅',ticket.inner_text());self.assertNotIn('按步骤文字估排',ticket.inner_text())
                        hidden_checks.append(ticket.locator('[data-order-step]').count())
                    self.assertEqual(page.locator('[data-order-planning="pending"]').count(),1)
                    for _ in range(10):
                        hidden_steps();page.wait_for_timeout(1000)
                    page.locator('.ticket-print').first.evaluate('(el)=>el.scrollIntoView({block:"start"})')
                    page.screenshot(path=str(artifacts/'1-waiting-first-screen.png'))
                    ticket_shot('2-waiting-whole-ticket.png')
                    page.wait_for_function("state.cookSequence?.state==='ready'",timeout=20000)
                    self.assertEqual(page.evaluate('tonightSequence().source'),'agent')
                    self.assertEqual(page.evaluate('tonightSequence().dishes.map(d=>d.recipeId)'),['r4','r1','r3'])
                    self.assertIn('豆腐先炖',page.locator('[data-sequence-summary]').inner_text());self.assertIn('先把锅具摆好',page.locator('.ticket-print').first.inner_text())
                    self.assertIn('顺序由小咕噜排的，请结合火候调整。',page.locator('.thermal-ticket').inner_text())
                    page.evaluate("state.lang='en';renderBody()")
                    self.assertIn('Arranged by Simmer; adjust to your own stove.',page.locator('.thermal-ticket').inner_text())
                    page.evaluate("state.lang='zh';renderBody()")
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),390);ticket_shot('4-ready.png')
                    page.evaluate("openOrderCook('overview')");page.screenshot(path=str(artifacts/'4-overview.png'))
                    page.evaluate('selectOrderStep(0)');self.assertIn('先把锅具摆好',page.locator('#focus-cook-overlay').inner_text());page.screenshot(path=str(artifacts/'5-step-note.png'))
                    page.evaluate('closeFocusCook()');(h/'mode').write_text('failed')
                    page.wait_for_timeout(2700);toast=page.locator('#toast-slot').inner_text()
                    page.locator('button[onclick="regenerateSequence()"]').click();page.wait_for_function('!pending')
                    self.assertEqual(len(requests),1);self.assertEqual(page.locator('#toast-slot').inner_text(),toast)
                    page.wait_for_function("state.cookSequence?.state==='failed'",timeout=15000);hidden_steps();ticket_shot('3-failed.png')
                    self.assertIn('再试一次通常就能排出来。',page.locator('[data-order-planning]').inner_text())
                    self.assertGreaterEqual(page.locator('[data-order-planning] button').bounding_box()['height'],44)
                    self.assertEqual((h/'failed-attempts').read_text().splitlines(),['invalid','invalid'])
                    (h/'mode').write_text('badref');page.locator('[data-order-planning] button').click()
                    page.wait_for_function("state.cookSequence?.state==='pending'");hidden_steps()
                    page.wait_for_function("state.cookSequence?.state==='failed'",timeout=35000);hidden_steps()
                    self.assertEqual(page.locator('[data-order-planning="failed"]').count(),1)
                    (h/'mode').write_text('ready');page.locator('[data-order-planning] button').click()
                    page.wait_for_function("state.cookSequence?.state==='pending'");hidden_steps()
                    page.wait_for_function("state.cookSequence?.state==='ready'",timeout=20000)
                    # A ready record with unusable step references must never reveal rules.
                    page.evaluate("state.cookSequence.payload.steps[0].prep=[999];renderBody()")
                    hidden_steps();self.assertEqual(page.locator('[data-order-planning="failed"]').count(),1)
                    page.evaluate('hydrate()');page.wait_for_function("tonightSequence().source==='agent'")
                    self.assertEqual(page.evaluate('window.__toasts'),[])
                    self.assertEqual(errors,[])
                    print('order acceptance:',json.dumps({'served_html':bool(served),'hidden_step_checks':hidden_checks,'ready_steps':page.locator('.ticket-print [data-order-step]').count(),'invalid_attempts':len((h/'failed-attempts').read_text().splitlines()),'bad_reference_hermes':'failed_without_steps','unusable_ready':'retry_without_steps','success_toasts':page.evaluate('window.__toasts'),'page_errors':errors,'viewport':[390,844],'scale':2}))
                    # A failed HTTP replan request gets human copy in either language,
                    # even when the service supplies a non-string error.
                    failure={'error':None}
                    page.route('**/api/sequence/regenerate',lambda route:route.fulfill(status=500,content_type='application/json',body=json.dumps({'ok':False,**failure})))
                    expected_failures=[]
                    for raw in [None,{'detail':'unavailable'},'undefined']:
                        failure['error']=raw
                        for lang,expected in [('zh','重排失败，请稍后重试。'),('en','Could not replan. Please try again.')]:
                            page.evaluate('(lang)=>{state.lang=lang}',lang)
                            page.evaluate('regenerateSequence()')
                            self.assertEqual(page.locator('#toast-slot').inner_text(),expected)
                            expected_failures.append(expected)
                    self.assertEqual(page.evaluate('window.__toasts'),expected_failures)
                    page.unroute('**/api/sequence/regenerate')
                    page.evaluate("state.lang='zh';openOrderCook('overview')")
                    for recipe in ['r4','r1','r3']:
                        page.evaluate(f"selectOrderAction(orderSequence().actions.findIndex(a=>a.recipeId==='{recipe}'&&a.isLast))")
                        page.locator(f'button[onclick="finishOrderDish(\'{recipe}\')"]').click();page.wait_for_function('!pending')
                    self.assertEqual(page.evaluate('state.todayPlan.length'),0)
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'),390);self.assertEqual(errors,[])
                    browser.close()
            finally:server.terminate();server.wait(timeout=10)
