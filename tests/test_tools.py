"""Stage 2 contract tests: real isolated SQLite, offline scraper fixtures."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'pack-1-agent-orchestration/tools'
sys.path.insert(0,str(TOOLS))


def module(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / (name + '.py'))
    result = importlib.util.module_from_spec(spec)
    sys.modules[name] = result
    spec.loader.exec_module(result)
    return result


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'HOME': self.tmp.name, 'KITCHEN_AGENT_HOME': str(Path(self.tmp.name)/'.kitchen-agent')})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def db(self):
        return module('kitchen_db')

    def test_db_cli_exists(self):
        self.assertTrue((TOOLS / 'kitchen_db.py').exists(), 'database CLI is missing')

    def test_crud_validation_permissions(self):
        db = self.db()
        with db.connect() as c:
            item = db.dispatch(c, 'fridge', 'add', {'id':'a', 'canonical_key':'tofu', 'name_json':{'en':'Tofu'}, 'level':3})
            self.assertEqual(item['name_json'], {'en':'Tofu'})
            for invalid in ({'level':5}, {'zone':'invalid'}, {'level':2.2}, {'days_left':'2'}, {'id':'b'}, {'updated_at':'yesterday'}, {'bogus':1}):
                with self.assertRaises(ValueError):
                    db.dispatch(c, 'fridge', 'update', dict(invalid, **({} if 'id' in invalid else {'id':'a'})))
            self.assertEqual(db.dispatch(c, 'fridge', 'list', {})[0]['level'], 3)
            self.assertEqual(c.execute('PRAGMA busy_timeout').fetchone()[0], 5000)
            self.assertEqual(c.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
        folder = Path(self.tmp.name)/'.kitchen-agent'
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual((folder/'kitchen.db').stat().st_mode & 0o777, 0o600)

    def test_finish_is_atomic_and_replay_safe(self):
        db = self.db()
        with db.connect() as c:
            db.dispatch(c, 'recipe','add', {'id':'r','title_json':{'en':'Soup'}})
            db.dispatch(c, 'fridge','add', {'id':'a','canonical_key':'tofu','name_json':{'en':'Tofu'},'level':2,'days_left':1,'unit_price':3})
            db.dispatch(c, 'meal','plan', {'id':'p','recipe_id':'r','target_date':'2026-12-01'})
            payload = {'recipe_id':'r','deductions':[{'id':'a','levels':1},{'id':'missing','levels':1}]}
            with self.assertRaises(ValueError):
                db.dispatch(c,'cook-finish',None,payload)
            self.assertEqual(c.execute('SELECT level FROM fridge_items').fetchone()[0],2)
            self.assertEqual(c.execute('SELECT count(*) FROM meal_logs').fetchone()[0],0)
            payload.update(deductions=[{'id':'a','levels':1}], plan_id='p')
            result = db.dispatch(c,'cook-finish',None,payload)
            self.assertEqual(result['deductions'][0]['level'],1)
            self.assertEqual(db.dispatch(c,'profile','get',{})['total_saved_amount'],1.5)
            with self.assertRaises(ValueError):
                db.dispatch(c,'cook-finish',None,payload)
            self.assertEqual(c.execute('SELECT count(*) FROM meal_logs').fetchone()[0],1)

    def test_batch_rolls_back_and_restocks_once(self):
        db=self.db()
        with db.connect() as c:
            with self.assertRaises(ValueError):
                db.dispatch(c,'fridge','batch-add', [{'canonical_key':'egg','name_json':{'en':'Egg'}},{'name_json':{'en':'Invalid item'},'level':99}])
            self.assertEqual(db.dispatch(c,'fridge','list',{}),[])
            db.dispatch(c,'shop','add', {'id':'s','name_json':{'en':'Egg'}})
            db.dispatch(c,'shop','restock', {'items':[{'shop_id':'s','canonical_key':'eggs','zone':'fridge'}]})
            with self.assertRaises(ValueError):
                db.dispatch(c,'shop','restock', {'items':[{'shop_id':'s','canonical_key':'eggs'}]})
            self.assertEqual(len(db.dispatch(c,'fridge','list',{})),1)

    def test_cli_stdin_and_error_json(self):
        script=str(TOOLS/'kitchen_db.py')
        r=subprocess.run([sys.executable,script,'profile','update','-'],input='{"locale":"en-US"}',text=True,capture_output=True)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(json.loads(r.stdout)['data']['locale'],'en-US')
        r=subprocess.run([sys.executable,script,'profile','update','{"bad":1}'],text=True,capture_output=True)
        self.assertEqual(r.returncode,1)
        self.assertFalse(json.loads(r.stdout)['ok'])

    def test_jsonld_recipe_nested_graph(self):
        scraper=module('scrape_recipe')
        fixture='<script type="application/ld+json">'+json.dumps({'@graph':[{'@type':['Thing','Recipe'],'name':'Soup','recipeIngredient':['2 eggs'],'recipeInstructions':[{'@type':'HowToSection','itemListElement':[{'@type':'HowToStep','text':'Boil.'}]}]}]})+'</script>'
        recipe=scraper.extract_recipe(fixture)
        self.assertEqual(recipe['name'],'Soup')
        self.assertEqual(recipe['instructions'],['Boil.'])
        self.assertIsNone(scraper.extract_recipe('<html>login</html>'))

    def test_ssrf_rejects_local_and_credentials(self):
        scraper=module('scrape_recipe')
        for url in ['file:///etc/passwd','http://127.0.0.1/a','http://[::1]/','http://169.254.169.254/','http://224.0.0.1/','http://[ff02::1]/','https://x:y@example.com/','http://example.com:22/']:
            with self.assertRaises(ValueError,msg=url):scraper.validate_url(url)
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('10.0.0.1',443))]):
            with self.assertRaises(ValueError):scraper.validate_url('https://example.com')

    def test_scrape_deadline_and_login_fallback(self):
        scraper=module('scrape_recipe')
        def slow_fetch(url):
            time.sleep(4)
            return b'late','text/html',url
        started=time.monotonic()
        with patch.object(scraper,'fetch',side_effect=slow_fetch):
            result=scraper.scrape('https://example.com')
        self.assertEqual(result['fallback'],'ask_user_upload')
        self.assertLess(time.monotonic()-started,2.95)
        with patch.object(scraper,'fetch',return_value=(b'<html>captcha</html>','text/html','https://www.instagram.com/x')):
            result=scraper.scrape('https://www.instagram.com/x')
            self.assertEqual(result['status'],'blocked')

    def test_fetch_revalidates_redirect_destination(self):
        scraper=module('scrape_recipe')
        class Reply:
            status=302
            def getheader(self,name,default=None):
                return 'http://127.0.0.1/private' if name=='Location' else default
        class Connection:
            def __init__(self,*a,**k):pass
            def request(self,*a,**k):pass
            def getresponse(self):return Reply()
            def close(self):pass
        real_validate=scraper.validate_url
        def validate(url):
            if url=='http://public.example/':
                return scraper.urlsplit(url),(2,1,6,'',('93.184.216.34',80))
            return real_validate(url)
        with patch.object(scraper,'validate_url',side_effect=validate),patch.object(scraper,'pinned_socket',return_value=object()),patch.object(scraper.http.client,'HTTPConnection',Connection):
            with self.assertRaises(ValueError):scraper.fetch('http://public.example/')

    def test_fridge_updates_preserve_expiration_age(self):
        db=self.db()
        with db.connect() as c:
            db.dispatch(c,'fridge','add',{'id':'a','canonical_key':'egg','name_json':{'en':'Egg'},'days_left':4})
            c.execute("UPDATE fridge_items SET updated_at=datetime('now','-3 days')")
            c.commit()
            updated=db.dispatch(c,'fridge','update',{'id':'a','level':3})
            self.assertEqual(updated['updated_at'],c.execute("SELECT datetime('now','-3 days')").fetchone()[0])

    @unittest.skipUnless(__import__('shutil').which('ffmpeg') and __import__('shutil').which('ffprobe'),'local ffmpeg is optional')
    def test_contact_sheets_from_real_local_clip(self):
        scraper=module('scrape_recipe')
        folder=Path(self.tmp.name)
        video=folder/'clip.mp4'
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc=size=320x240:rate=18','-t','2','-pix_fmt','yuv420p',str(video)],check=True,capture_output=True)
        sheets,error=scraper.contact_sheets(video,folder)
        self.assertIsNone(error)
        self.assertEqual(len(sheets),1)
        for sheet in sheets:
            data=Path(sheet).read_bytes()
            self.assertGreater(len(data),100)
            self.assertEqual(data[:2],b'\xff\xd8')

    def test_cron_silent_idle_and_real_expiry(self):
        db=self.db();cron=module('cron_daily_check')
        with db.connect() as c:
            db.dispatch(c,'profile','update',{'holiday_region':'west','timezone':'UTC'})
            now=datetime(2026,8,12,10,tzinfo=timezone.utc)
            self.assertEqual(cron.check(c,now),{})
            db.dispatch(c,'fridge','add',{'id':'a','canonical_key':'tofu','name_json':{'en':'Tofu'},'days_left':4})
            c.execute("UPDATE fridge_items SET updated_at='2026-08-09 10:00:00'")
            c.commit()
            self.assertEqual(cron.check(c,now)['expiring'][0]['id'],'a')
            db.dispatch(c,'meal','plan',{'id':'p','target_date':'2026-08-12'})
            self.assertNotIn('unsettled_meals',cron.check(c,now))
            self.assertEqual(cron.check(c,now.replace(hour=21))['unsettled_meals'][0]['id'],'p')
            result=cron.check(c,datetime(2026,12,23,10,tzinfo=timezone.utc))
            self.assertIn('festivals',result)
            self.assertEqual(db.dispatch(c,'profile','get',{})['near_festival'],1)

    def test_receipt_reference_price_survives_consumption(self):
        db=self.db()
        with db.connect() as c:
            db.dispatch(c,'recipe','add',{'id':'r','title_json':{'en':'Meal'}})
            db.dispatch(c,'fridge','add',{'id':'a','canonical_key':'tofu','name_json':{'en':'Tofu'},'level':4,'days_left':1,'unit_price':8})
            first=db.dispatch(c,'cook-finish',None,{'recipe_id':'r','deductions':[{'id':'a','levels':1}]})
            self.assertEqual(first['saved_amount'],2)
            self.assertEqual(db.dispatch(c,'fridge','get',{'id':'a'})['unit_price'],8)
            second=db.dispatch(c,'cook-finish',None,{'recipe_id':'r','deductions':[{'id':'a','levels':1}]})
            self.assertEqual(second['saved_amount'],2)

if __name__ == '__main__':unittest.main()
