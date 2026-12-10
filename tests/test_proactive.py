"""Real SQLite guardrails, timezone boundaries, and zero-token output contracts."""
import contextlib
import io
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from test_tools import module


class ProactiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{'HOME':self.tmp.name,'KITCHEN_AGENT_HOME':str(Path(self.tmp.name)/'.kitchen-agent')});self.env.start()
        self.db=module('kitchen_db');self.cron=module('cron_daily_check')
        self.c=self.db.connect()
        self.db.dispatch(self.c,'profile','update',{'timezone':'UTC','holiday_region':'west'})
        self.now=datetime(2026,8,12,16,30,tzinfo=timezone.utc)  # Wednesday

    def tearDown(self):
        self.c.close();self.env.stop();self.tmp.cleanup()

    def expiry(self,hours=36):
        self.db.dispatch(self.c,'fridge','add',{'id':'exp','canonical_key':'tofu','name_json':{'en':'Tofu'},'days_left':2})
        self.c.execute('UPDATE fridge_items SET updated_at=?',((self.now-timedelta(hours=48-hours)).isoformat(),));self.c.commit()

    def meals(self,bento=None,sweetness=None,ages=(3,2,1)):
        for i,age in enumerate(ages):
            key='r'+str(i)
            self.db.dispatch(self.c,'recipe','add',{'id':key,'title_json':{'en':'Meal'},'bento_json':bento,'sweetness':sweetness})
            self.c.execute('INSERT INTO meal_logs(recipe_id,title_json,day_label,cooked_at) VALUES(?,?,?,?)',(key,'{}','display-only',(self.now-timedelta(days=age)).isoformat()))
        self.c.commit()

    def test_nutrition_merge_and_dedupe(self):
        self.expiry();self.meals({'veg':10,'pro':10,'carb':80})
        result=self.cron.check(self.c,self.now)
        self.assertEqual(set(result),{'expiring','nutrition_review'})
        self.assertEqual(set(result['nutrition_review']['reasons']),{'low_veg','low_protein','heavy_carbs'})
        self.assertIn('guidance',result['nutrition_review']['proposal'])
        self.assertEqual(self.cron.check(self.c,self.now),{})
        self.assertEqual(self.c.execute('SELECT count(*) FROM proactive_deliveries').fetchone()[0],1)

    def test_dynamic_recommendation_filters_restrictions_and_prefers_stock(self):
        self.meals({'veg':10,'pro':10,'carb':80})
        for key, ingredient in [('unsafe','猪肉'),('available','西兰花'),('other','胡萝卜')]:
            self.db.dispatch(self.c,'recipe','add',{'id':key,'title_json':{'zh':ingredient},'ingredients_json':[{'name':{'zh':ingredient}}],'bento_json':{'veg':50,'pro':35,'carb':15}})
        self.db.dispatch(self.c,'diner','add',{'id':'halal','name_json':{'zh':'家人'},'hard_restrictions_json':['halal']})
        self.db.dispatch(self.c,'fridge','add',{'id':'veg','name_json':{'zh':'西兰花'},'level':4})
        proposal=self.cron.nutrition_review(self.c,self.now)['proposal']
        self.assertEqual(proposal['recipe_id'],'available')
        self.c.execute("DELETE FROM recipes WHERE id='available'");self.c.commit()
        self.assertEqual(self.cron.nutrition_review(self.c,self.now)['proposal']['recipe_id'],'other')

    def test_recommendation_matches_each_reason_and_unknown_restrictions(self):
        self.db.dispatch(self.c,'recipe','add',{'id':'veg','title_json':{'zh':'蔬菜'},'bento_json':{'veg':60,'pro':20,'carb':20}})
        self.db.dispatch(self.c,'recipe','add',{'id':'protein','title_json':{'zh':'豆腐'},'bento_json':{'veg':20,'pro':50,'carb':30}})
        self.db.dispatch(self.c,'recipe','add',{'id':'soup','title_json':{'zh':'清汤'},'sweetness':0})
        self.assertEqual(self.cron.nutrition_proposal(self.c,['low_veg'])['recipe_id'],'veg')
        self.assertEqual(self.cron.nutrition_proposal(self.c,['low_protein'])['recipe_id'],'protein')
        self.assertEqual(self.cron.nutrition_proposal(self.c,['heavy_carbs'])['recipe_id'],'veg')
        self.assertEqual(self.cron.nutrition_proposal(self.c,['high_sweetness'])['recipe_id'],'soup')
        self.db.dispatch(self.c,'diner','add',{'id':'unknown','name_json':{'zh':'家人'},'hard_restrictions_json':['unknown allergy']})
        self.assertIn('guidance',self.cron.nutrition_proposal(self.c,['low_veg']))
        self.c.execute('UPDATE family_members SET active=0');self.c.commit()
        self.assertEqual(self.cron.nutrition_proposal(self.c,['low_veg'])['recipe_id'],'veg')

    def test_dietary_terms_and_compound_unknown_restrictions_fail_closed(self):
        from dietary_check import conflicts
        for title,restriction in [('Spaghetti','gluten_free'),('Buttermilk','dairy_allergy'),('Cod','seafood_allergy'),('Sesame tofu','halal; sesame allergy')]:
            self.assertTrue(conflicts({'title':title},[restriction]),title)
        self.assertFalse(conflicts({'title':'Eggplant with nutmeg'},['egg_allergy','nut_allergy']))

    def test_sugar_balanced_unknown_and_stale(self):
        self.meals(sweetness=80)
        self.assertEqual(self.cron.nutrition_review(self.c,self.now)['reasons'],['high_sweetness'])
        self.c.execute('UPDATE recipes SET sweetness=20,bento_json=?',(json.dumps({'veg':40,'pro':35,'carb':25}),));self.c.commit()
        self.assertIsNone(self.cron.nutrition_review(self.c,self.now))
        self.c.execute("UPDATE recipes SET bento_json=NULL");self.c.commit()
        self.assertIsNone(self.cron.nutrition_review(self.c,self.now))
        self.c.execute("UPDATE recipes SET sweetness=90");self.c.execute("UPDATE meal_logs SET cooked_at='2026-08-01 12:00:00'");self.c.commit()
        self.assertIsNone(self.cron.nutrition_review(self.c,self.now))

    def test_latest_balanced_meal_breaks_streak_and_same_meal_dishes(self):
        self.meals({'veg':10,'pro':10,'carb':80})
        self.c.execute('UPDATE recipes SET bento_json=? WHERE id=?',(json.dumps({'veg':40,'pro':35,'carb':25}),'r2'));self.c.commit()
        self.assertIsNone(self.cron.nutrition_review(self.c,self.now))
        self.c.execute('UPDATE recipes SET bento_json=?',(json.dumps({'veg':10,'pro':10,'carb':80}),))
        self.c.execute('UPDATE meal_logs SET cooked_at=?',((self.now-timedelta(hours=1)).isoformat(),));self.c.commit()
        self.assertIsNone(self.cron.nutrition_review(self.c,self.now))

    def test_schedule_local_window_and_muscle_goal(self):
        self.meals({'veg':25,'pro':25,'carb':50})
        self.db.dispatch(self.c,'diner','add',{'id':'d','name_json':{'en':'Diner'},'role_json':{'en':'Muscle gain'}})
        self.assertEqual(self.cron.check(self.c,self.now.replace(minute=29)),{})
        self.assertEqual(self.cron.check(self.c,self.now+timedelta(days=1)),{})
        self.assertEqual(self.cron.check(self.c,self.now)['nutrition_review']['reasons'],['low_protein'])
        self.assertIsNone(self.cron.nutrition_review(self.c,self.now+timedelta(days=5)))

    def test_quiet_boundaries_in_household_timezone(self):
        self.expiry(hours=12)
        self.db.dispatch(self.c,'profile','update',{'timezone':'Asia/Shanghai'})
        for hour,minute,quiet in [(22,29,False),(22,30,True),(7,59,True),(8,0,False)]:
            self.c.execute('DELETE FROM proactive_deliveries');self.c.commit()
            utc=self.now.replace(hour=hour,minute=minute)-timedelta(hours=8)
            self.assertEqual(bool(self.cron.check(self.c,utc)),not quiet,(hour,minute))

    def test_daily_cap_survives_reply_and_resets_at_local_midnight(self):
        self.expiry()
        self.assertTrue(self.cron.check(self.c,self.now))
        self.db.dispatch(self.c,'meal','plan',{'id':'p','target_date':'2026-08-12'})
        self.assertTrue(self.cron.check(self.c,self.now.replace(hour=21)))
        self.cron.record_reply(self.c,self.now)
        self.c.execute("UPDATE household_profile SET holiday_region='cn'");self.c.commit()
        # New category would be eligible but cannot create a third wake-up.
        self.meals({'veg':0,'pro':0,'carb':100})
        self.assertEqual(self.cron.check(self.c,self.now.replace(hour=21,minute=1)),{})
        self.assertTrue(self.cron.check(self.c,self.now+timedelta(days=1)))

    def test_three_unanswered_only_urgent_then_reply_restores(self):
        self.expiry(hours=120)
        for day in range(3):
            self.db.dispatch(self.c,'meal','plan',{'id':str(day),'target_date':(self.now+timedelta(days=day)).date().isoformat()})
            self.assertTrue(self.cron.check(self.c,(self.now+timedelta(days=day)).replace(hour=21)))
        later=self.now+timedelta(days=3)
        self.assertEqual(self.cron.check(self.c,later),{})  # 48h left, no longer enough
        self.c.execute('UPDATE fridge_items SET updated_at=?',((later-timedelta(hours=24)).isoformat(),));self.c.commit()
        self.assertTrue(self.cron.check(self.c,later))  # exactly 24h
        self.cron.record_reply(self.c,later)
        self.assertEqual(self.c.execute('SELECT unanswered FROM proactive_state').fetchone()[0],0)
        self.db.dispatch(self.c,'meal','plan',{'id':'restore','target_date':later.date().isoformat()})
        self.assertIn('unsettled_meals',self.cron.check(self.c,later.replace(hour=21)))

    def test_local_midnight_quota_and_mixed_timestamp_order(self):
        self.db.dispatch(self.c,'profile','update',{'timezone':'Pacific/Auckland'})
        # Previous local day reservations share a UTC date with today's 08:00.
        today=self.now.replace(hour=19)  # next local day 08:00, UTC+13? August UTC+12
        from zoneinfo import ZoneInfo
        today=datetime(2026,8,13,8,tzinfo=ZoneInfo('Pacific/Auckland')).astimezone(timezone.utc)
        previous=today-timedelta(hours=10)
        self.c.executemany('INSERT INTO proactive_deliveries(emitted_at,categories_json) VALUES(?,?)',[(previous.isoformat(),'["expiring"]')]*2)
        self.c.commit();self.expiry()
        self.assertIn('expiring',self.cron.check(self.c,today))
        self.meals({'veg':0,'pro':0,'carb':100},ages=(0,0,0))
        # SQL lexical order puts space timestamps before T timestamps; UTC time wins.
        self.c.execute("UPDATE meal_logs SET cooked_at=CASE recipe_id WHEN 'r0' THEN '2026-08-12T09:00:00Z' WHEN 'r1' THEN '2026-08-12T10:00:00Z' ELSE '2026-08-12 11:00:00' END")
        self.c.execute('UPDATE recipes SET bento_json=? WHERE id=?',(json.dumps({'veg':40,'pro':35,'carb':25}),'r2'));self.c.commit()
        self.assertIsNone(self.cron.nutrition_review(self.c,self.now))

    def test_speak_calls_model_only_for_due_payload_and_failure_stays_silent(self):
        out=io.StringIO()
        class Clock(datetime):
            @staticmethod
            def now(tz):return self.now
        with patch.object(self.cron,'datetime',Clock),patch('sys.argv',['cron','--speak']),patch.object(self.cron.subprocess,'run') as model,contextlib.redirect_stdout(out):
            self.assertEqual(self.cron.main(),0);model.assert_not_called()
        self.expiry();out=io.StringIO()
        with patch.object(self.cron,'datetime',Clock),patch('sys.argv',['cron','--speak']),patch.object(self.cron.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'One warm reminder.','')) as model,contextlib.redirect_stdout(out):
            self.assertEqual(self.cron.main(),0);self.assertEqual(model.call_count,1)
        self.assertEqual(out.getvalue(),'One warm reminder.\n')
        self.c.execute('DELETE FROM proactive_deliveries');self.c.commit();out=io.StringIO();err=io.StringIO()
        with patch.object(self.cron,'datetime',Clock),patch('sys.argv',['cron','--speak']),patch.object(self.cron.subprocess,'run',return_value=subprocess.CompletedProcess([],1,'unsafe_control_path','')),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            self.assertEqual(self.cron.main(),1)
        self.assertEqual(out.getvalue(),'');self.assertEqual(self.c.execute('SELECT count(*) FROM proactive_deliveries').fetchone()[0],1)

    def test_sanitization_resets_reminder_history(self):
        self.expiry();self.cron.check(self.c,self.now)
        self.c.execute("INSERT INTO cook_sequences(target_date,state,signature) VALUES('2000-01-01','failed','test')");self.c.commit()
        root=Path(__file__).resolve().parents[1]
        subprocess.run(['bash',str(root/'ops/sanitize-for-market.sh')],check=True,capture_output=True,text=True)
        self.assertEqual(self.c.execute('SELECT count(*) FROM recipes').fetchone()[0],12)
        for table in ('fridge_items','family_members','meal_logs','proactive_deliveries','cook_sequences'):
            self.assertEqual(self.c.execute('SELECT count(*) FROM '+table).fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT unanswered FROM proactive_state').fetchone()[0],0)

    def test_parallel_checks_share_one_reservation(self):
        self.expiry()
        def run(_):
            c=self.db.connect()
            try:return self.cron.check(c,self.now)
            finally:c.close()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(run,range(4)))
        self.assertEqual(sum(bool(r) for r in results),1)

    def test_main_silent_idle_quiet_reply_and_error(self):
        for args in ([],['--record-reply']):
            stdout=io.StringIO()
            with patch('sys.argv',['cron_daily_check.py']+args),contextlib.redirect_stdout(stdout):
                self.assertEqual(self.cron.main(),0)
            self.assertEqual(stdout.getvalue(),'')
        self.expiry()
        class QuietClock(datetime):
            @staticmethod
            def now(tz):return self.now.replace(hour=23)
        stdout=io.StringIO()
        with patch.object(self.cron,'datetime',QuietClock),patch('sys.argv',['cron_daily_check.py']),contextlib.redirect_stdout(stdout):
            self.assertEqual(self.cron.main(),0)
        self.assertEqual(stdout.getvalue(),'')
        stdout=io.StringIO();stderr=io.StringIO()
        with patch('sys.argv',['cron_daily_check.py','--invalid']),contextlib.redirect_stdout(stdout),contextlib.redirect_stderr(stderr):
            self.assertEqual(self.cron.main(),1)
        self.assertEqual(stdout.getvalue(),'');self.assertEqual(json.loads(stderr.getvalue())['status'],'error')
        with self.assertRaises(ValueError):self.cron.check(self.c,self.now.replace(tzinfo=None))


if __name__=='__main__':unittest.main()
