import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('v2db', ROOT/'pack-1-agent-orchestration/tools/kitchen_db.py')
db = importlib.util.module_from_spec(spec)
spec.loader.exec_module(db)

class SimmerV2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'KITCHEN_AGENT_HOME': self.tmp.name})
        self.env.start()
        self.c = db.connect()
    def tearDown(self):
        self.c.close()
        self.env.stop()
        self.tmp.cleanup()
    def add(self, name, zone='fridge', qty='500g'):
        return db.dispatch(self.c, 'fridge', 'add', {'name_json':{'zh':name},'zone':zone,'qty_json':{'metric':qty,'imperial':qty}})
    def test_longest_ingredient_aliases(self):
        cases = [('小米辣','🌶️'),('朝天椒','🌶️'),('二荆条','🌶️'),('尖椒','🌶️'),
                 ('青瓜','🥒'),('黄瓜','🥒'),('玉米','🌽'),('糯米','🍚'),
                 ('冬瓜','🥬'),('南瓜','🎃'),('西瓜','🍉'),('蛋糕','🍰'),('鸡蛋','🥚')]
        for name, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(db.ingredient_emoji(name), expected)

    def test_recipe_add_smart_emoji_and_explicit_preservation(self):
        cases = [('草莓蛋糕','dessert','🍰'),('酸菜鱼','main','🐟'),
                 ('未知甜品','dessert','🍮'),('未知节日菜','festival','🏮'),
                 ('未知菜','main','🍲'),('番茄意面','main','🍝'),('鸡蛋沙拉','main','🥗'),
                 ('玉米汤','main','🥣'),('牛肉面','main','🍜'),('馄饨','main','🥟'),('蛋炒饭','main','🍚')]
        for title, category, expected in cases:
            for stored in (None, '', '🍲', '✨'):
                with self.subTest(title=title, stored=stored):
                    data = {'title_json':{'zh':title},'category':category}
                    if stored is not None: data['emoji'] = stored
                    row = db.dispatch(self.c,'recipe','add',data)
                    self.assertEqual(row['emoji'], '✨' if stored == '✨' else expected)

    def test_arbitrary_ingredients_upsert_by_zone_and_synonym(self):
        a = self.add('五花肉'); b = self.add('五 花 肉！')
        self.assertEqual(a['id'], b['id']); self.assertEqual(b['qty_json']['metric'], '1000g')
        self.assertEqual(b['level'], 4)
        self.assertNotEqual(a['id'], self.add('五花肉','freezer')['id'])
        self.assertEqual(self.add('西红柿')['id'],self.add('番茄')['id'])
    def test_shopping_quantities_merge_patch_and_restock(self):
        a = db.dispatch(self.c,'shop','add',{'name_json':{'zh':'西红柿'},'qty_count':2,'qty_text':'500g'})
        b = db.dispatch(self.c,'shop','add',{'name_json':{'zh':'番茄'},'qty_count':3,'qty_text':'500g'})
        self.assertEqual(a['id'],b['id']); self.assertEqual(b['qty_count'],5)
        db.dispatch(self.c,'shop','update',{'id':a['id'],'qty_count':2})
        self.add('番茄')
        result=db.dispatch(self.c,'shop','restock',{'items':[{'shop_id':a['id']}]})
        self.assertEqual(result[0]['qty_json']['metric'],'1500g')
        with self.assertRaises(ValueError): db.dispatch(self.c,'shop','update',{'id':a['id'],'qty_count':0})
    def test_english_compound_names_are_not_accidental_builtin_substrings(self):
        self.assertEqual(self.add('Eggplant')['canonical_key'],'eggplant')
        self.assertEqual(self.add('Nutmeg')['canonical_key'],'nutmeg')
        self.assertEqual(self.add('Chicken thigh')['canonical_key'],'chicken')

    def test_bilingual_ingredient_icons_and_restock(self):
        cases = [('青椒','🫑'),('Bell peppers','🫑'),('五花肉','🥓'),('Pork belly','🥓'),
                 ('牛腩','🥩'),('Beef','🥩'),('青苹果','🍏'),('Apples','🍎'),
                 ('虾仁','🦐'),('Salmon','🐟'),('鸡蛋','🥚'),('Eggplant','🍆'),
                 ('Sweet potatoes','🍠'),('Tomatoes','🍅'),('Pasta','🍝'),('纸巾','🧻')]
        for name, expected in cases:
            with self.subTest(name=name):
                row = db.dispatch(self.c,'shop','add',{'name_json':{'en':name},'emoji':'🛒'})
                self.assertEqual(row['emoji'], expected)
                result = db.dispatch(self.c,'shop','restock',{'items':[{'shop_id':row['id']}]})
                self.assertEqual(result[0]['icon'], expected)
        self.assertEqual(self.add('五花肉')['icon'],'🥓')

    def test_legacy_shopping_migration_preserves_data(self):
        self.c.execute('ALTER TABLE shopping_items DROP COLUMN qty_count')
        self.c.execute('ALTER TABLE shopping_items DROP COLUMN qty_text')
        self.c.execute("INSERT INTO shopping_items(id,name_json) VALUES('legacy','{\"zh\":\"青椒\"}')")
        self.c.commit()
        with db.connect() as upgraded:
            row=upgraded.execute("SELECT * FROM shopping_items WHERE id='legacy'").fetchone()
            self.assertEqual(row['qty_count'],1);self.assertIsNone(row['qty_text'])

    def test_mixed_pack_sizes_restock_actual_total_once(self):
        a=db.dispatch(self.c,'shop','add',{'name_json':{'zh':'番茄'},'qty_text':'500g','qty_count':2})
        b=db.dispatch(self.c,'shop','add',{'name_json':{'zh':'西红柿'},'qty_text':'300g'})
        self.assertEqual(b['qty_count'],3)
        self.assertEqual(db.shopping_quantity(b)['metric'],'1300g')
        db.dispatch(self.c,'shop','update',{'id':a['id'],'done':True})
        result=db.dispatch(self.c,'shop','restock',{'items':[{'shop_id':a['id']}]})
        self.assertEqual(result[0]['qty_json']['metric'],'1300g')
        self.assertEqual(db.dispatch(self.c,'shop','list',{}),[])

    def test_plan_dedup_and_implicit_settlement(self):
        db.dispatch(self.c,'recipe','add',{'id':'r','title_json':{'zh':'菜'}})
        day=db.datetime.now(db.ZoneInfo('Asia/Shanghai')).date().isoformat()
        self.c.execute("UPDATE household_profile SET timezone='Asia/Shanghai'"); self.c.commit()
        a=db.dispatch(self.c,'meal','plan',{'recipe_id':'r','target_date':day})
        b=db.dispatch(self.c,'meal','plan',{'recipe_id':'r','target_date':day})
        self.assertEqual(a['id'],b['id'])
        db.dispatch(self.c,'cook-finish',None,{'recipe_id':'r','deductions':[]})
        plan=db.fetch(self.c,'meal',a['id']); self.assertEqual(plan['settled'],1); self.assertIsNotNone(plan['meal_log_id'])

    def test_replan_served_recipe_preserves_history_and_deduplicates_open_order(self):
        db.dispatch(self.c,'recipe','add',{'id':'repeat','title_json':{'zh':'番茄炒蛋'}})
        day=db.household_now(self.c).date().isoformat()
        old=db.dispatch(self.c,'meal','plan',{'recipe_id':'repeat','target_date':day})
        db.dispatch(self.c,'cook-finish',None,{'recipe_id':'repeat','plan_id':old['id'],'deductions':[]})
        served=db.fetch(self.c,'meal',old['id'])
        new=db.dispatch(self.c,'meal','plan',{'recipe_id':'repeat','target_date':day})
        self.assertNotEqual(new['id'],old['id'])
        self.assertEqual(new['settled'],0)
        self.assertEqual(db.dispatch(self.c,'meal','plan',{'recipe_id':'repeat','target_date':day})['id'],new['id'])
        self.assertEqual(db.fetch(self.c,'meal',old['id']),served)

if __name__=='__main__': unittest.main()
