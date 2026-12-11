#!/usr/bin/env python3
"""Private shared SQLite JSON CLI. See README.md for the operation contract."""
import json
import math
import re
import unicodedata
import os
from pathlib import Path
import sqlite3
import sys
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SCHEMA = Path(__file__).resolve().parents[1] / 'schema/init.sql'
TABLES = {'profile':'household_profile','diner':'family_members','fridge':'fridge_items',
          'recipe':'recipes','shop':'shopping_items','craving':'secret_cravings','meal':'planned_meals'}
FIELDS = {
 'profile': 'auto_dish_image onboarded kitchen_name_json locale timezone unit_system currency_symbol postal_code appliances_json appliance_quirks_json near_festival holiday_region festival_index thaw_note_text thaw_checked zero_waste_streak_days total_saved_amount',
 'diner': 'clawchat_user_id name_json role_json emoji bg_class active hard_restrictions_json favorites_json',
 'fridge': 'canonical_key name_json icon asset_key zone shelf level qty_json days_left unit_price is_specialty_herb source',
 'recipe': 'category mood region fest_id days_to_fest badge_json skin_name_json fx_emojis_json title_json tag_json emoji asset_key time_str timer_min source source_url bento_json sweetness kcal safe_note_json fav_keywords_json votes_json ingredients_json adapted_json orig_json house_calibration_json prep_list_json anti_fail_json steps_json prep_flags_json is_saved',
 'shop': 'canonical_key name_json emoji note_json done target_zone qty_count qty_text',
 'craving': 'clawchat_user_id craving_text target_date fulfilled',
 'meal': 'recipe_id target_date home_cook note',
}
FIELDS = {key: set(value.split()) for key,value in FIELDS.items()}
REQUIRED = {'diner':{'name_json'}, 'fridge':{'name_json'}, 'recipe':{'title_json'},
            'shop':{'name_json'},'craving':{'clawchat_user_id','craving_text','target_date'},'meal':{'target_date'}}
ENUMS = {'unit_system':{'metric','imperial'},'holiday_region':{'all','cn','west'},
         'zone':{'fridge','freezer','pantry','low'},'shelf':{'top','mid','freeze','pantry'},
         'target_zone':{'fridge','freezer','pantry'},'category':{'main','dessert','festival'},
         'mood':{'rescue','fast','light','hearty'},'region':{'all','cn','west'}}
BOOLS = set('auto_dish_image onboarded near_festival thaw_checked active is_specialty_herb is_saved done fulfilled home_cook'.split())
INTS = set('qty_count level days_left festival_index zero_waste_streak_days timer_min sweetness days_to_fest'.split())
ARRAYS = set('appliances_json hard_restrictions_json favorites_json fx_emojis_json fav_keywords_json votes_json ingredients_json prep_list_json steps_json prep_flags_json'.split())
NULLABLE = set('qty_text clawchat_user_id asset_key unit_price fest_id days_to_fest badge_json skin_name_json fx_emojis_json source_url bento_json sweetness kcal anti_fail_json recipe_id'.split())
PLAN_SQL = '''CREATE TABLE IF NOT EXISTS planned_meals (
 id TEXT PRIMARY KEY, recipe_id TEXT REFERENCES recipes(id) ON DELETE SET NULL,
 target_date TEXT NOT NULL, home_cook INTEGER NOT NULL DEFAULT 1,
 settled INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '',
 meal_log_id INTEGER REFERENCES meal_logs(id) ON DELETE SET NULL,
 created_at TEXT NOT NULL DEFAULT (datetime('now')));
 CREATE INDEX IF NOT EXISTS idx_planned_date ON planned_meals(target_date,settled);'''


INGREDIENTS = json.loads((SCHEMA.parent/'ingredient-aliases.json').read_text())

EMOJI_RULES = json.loads((SCHEMA.parent/'ingredient-emojis.json').read_text())

RECIPE_EMOJIS = json.loads((SCHEMA.parent/'recipe-emojis.json').read_text())

EVENT_TEXT = json.loads((SCHEMA.parent/'event-text.json').read_text())

EVENT_KEEP = 30
NOTE_FIELDS = {'content','pinned','expires_on','days','scope','expires_at'}
NOTE_MAX_LEN = 160
NOTE_MAX_DAYS = 3650

def ingredient_emoji(name, stored=None, fallback='🥬', rules=EMOJI_RULES):
    """Resolve generic/missing icons; preserve deliberately supplied specific icons."""
    if stored and stored not in {'🥬', '🛒'}:
        return stored
    if isinstance(name, str):
        try: name = json.loads(name)
        except ValueError: pass
    texts = [name.get('zh'), name.get('en')] if isinstance(name, dict) else [name]
    texts = [unicodedata.normalize('NFKC', str(t)).lower() for t in texts if t]
    aliases = sorted(((alias, rule['emoji']) for rule in rules for alias in rule['aliases']),
                     key=lambda item: -len(item[0]))
    for alias, emoji in aliases:
        if alias.isascii():
            pattern = r'(?<![a-z])'+re.escape(alias).replace(r'\ ', r'[\s_-]*')+r's?(?![a-z])'
            matched = any(re.search(pattern, t) for t in texts)
        else:
            matched = any(alias in re.sub(r'\s+', '', t) for t in texts)
        if matched: return emoji
    return stored or fallback


def recipe_emoji(title, category='main', stored=None):
    """Preserve custom icons, then prefer dish types, ingredients and category."""
    if stored and stored != '🍲':
        return stored
    dish = ingredient_emoji(title, fallback='', rules=RECIPE_EMOJIS['rules'])
    return dish or ingredient_emoji(title, fallback='') or RECIPE_EMOJIS['categories'].get(category, '🍲')


def canonicalKey(name, explicitKey=None):
    def clean(text):
        return ''.join(c for c in unicodedata.normalize('NFKC', str(text)).lower() if c.isalnum())
    if isinstance(name, str):
        try: name = json.loads(name)
        except ValueError: pass
    texts = [name.get('zh'), name.get('en')] if isinstance(name, dict) else [name]
    raw_texts = [unicodedata.normalize('NFKC',str(x)).lower() for x in texts if x]
    texts = [clean(x) for x in raw_texts]
    explicit = clean(explicitKey) if explicitKey else ''
    for key, aliases in INGREDIENTS['aliases'].items():
        def matches(alias):
            if alias.isascii():
                pattern = r'(?<![a-z])'+re.escape(alias).replace(r'\ ',r'\s*')+r's?(?![a-z])'
                return any(re.search(pattern,t) for t in raw_texts)
            return any(clean(alias) in t for t in texts)
        if explicit == key or any(matches(a) for a in aliases): return key
    key = texts[0] if texts else explicit
    key = INGREDIENTS['synonyms'].get(key, key)
    if not key: raise ValueError('ingredient name required')
    return key


def merge_quantity(old, new):
    def merge(a, b):
        a, b = str(a or ''), str(b or '')
        left = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*(.*?)\s*', a)
        right = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*(.*?)\s*', b)
        if left and right and left[2].lower() == right[2].lower():
            return format(float(left[1])+float(right[1]), '.12g')+right[2]
        return ' + '.join(x for x in (a,b) if x)
    return {key:merge(old.get(key),new.get(key)) for key in old.keys() | new.keys()}


def scale_quantity(text, count):
    parts = str(text).split(' + ')
    result=[]
    for part in parts:
        match = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*(.*?)\s*',part)
        result.append(format(float(match[1])*count, '.12g')+match[2] if match else f"{format(count,'.12g')} × ({part})")
    return ' + '.join(result)


def shopping_quantity(item):
    text = item.get('qty_text') or '1份'
    text = text[3:] if text.startswith('合计 ') else scale_quantity(text,item['qty_count'])
    return {'metric':text, 'imperial':text}


def merged_shopping_spec(old, new):
    if (old.get('qty_text') or None)==(new.get('qty_text') or None):
        if not (old.get('qty_text') or '').startswith('合计 '):return new.get('qty_text')
    return '合计 '+merge_quantity(shopping_quantity(old),shopping_quantity(new))['metric']


def connect():
    os.umask(0o077)
    folder = Path(os.environ.get('KITCHEN_AGENT_HOME') or Path.home() / '.kitchen-agent')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)
    path = folder / 'kitchen.db'
    if path.is_symlink():
        raise ValueError('database must not be a symbolic link')
    conn = sqlite3.connect(str(path), timeout=5)
    path.chmod(0o600)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA busy_timeout=5000')
    conn.executescript(SCHEMA.read_text(encoding='utf-8'))
    conn.executescript(PLAN_SQL)
    if 'auto_dish_image' not in {r[1] for r in conn.execute('PRAGMA table_info(household_profile)')}:
        conn.execute('ALTER TABLE household_profile ADD COLUMN auto_dish_image INTEGER NOT NULL DEFAULT 1')
    if 'receipt_remaining_value' not in {r[1] for r in conn.execute('PRAGMA table_info(fridge_items)')}:
        conn.execute('ALTER TABLE fridge_items ADD COLUMN receipt_remaining_value REAL DEFAULT NULL')
    if 'canonical_key' not in {r[1] for r in conn.execute('PRAGMA table_info(shopping_items)')}:
        conn.execute('ALTER TABLE shopping_items ADD COLUMN canonical_key TEXT DEFAULT NULL')
    shopping_cols = {r[1] for r in conn.execute('PRAGMA table_info(shopping_items)')}
    for key, definition in {'qty_count':'INTEGER NOT NULL DEFAULT 1','qty_text':'TEXT DEFAULT NULL'}.items():
        if key not in shopping_cols: conn.execute(f'ALTER TABLE shopping_items ADD COLUMN {key} {definition}')
    # Virtual aliases preserve existing writers and expose the current memory contract.
    for table, definitions in {
        'kitchen_events': {'action': 'TEXT GENERATED ALWAYS AS (kind) VIRTUAL', 'summary': 'TEXT GENERATED ALWAYS AS (text) VIRTUAL'},
        'kitchen_notes': {'scope': "TEXT GENERATED ALWAYS AS (CASE WHEN pinned=1 THEN 'long' ELSE 'temp' END) VIRTUAL",
                          'expires_at': "TEXT GENERATED ALWAYS AS (CASE WHEN pinned=1 THEN NULL ELSE date(expires_on,'-1 day') END) VIRTUAL"}
    }.items():
        columns = {r[1] for r in conn.execute('PRAGMA table_xinfo('+table+')')}
        for name, definition in definitions.items():
            if name not in columns: conn.execute('ALTER TABLE '+table+' ADD COLUMN '+name+' '+definition)
    return conn


def decode(row):
    if row is None:
        raise ValueError('record not found')
    result = dict(row)
    for key, value in result.items():
        if key.endswith('_json') and value is not None:
            result[key] = json.loads(value)
    return result


def object_payload(data):
    if not isinstance(data, dict):
        raise ValueError('payload must be a JSON object')


def whitelist(data, allowed):
    object_payload(data)
    unknown = set(data) - set(allowed)
    if unknown:
        raise ValueError('unknown fields: ' + ', '.join(sorted(unknown)))


def integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(entity, data, add=False):
    whitelist(data, FIELDS[entity] | {'id'})
    if add and not REQUIRED.get(entity,set()).issubset(data):
        raise ValueError('missing required fields: ' + ', '.join(sorted(REQUIRED[entity] - set(data))))
    out = {}
    for key, value in data.items():
        if value is None:
            if key not in NULLABLE:
                raise ValueError(key + ' may not be null')
        elif key.endswith('_json'):
            if isinstance(value,str):
                try:value = json.loads(value)
                except (ValueError,TypeError):raise ValueError(key + ' must contain valid JSON')
            expected = list if key in ARRAYS else dict
            if key in {'orig_json','adapted_json','anti_fail_json'}:
                expected = (dict,list,str)
            if not isinstance(value,expected):raise ValueError(key + ' has incorrect JSON type')
            value = json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        elif key in BOOLS:
            if value not in (0,1) or not isinstance(value,(bool,int)):
                raise ValueError(key + ' must be 0 or 1')
            value = int(value)
        elif key in INTS:
            if not integer(value):raise ValueError(key + ' must be an integer')
            if key == 'qty_count' and not 1 <= value <= 100000:raise ValueError('qty_count must be 1..100000')
            if key == 'level' and not 0 <= value <= 4:raise ValueError('level must be 0..4')
            if key == 'sweetness' and not 0 <= value <= 100:raise ValueError('sweetness must be 0..100')
            if key not in {'days_left','days_to_fest'} and value < 0:raise ValueError(key + ' must be nonnegative')
            if abs(value)>100000:raise ValueError(key + ' is too large')
        elif key in {'unit_price','total_saved_amount'}:
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0:
                raise ValueError(key + ' must be a finite nonnegative number')
        elif key == 'id' and entity == 'craving':
            if not integer(value) or value<=0:raise ValueError('id must be a positive integer')
        elif not isinstance(value,str) or len(value)>100000 or (key in {'id','canonical_key','target_date','craving_text','clawchat_user_id','locale','timezone'} and not value.strip()):
            raise ValueError(key + ' must be a nonempty bounded string')
        if value is not None and key in ENUMS and value not in ENUMS[key]:raise ValueError('invalid ' + key)
        if key == 'target_date':
            if date.fromisoformat(value).isoformat()!=value:raise ValueError('target_date must be YYYY-MM-DD')
        if key == 'timezone':
            try:ZoneInfo(value)
            except (ZoneInfoNotFoundError,ValueError):raise ValueError('unknown timezone')
        out[key] = value
    return out


def fetch(conn, entity, record_id):
    return decode(conn.execute('SELECT * FROM '+TABLES[entity]+' WHERE id=?',(record_id,)).fetchone())


def crud(conn, entity, action, data):
    table=TABLES[entity]
    if action == 'list':
        whitelist(data, {'target_date'} if entity in {'craving','meal'} else set())
        where=' WHERE target_date=?' if 'target_date' in data else ''
        return [decode(r) for r in conn.execute('SELECT * FROM '+table+where+' ORDER BY id',tuple(data.values()))]
    if action == 'get':
        whitelist(data, {'id'})
        return fetch(conn,entity,1 if entity=='profile' else data.get('id'))
    if entity=='profile' and action!='update':raise ValueError('profile supports get/update only')
    if action == 'delete':
        whitelist(data, {'id'})
        record=fetch(conn,entity,data.get('id'))
        conn.execute('DELETE FROM '+table+' WHERE id=?',(record['id'],))
        return record
    if action not in {'add','update','plan'}:raise ValueError('unsupported action')
    if action=='plan' and entity!='meal':raise ValueError('plan requires meal entity')
    adding=action in {'add','plan'}
    if adding and entity in {'fridge','shop'}:
        data = dict(data, canonical_key=canonicalKey(data.get('name_json'),data.get('canonical_key')))
        field = 'icon' if entity == 'fridge' else 'emoji'
        data[field] = ingredient_emoji(data.get('name_json'), data.get(field), '🥬' if entity == 'fridge' else '🛒')
    if adding and entity=='recipe':
        data = dict(data, emoji=recipe_emoji(data.get('title_json'), data.get('category', 'main'), data.get('emoji')))
    if adding and entity=='meal':
        data = dict(data)
        data.setdefault('target_date',datetime.now(ZoneInfo(fetch(conn,'profile',1)['timezone'])).date().isoformat())
    values=validate(entity,data,adding)
    if entity=='profile':
        if 'id' in values and values['id'] != 1:raise ValueError('profile id is fixed')
        values['id']=1
    if adding:
        existing = None
        if entity in {'fridge','shop'}:
            zone = values.get('zone','fridge')
            for row in conn.execute('SELECT * FROM '+table+' ORDER BY id'):
                if (entity=='fridge' and row['zone']!=zone) or (entity=='shop' and row['done']):continue
                if canonicalKey(json.loads(row['name_json']),row['canonical_key'])==values['canonical_key']:
                    existing=dict(row);break
            if entity=='fridge':
                values.setdefault('days_left',{'fridge':3,'freezer':90,'pantry':180}.get(zone,3))
            else:values.setdefault('qty_count',1)
            if existing:
                values.pop('id',None)
                if entity=='fridge':
                    values['level']=4
                    values['qty_json']=json.dumps(merge_quantity(json.loads(existing['qty_json']),json.loads(values.get('qty_json','{"metric":"1份","imperial":"1 pack"}'))),ensure_ascii=False)
                    conn.execute("UPDATE fridge_items SET receipt_remaining_value=NULL,updated_at=datetime('now') WHERE id=?",(existing['id'],))
                else:
                    values['qty_text']=merged_shopping_spec(existing,values)
                    values['qty_count']+=existing['qty_count']
                    if values['qty_count']>100000:raise ValueError('qty_count too large')
                conn.execute('UPDATE '+table+' SET '+','.join(k+'=?' for k in values)+' WHERE id=?',list(values.values())+[existing['id']])
                return fetch(conn,entity,existing['id'])
        if entity=='meal' and values.get('recipe_id'):
            row=conn.execute('SELECT * FROM planned_meals WHERE recipe_id=? AND target_date=? AND settled=0 ORDER BY created_at,id LIMIT 1',(values['recipe_id'],values['target_date'])).fetchone()
            if row:return decode(row)
        if entity!='craving' :values.setdefault('id',uuid.uuid4().hex)
        columns=list(values)
        cursor=conn.execute('INSERT INTO '+table+' ('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')',list(values.values()))
        return fetch(conn,entity,values.get('id',cursor.lastrowid))
    record_id=values.pop('id',None)
    current=fetch(conn,entity,record_id)
    if entity=='shop' and 'qty_count' in values and 'qty_text' not in values and (current.get('qty_text') or '').startswith('合计 '):
        values['qty_text']='合计 '+scale_quantity(current['qty_text'][3:],values['qty_count']/current['qty_count'])
    if not values:raise ValueError('update requires at least one field')
    assignments=[key+'=?' for key in values]
    if entity=='fridge' and 'unit_price' in values:assignments.append('receipt_remaining_value=NULL')
    if entity=='profile' or (entity=='fridge' and 'days_left' in values):
        assignments.append("updated_at=datetime('now')")
    conn.execute('UPDATE '+table+' SET '+','.join(assignments)+' WHERE id=?',list(values.values())+[record_id])
    return fetch(conn,entity,record_id)


def finish(conn,data):
    whitelist(data,{'recipe_id','deductions','note','day_label','photo_path','plan_id','save_recipe'})
    recipe=fetch(conn,'recipe',data.get('recipe_id'))
    if 'plan_id' in data:
        plan=fetch(conn,'meal',data['plan_id'])
        if plan['settled'] or not plan['home_cook']:raise ValueError('meal already settled or not home-cooked')
        if plan['recipe_id'] is not None and plan['recipe_id']!=recipe['id']:raise ValueError('recipe does not match planned meal')
    deductions=data.get('deductions',[])
    if not isinstance(deductions,list):raise ValueError('deductions must be an array')
    seen=set(); changed=[]; saved=0
    for item in deductions:
        whitelist(item,{'id','levels'})
        key=item.get('id'); amount=item.get('levels')
        if not isinstance(key,str) or key in seen:raise ValueError('duplicate or invalid deduction id')
        seen.add(key)
        if not integer(amount) or not 1<=amount<=4:raise ValueError('deduction levels must be 1..4')
        record=fetch(conn,'fridge',key)
        if record['level']<amount:raise ValueError('insufficient inventory: '+key)
        # Preserve receipt reference price; apportion only the remaining receipt value.
        age_start=datetime.fromisoformat(record['updated_at'].replace('Z','+00:00'))
        if age_start.tzinfo is None:age_start=age_start.replace(tzinfo=timezone.utc)
        remaining=record['days_left']-(datetime.now(timezone.utc)-age_start).total_seconds()/86400
        if remaining<=2 and record['unit_price'] is not None:
            saved+=(record['receipt_remaining_value'] if record['receipt_remaining_value'] is not None else record['unit_price'])*amount/record['level']
        conn.execute("UPDATE fridge_items SET level=level-?, receipt_remaining_value=CASE WHEN unit_price IS NULL THEN NULL ELSE COALESCE(receipt_remaining_value,unit_price)*(level-?)/level END WHERE id=?",(amount,amount,key))
        changed.append(fetch(conn,'fridge',key))
    for key in {'note','day_label','photo_path'} & set(data):
        if not isinstance(data[key],str):raise ValueError(key+' must be a string')
    profile=fetch(conn,'profile',1)
    day=data.get('day_label',datetime.now(ZoneInfo(profile['timezone'])).date().isoformat())
    cursor=conn.execute('INSERT INTO meal_logs(recipe_id,title_json,day_label,note,emoji,photo_path) VALUES(?,?,?,?,?,?)',
                        (recipe['id'],json.dumps(recipe['title_json'],ensure_ascii=False),day,data.get('note',''),recipe['emoji'],data.get('photo_path')))
    if data.get('save_recipe') not in (None,False,True,0,1):raise ValueError('save_recipe must be boolean')
    if data.get('save_recipe'):conn.execute('UPDATE recipes SET is_saved=1 WHERE id=?',(recipe['id'],))
    if saved:
        # Count a calendar day once even if multiple dishes are finished that day.
        prior=conn.execute("SELECT count(*) FROM meal_logs WHERE id<>? AND substr(cooked_at,1,10)=date('now')",(cursor.lastrowid,)).fetchone()[0]
        conn.execute("UPDATE household_profile SET total_saved_amount=total_saved_amount+?, zero_waste_streak_days=zero_waste_streak_days+?, updated_at=datetime('now') WHERE id=1",(saved,0 if prior else 1))
    if 'plan_id' not in data:
        local_day=datetime.now(ZoneInfo(profile['timezone'])).date().isoformat()
        plan=conn.execute('SELECT id FROM planned_meals WHERE recipe_id=? AND target_date=? AND settled=0 ORDER BY created_at,id LIMIT 1',(recipe['id'],local_day)).fetchone()
        if plan:data['plan_id']=plan['id']
    if 'plan_id' in data:conn.execute('UPDATE planned_meals SET settled=1,meal_log_id=? WHERE id=?',(cursor.lastrowid,data['plan_id']))
    return {'meal_log':decode(conn.execute('SELECT * FROM meal_logs WHERE id=?',(cursor.lastrowid,)).fetchone()),'deductions':changed,'saved_amount':round(saved,2)}


def restock(conn,data):
    whitelist(data,{'items'})
    if not isinstance(data.get('items'),list) or not data['items']:raise ValueError('items must be a nonempty array')
    result=[]
    for item in data['items']:
        whitelist(item,FIELDS['fridge']|{'id','shop_id'})
        shopping=fetch(conn,'shop',item.get('shop_id'))
        values={k:v for k,v in item.items() if k!='shop_id'}
        values.setdefault('name_json',shopping['name_json'])
        values.setdefault('zone',shopping['target_zone'])
        values.setdefault('source','restock')
        values.setdefault('icon',shopping['emoji'])
        values.setdefault('canonical_key',shopping['canonical_key'])
        values.setdefault('qty_json',shopping_quantity(shopping))
        result.append(crud(conn,'fridge','add',values))
        conn.execute('DELETE FROM shopping_items WHERE id=?',(shopping['id'],))
    return result


def event_source():
    """The dashboard tags CLI calls it delegates; direct agent calls stay agent."""
    return 'board' if os.environ.get('KITCHEN_EVENT_SOURCE')=='board' else 'agent'


def log_event(conn, kind, text):
    """Append one short household change; only the newest EVENT_KEEP rows are kept."""
    conn.execute('INSERT INTO kitchen_events(source,kind,text) VALUES(?,?,?)',(event_source(),kind,text[:200]))
    conn.execute('DELETE FROM kitchen_events WHERE id<=(SELECT max(id) FROM kitchen_events)-?',(EVENT_KEEP,))


def household_now(conn):
    return datetime.now(ZoneInfo(fetch(conn,'profile',1)['timezone']))


def household_words(conn):
    """Language and unit system for household-facing trail text."""
    profile=fetch(conn,'profile',1)
    return ('zh' if profile['locale'].startswith('zh') else 'en'),profile['unit_system']


def localized(value, lang):
    """Read one language from a {zh,en} value, falling back to any nonempty text."""
    if isinstance(value,str):
        try:value=json.loads(value)
        except ValueError:return value.strip()
    if isinstance(value,dict):value=value.get(lang) or next((v for v in value.values() if v),'')
    return str(value or '').strip()


def phrase(kind, lang, **fields):
    templates=EVENT_TEXT['events'][kind]
    return (templates.get(lang) or templates['en']).format_map(defaultdict(str,fields))


def change_text(key, value, lang, unit):
    rule=EVENT_TEXT['changes'].get(key)
    if key=='qty_json':
        try:value=json.loads(value).get(unit) or json.loads(value).get('metric')
        except (ValueError,AttributeError):pass
    elif key=='hard_restrictions_json':value=EVENT_TEXT['join'][lang].join(value if isinstance(value,list) else [str(value)])
    elif key.endswith('_json'):value=localized(value,lang)
    elif key=='zone':value=EVENT_TEXT['zones'].get(value,{}).get(lang,value)
    if rule is None:return key+'='+json.dumps(value,ensure_ascii=False)[:40]
    if 'true' in rule:rule=rule['true'] if value else rule['false']
    return rule[lang].format_map(defaultdict(str,{'value':value,'zone':value}))


def changes_text(changes, lang, unit):
    return EVENT_TEXT['join'][lang].join(change_text(key,value,lang,unit) for key,value in changes.items() if key!='id')


def names_text(names, lang):
    shown=names[:5]
    if not shown:return ''
    return EVENT_TEXT['names'][lang].format(names=EVENT_TEXT['join'][lang].join(shown)+('…' if len(names)>len(shown) else ''))


def log_change(conn, entity, action, data, result):
    """Trail this write for the next snapshot. Reads, private cravings and profile flags stay out."""
    if action in {'list','get'} or entity in {'profile','craving'}:return
    lang,unit=household_words(conn)
    text=lambda kind,**fields:log_event(conn,kind,phrase(kind,lang,**fields))
    rows=result if isinstance(result,list) else [result]
    name=lambda row:localized(row.get('title_json') or row.get('name_json'),lang)
    if entity=='cook-finish':text('cook_finish',name=localized(result['meal_log']['title_json'],lang))
    elif entity in {'fridge','shop'}:
        if action=='add':
            if entity=='fridge':
                zone=data.get('zone','fridge');amount=localized(data.get('qty_json'),unit)
                text('fridge_add',zone=EVENT_TEXT['zones'][zone][lang],name=localized(data['name_json'],lang),qty=' ×'+amount if amount else '')
            else:text('shop_add',name=localized(data['name_json'],lang),qty=' ×'+str(data.get('qty_count',1)))
        elif action=='batch-add':text('fridge_batch_add',count=len(rows),names=names_text([name(row) for row in rows],lang))
        elif action=='restock':text('restock',count=len(rows),names=names_text([name(row) for row in rows],lang))
        elif action=='update':text(entity+'_update',name=name(result),changes=changes_text(data,lang,unit))
        elif action=='delete':text(entity+'_delete',name=name(result))
    elif entity=='meal':
        title=name(fetch(conn,'recipe',result['recipe_id'])) if result['recipe_id'] else result['note']
        text('plan_'+{'plan':'add','delete':'remove'}.get(action,'update'),name=title)
    elif entity=='recipe':
        if action in {'add','delete'}:text('recipe_'+action,name=name(result))
    elif entity=='diner':
        if action=='update':text('diner_update',name=name(result),changes=changes_text(data,lang,unit))
        else:text('diner_'+action,name=name(result))


def aged_days_left(row, now=None):
    """fridge_items.days_left is anchored to updated_at; report what is actually left."""
    anchor=datetime.fromisoformat(row['updated_at'].replace('Z','+00:00'))
    if anchor.tzinfo is None:anchor=anchor.replace(tzinfo=timezone.utc)
    return row['days_left']-max(0,((now or datetime.now(timezone.utc))-anchor).days)


def active_notes(conn):
    """Notes still on the fridge door: pinned, or not yet past their household-local expiry."""
    return conn.execute('SELECT * FROM kitchen_notes WHERE pinned=1 OR expires_on>? ORDER BY pinned DESC,created_at DESC,rowid DESC',
                        (household_now(conn).date().isoformat(),)).fetchall()


def purge_notes(conn, today):
    """Expired notes are torn off for good, so the door never gathers dust."""
    conn.execute('DELETE FROM kitchen_notes WHERE pinned=0 AND (expires_on IS NULL OR expires_on<=?)',(today.isoformat(),))


def add_note(conn, data, today):
    whitelist(data, NOTE_FIELDS)
    data = dict(data)
    if 'scope' in data:
        if data['scope'] not in {'temp','long'}:raise ValueError('scope must be temp or long')
        if 'pinned' in data:raise ValueError('pass either scope or pinned')
        data['pinned'] = data.pop('scope') == 'long'
    if 'expires_at' in data:
        if {'expires_on','days'} & set(data):raise ValueError('pass either expires_at, expires_on or days')
        value = data.pop('expires_at')
        if value is None:
            if data.get('pinned') is False:raise ValueError('temp notes must expire')
            data['pinned'] = True
        else:
            try:
                valid = isinstance(value,str) and date.fromisoformat(value).isoformat() == value
            except ValueError:valid = False
            if not valid:raise ValueError('expires_at must be YYYY-MM-DD')
            data['expires_on'] = (date.fromisoformat(value)+timedelta(days=1)).isoformat()
    content=data.get('content')
    if not isinstance(content,str) or not content.strip():raise ValueError('content must be a nonempty string')
    content=content.strip()
    if len(content)>NOTE_MAX_LEN:raise ValueError('content must be at most %d characters'%NOTE_MAX_LEN)
    pinned=data.get('pinned',False)
    if pinned not in (0,1) or not isinstance(pinned,(bool,int)):raise ValueError('pinned must be 0 or 1')
    if pinned and {'expires_on','days'}&set(data):raise ValueError('a pinned note cannot expire')
    if 'expires_on' in data and 'days' in data:raise ValueError('pass either expires_on or days')
    if pinned:expires=None
    elif 'expires_on' in data:
        expires=data['expires_on']
        try:valid=isinstance(expires,str) and date.fromisoformat(expires).isoformat()==expires
        except ValueError:valid=False
        if not valid:raise ValueError('expires_on must be YYYY-MM-DD')
        if date.fromisoformat(expires)<=today:raise ValueError('expires_on must be a future date')
    elif 'days' in data:
        if not integer(data['days']) or not 1<=data['days']<=NOTE_MAX_DAYS:raise ValueError('days must be an integer 1..%d'%NOTE_MAX_DAYS)
        expires=(today+timedelta(days=data['days'])).isoformat()
    else:expires=(today+timedelta(days=3)).isoformat()
    for row in active_notes(conn):
        if row['content']==content:return dict(row)
    note_id=uuid.uuid4().hex
    conn.execute('INSERT INTO kitchen_notes(id,content,pinned,expires_on,source) VALUES(?,?,?,?,?)',(note_id,content,int(pinned),expires,event_source()))
    lang,_=household_words(conn)
    log_event(conn,'note_add',phrase('note_add',lang,name=content))
    return dict(conn.execute('SELECT * FROM kitchen_notes WHERE id=?',(note_id,)).fetchone())


def notes(conn, action, data):
    """Fridge-door sticky notes shared with the dashboard: list, add and delete (tear off)."""
    object_payload(data)
    if action not in {'list','add','delete'}:raise ValueError('unsupported action')
    today=household_now(conn).date()
    purge_notes(conn,today)
    if action=='list':
        whitelist(data,set())
        return [dict(row) for row in active_notes(conn)]
    if action=='add':return add_note(conn,data,today)
    whitelist(data,{'id'})
    row=conn.execute('SELECT * FROM kitchen_notes WHERE id=?',(data.get('id'),)).fetchone()
    if row is None:raise ValueError('record not found')
    conn.execute('DELETE FROM kitchen_notes WHERE id=?',(row['id'],))
    lang,_=household_words(conn)
    log_event(conn,'note_remove',phrase('note_remove',lang,name=row['content']))
    return dict(row)


class SequenceError(ValueError):
    def __init__(self, problems):
        self.problems = problems
        super().__init__('；'.join(problems))


def ordered_sequence(payload):
    """Chronological order, including payloads stored before normalization: cook entries by start
    time; a prep entry goes right before the first cook entry written after it (a prep written last
    goes before its own dish's first cook), so prep done during a hands-off step stays in place."""
    steps = payload['steps']
    cooks = sorted((i for i, s in enumerate(steps) if 'step' in s), key=lambda i: steps[i]['at'])
    place = {old: n for n, old in enumerate(cooks)}
    def anchor(p):
        after = [place[i] for i in range(p + 1, len(steps)) if i in place]
        if after:
            return min(after)
        dish = steps[p]['dish']
        return next((n for n, old in enumerate(cooks) if steps[old]['dish'] == dish), len(cooks))
    anchors = {p: anchor(p) for p, s in enumerate(steps) if 'prep' in s}
    out = []
    for n, old in enumerate(cooks):
        out += [steps[p] for p in sorted(anchors) if anchors[p] == n]
        out.append(steps[old])
    out += [steps[p] for p in sorted(anchors) if anchors[p] == len(cooks)]
    return {**payload, 'steps': out}


def sequence_context(conn):
    today = household_now(conn).date().isoformat()
    lang, _ = household_words(conn)
    dishes = []
    for row in conn.execute('SELECT p.id AS plan_id,r.* FROM planned_meals p JOIN recipes r ON r.id=p.recipe_id WHERE p.target_date=? AND p.settled=0 ORDER BY p.created_at,p.rowid', (today,)):
        r = decode(row)
        steps = r['steps_json']
        if not isinstance(steps, list) or not steps: continue
        dishes.append({'planId':r['plan_id'], 'recipeId':r['id'], 'title':localized(r['title_json'],lang),
                       'totalMinutes':r['timer_min'], 'prepList':r['prep_list_json'],
                       'steps':[{'i':i,'title':localized(s.get('title',{}),lang),'desc':localized(s.get('desc',{}),lang)} for i,raw_step in enumerate(steps) for s in [raw_step if isinstance(raw_step,dict) else {}]]})
    signature = None
    if len(dishes) >= 2:
        import hashlib
        signature = hashlib.sha256((today+'|'+';'.join(sorted(d['planId']+':'+d['recipeId'] for d in dishes))).encode()).hexdigest()
    row = conn.execute('SELECT * FROM cook_sequences WHERE target_date=?',(today,)).fetchone()
    state = 'none' if not signature else 'missing' if row is None else 'stale' if row['signature'] != signature else row['state']
    return {'date':today,'signature':signature,'state':state,'reason':row['reason'] if row and state=='failed' else None,
            'dishes':dishes,'order':ordered_sequence(json.loads(row['payload_json'])) if row and state=='ready' and row['payload_json'] else None}


def normalize_sequence(payload, dishes):
    """The only validator for both chat and board writers; never stores recipe prose."""
    problems = []
    def problem(text): problems.append(text)
    def number(value, label):
        if isinstance(value,str) and re.fullmatch(r'[+-]?\d+',value.strip()):value=int(value)
        if not integer(value):problem(label+'必须是整数');return None
        return value
    def text(value, limit):
        if value is None:return None
        if not isinstance(value,str):problem('说明必须是文字');return None
        return ''.join(c for c in value if not unicodedata.category(c).startswith('C'))[:limit]
    if not isinstance(payload,dict):raise SequenceError(['顺序必须是 JSON 对象'])
    if number(payload.get('v'),'v') != 1:problem('v 必须是 1')
    total=number(payload.get('totalMinutes'),'总分钟数')
    refs={d['planId']:d for d in dishes};seen={k:[] for k in refs};cooks={k:[] for k in refs}
    steps=[];out_dishes=[]
    raw_steps=payload.get('steps');raw_dishes=payload.get('dishes')
    if not isinstance(raw_steps,list):problem('steps 必须是列表');raw_steps=[]
    if not isinstance(raw_dishes,list):problem('dishes 必须是列表');raw_dishes=[]
    for i,s in enumerate(raw_steps):
        label=f'第 {i+1} 条：'
        if not isinstance(s,dict):problem(label+'必须是对象');continue
        dish=s.get('dish')
        if not isinstance(dish,str) or dish not in refs:problem(label+'不是今晚的出单 id');continue
        count=len(refs[dish]['steps']);out={'dish':dish}
        if ('prep' in s)==('step' in s):problem(label+'prep 和 step 必须且只能选一个');continue
        if 'prep' in s:
            values=s['prep']
            if not isinstance(values,list) or not values:problem(label+'prep 必须是非空步骤列表');values=[]
            values=[number(x,label+'步骤序号') for x in values]
            if None not in values and values!=sorted(values):problem(label+'备菜步骤序号必须升序')
            out['prep']=values
        else:
            values=[number(s.get('step'),label+'步骤序号')]
            out.update(step=values[0],at=number(s.get('at'),label+'at'),handsOff=s.get('handsOff'))
            if not isinstance(out['handsOff'],bool):problem(label+'handsOff 必须是布尔值')
            if out['at'] is not None and out['at']<0:problem(label+'at 不能为负数')
            cooks[dish].append(out)
        for v in values:
            if v is None or not 0<=v<count:problem(label+'步骤序号超界')
            seen[dish].append(v)
        minutes=number(s['minutes'],label+'minutes') if s.get('minutes') is not None else None
        if minutes is not None and not 0<=minutes<=600:problem(label+'minutes 必须在 0…600')
        out.update(minutes=minutes,note=text(s.get('note'),30));steps.append(out)
    dish_seen=[]
    for i,d in enumerate(raw_dishes):
        label=f'菜品 {i+1}：'
        if not isinstance(d,dict):problem(label+'必须是对象');continue
        dish=d.get('dish')
        if not isinstance(dish,str) or dish not in refs:problem(label+'不是今晚的出单 id');continue
        dish_seen.append(dish)
        start=number(d.get('start'),label+'start');finish=number(d.get('finish'),label+'finish')
        if cooks[dish]:start=cooks[dish][0]['at']
        if start is not None and finish is not None and not 0<=start<finish:problem(label+'需要 0 ≤ start < finish')
        if not isinstance(d.get('canWait'),bool):problem(label+'canWait 必须是布尔值')
        for c in cooks[dish]:
            if c['at'] is not None and finish is not None and c['at']>=finish:problem(label+'下锅 at 必须小于 finish')
        out_dishes.append({'dish':dish,'start':start,'finish':finish,'canWait':d.get('canWait')})
    for key,d in refs.items():
        if dish_seen.count(key)!=1:problem(d['title']+'必须在 dishes 中恰好出现一次')
        if sorted(x for x in seen[key] if x is not None)!=list(range(len(d['steps']))):problem(d['title']+'步骤必须覆盖一次，不能重复或遗漏')
        chain=cooks[key]
        if not chain:problem(d['title']+'至少需要一个下锅条目')
        else:
            ids=[c['step'] for c in chain];ats=[c['at'] for c in chain]
            if None not in ids and ids!=sorted(ids):problem(d['title']+'下锅步骤序号必须升序')
            if None not in ats and ats!=sorted(ats):problem(d['title']+'下锅时间不能倒退')
            if ids[-1]!=len(d['steps'])-1:problem(d['title']+'最后一步必须是下锅出锅步骤')
    finishes=[d['finish'] for d in out_dishes if d['finish'] is not None]
    if finishes:total=max(finishes)
    if total is None or not 1<=total<=600:problem('总分钟数必须在 1…600')
    summary=text(payload.get('summary'),60)
    if problems:raise SequenceError(problems)
    return ordered_sequence({'v':1,'totalMinutes':total,'summary':summary,'steps':steps,'dishes':out_dishes})


def sequences(conn, action, data):
    whitelist(data, set() if action=='get' else {'signature','via','payload'})
    context=sequence_context(conn)
    if action=='get':return context
    if action!='set':raise ValueError('unsupported action')
    if 'signature' in data and data['signature']!=context['signature']:raise SequenceError(['stale：今晚出单已经变了，请重新 sequence get'])
    if not context['signature']:raise SequenceError(['先加两道菜，小咕噜才能排'])
    via=data.get('via','agent')
    if via not in {'agent','board'}:raise ValueError('via must be agent or board')
    row=conn.execute('SELECT * FROM cook_sequences WHERE target_date=?',(context['date'],)).fetchone()
    if via=='board' and row and row['signature']==context['signature'] and row['state']=='ready' and row['via']=='agent':
        return {'state':'ready','superseded':True,'order':context['order']}
    order=normalize_sequence(data.get('payload'),context['dishes'])
    conn.execute('DELETE FROM cook_sequences WHERE target_date<?',(context['date'],))
    conn.execute("INSERT INTO cook_sequences(target_date,state,signature,via,payload_json) VALUES(?,'ready',?,?,?) ON CONFLICT(target_date) DO UPDATE SET state='ready',signature=excluded.signature,via=excluded.via,payload_json=excluded.payload_json,reason=NULL,updated_at=datetime('now')",(context['date'],context['signature'],via,json.dumps(order,ensure_ascii=False,separators=(',',':'))))
    return {'state':'ready','order':order}


def compact_cook_order(conn):
    context=sequence_context(conn);out={'state':context['state']}
    if context['state']=='failed':out['reason']=context['reason']
    if context['state']!='ready':return out
    p=context['order'];out.update(total=p['totalMinutes'],summary=p['summary'],steps=[])
    refs={d['planId']:d for d in context['dishes']}
    for i,s in enumerate(p['steps']):
        d=refs[s['dish']];prep='prep' in s;indexes=s['prep'] if prep else [s['step']]
        title='、'.join(d['steps'][j]['title'] for j in indexes)
        timing=(f"（{s['minutes']} 分钟）" if s.get('minutes') is not None else '') if prep else f"（第 {s['at']} 分钟）"
        line=f"{i+1} {d['title']} · {'备菜' if prep else '下锅'} {title}{timing}"
        out['steps'].append(line)
        if len(json.dumps(out,ensure_ascii=False))>690:
            out['steps'].pop();out['steps'].append('…');break
    return out


def snapshot(conn):
    """One compact, consistent view of the live kitchen; the agent reads it before answering."""
    with conn:
        if not conn.in_transaction:conn.execute('BEGIN')
        profile=fetch(conn,'profile',1)
        lang,unit=('zh' if profile['locale'].startswith('zh') else 'en'),profile['unit_system']
        now=datetime.now(ZoneInfo(profile['timezone']));today=now.date().isoformat()
        fridge,empty=[],[]
        for row in conn.execute('SELECT * FROM fridge_items ORDER BY rowid'):
            row=dict(row)
            if not row['level']:empty.append(localized(row['name_json'],lang));continue
            try:qty=json.loads(row['qty_json']).get(unit)
            except (ValueError,AttributeError):qty=None
            fridge.append({'id':row['id'],'name':localized(row['name_json'],lang),'zone':EVENT_TEXT['zones'][row['zone']][lang],
                           'level':row['level'],'qty':qty,'days_left':aged_days_left(row)})
        titles={r['id']:r['title_json'] for r in conn.execute('SELECT id,title_json FROM recipes')}
        plan=[{'recipe_id':p['recipe_id'],'title':localized(titles[p['recipe_id']],lang) if p['recipe_id'] in titles else None,'note':p['note']}
              for p in conn.execute('SELECT * FROM planned_meals WHERE target_date=? AND settled=0 ORDER BY created_at,rowid',(today,))]
        shopping,bought=[],[]
        for row in conn.execute('SELECT * FROM shopping_items ORDER BY rowid'):
            name=localized(row['name_json'],lang)
            if row['done']:bought.append(name)
            else:shopping.append({'id':row['id'],'name':name,'qty_count':row['qty_count'],'qty_text':row['qty_text']})
        diners=[{'name':localized(d['name_json'],lang),'active':bool(d['active']),'hard_restrictions':json.loads(d['hard_restrictions_json']),
                 'favorites':json.loads(d['favorites_json'])} for d in conn.execute('SELECT * FROM family_members ORDER BY rowid')]
        door=[{'id':n['id'],'content':n['content'],'pinned':bool(n['pinned']),'expires_on':n['expires_on'],'source':n['source'],'scope':n['scope'],'expires_at':n['expires_at']} for n in active_notes(conn)]
        stamp=lambda value:datetime.strptime(value,'%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc).astimezone(now.tzinfo).strftime('%Y-%m-%d %H:%M')
        events=[{'at':stamp(e['created_at']),'source':e['source'],'kind':e['kind'],'text':e['text']} for e in conn.execute('SELECT * FROM kitchen_events ORDER BY id DESC')]
        return {'generated_at':now.strftime('%Y-%m-%d %H:%M'),'timezone':profile['timezone'],'today':today,
                'profile':{'onboarded':bool(profile['onboarded']),'locale':profile['locale'],'unit_system':unit,'auto_dish_image':bool(profile['auto_dish_image'])},
                'diners':diners,'fridge':fridge,'empty':empty,'today_plan':plan,'cook_order':compact_cook_order(conn),'shopping':shopping,'shopping_bought':bought,
                'notes':door,'recent_changes':events,'shopping_pending':shopping,'active_notes':door,
                'recent_liveware_events':[dict(e) for e in conn.execute('SELECT * FROM kitchen_events ORDER BY id DESC LIMIT 10')]}


def dispatch(conn, entity, action, data):
    """One invocation is one transaction; validation failures roll back all writes."""
    if entity not in TABLES and entity not in {'cook-finish','note','sequence'}:raise ValueError('unsupported entity')
    with conn:
        if not conn.in_transaction:conn.execute('BEGIN IMMEDIATE')
        if entity=='sequence':return sequences(conn,action,data)
        if entity=='note':return notes(conn,action,data)
        if entity=='cook-finish':result=finish(conn,data)
        elif entity=='fridge' and action=='batch-add':
            items=data.get('items') if isinstance(data,dict) else data
            if not isinstance(items,list) or not items:raise ValueError('batch must be a nonempty array')
            result=[crud(conn,entity,'add',item) for item in items]
        elif entity=='shop' and action=='restock':result=restock(conn,data)
        else:result=crud(conn,entity,action,data)
        log_change(conn,entity,action,data,result)
        return result


MAX_DISH_IMAGE = 10 * 1024 * 1024

def basic_seasoning(item):
    names = item.get('name', item.get('name_json', item)) if isinstance(item, dict) else item
    texts = names.values() if isinstance(names, dict) else [names]
    clean = lambda x: re.sub(r'[\s_-]+', '', unicodedata.normalize('NFKC', str(x)).lower())
    aliases = json.loads((SCHEMA.parent/'basic-seasonings.json').read_text())
    return next((key for key, values in aliases.items() if any(clean(t) == clean(a) for t in texts for a in values)), None)

def recipe_match_info(recipe, stock):
    have, missing = [], []
    for ing in recipe.get('ingredients', recipe.get('ingredients_json', [])):
        basic = basic_seasoning(ing)
        matches = [x for x in stock if (basic and basic_seasoning(x) == basic) or canonicalKey(x.get('name', x.get('name_json')), x.get('canonical_key')) == canonicalKey(ing.get('name'), ing.get('id'))]
        if basic and not any(x.get('level') == 0 for x in matches):
            have.append({**ing, 'pantryBasic': True})
        elif not (basic and any(x.get('level') == 0 for x in matches)) and any(x.get('level', 0) > 0 for x in matches):
            have.append(ing)
        else:
            missing.append(ing)
    return {'haveList': have, 'missingList': missing, 'ready': not missing}

def save_image(conn, recipe_id, source):
    """Reuse the pinned public downloader; only validated bytes reach private storage."""
    if not isinstance(recipe_id, str) or not re.fullmatch(r'[a-zA-Z0-9_-]+', recipe_id):
        raise ValueError('invalid recipe identifier')
    fetch(conn, 'recipe', recipe_id)
    if not isinstance(source, str) or not source: raise ValueError('image source required')
    if source.startswith(('http://', 'https://')):
        from scrape_recipe import fetch as download, bounded_call
        content, _, _ = bounded_call(lambda: download(source, limit=MAX_DISH_IMAGE, timeout=15), 20)
    else:
        source_path = Path(source)
        if not source_path.is_file(): raise ValueError('image source must be an existing regular file')
        if source_path.stat().st_size > MAX_DISH_IMAGE: raise ValueError('image exceeds 10 MiB')
        with source_path.open('rb') as handle: content = handle.read(MAX_DISH_IMAGE + 1)
    if len(content) > MAX_DISH_IMAGE: raise ValueError('image exceeds 10 MiB')
    if content.startswith(b'\x89PNG\r\n\x1a\n') and len(content) >= 24 and content[12:16] == b'IHDR': ext = 'png'
    elif content.startswith(b'\xff\xd8\xff') and content.endswith(b'\xff\xd9'): ext = 'jpg'
    elif len(content) >= 16 and content[:4] == b'RIFF' and content[8:12] == b'WEBP' and content[12:16] in (b'VP8 ', b'VP8L', b'VP8X'): ext = 'webp'
    else: raise ValueError('valid PNG/JPEG/WebP image required')
    folder = Path(conn.execute('PRAGMA database_list').fetchone()[2]).parent/'dish-images'
    if folder.is_symlink(): raise ValueError('image directory must not be a symbolic link')
    folder.mkdir(mode=0o700, exist_ok=True); folder.chmod(0o700)
    filename = recipe_id + '.' + ext
    import tempfile
    fd, temporary = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, 'wb') as handle:
            os.fchmod(handle.fileno(), 0o600); handle.write(content)
        os.replace(temporary, folder/filename)
    finally:
        if os.path.exists(temporary): os.unlink(temporary)
    with conn:
        conn.execute('UPDATE recipes SET asset_key=? WHERE id=?', ('custom:'+filename, recipe_id))
    return {'ok': True, 'recipe_id': recipe_id, 'asset_key': 'custom:'+filename, 'url': '/api/dish-images/'+filename}


def main(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    conn=None
    try:
        if not args:raise ValueError('usage: kitchen_db.py ENTITY ACTION [JSON|-] or kitchen_db.py snapshot')
        entity=args.pop(0)
        action=None if entity in {'cook-finish','snapshot'} else (args.pop(0) if args else 'get')
        if entity=='snapshot':
            if args:raise ValueError('snapshot takes no arguments')
            conn=connect();result=snapshot(conn)
            print(json.dumps({'ok':True,'data':result},ensure_ascii=False,allow_nan=False));return 0
        if entity=='recipe' and action=='save-image':
            if len(args)==2: data={'recipe_id':args[0], 'source':args[1]}
            else:
                raw=args[0] if args else '-'
                data=json.loads(sys.stdin.read(1048577) if raw=='-' else raw)
            conn=connect()
            result=save_image(conn, data.get('recipe_id',data.get('id')), data.get('source',data.get('source_url_or_local_path',data.get('url',data.get('path')))))
            print(json.dumps(result,ensure_ascii=False)); return 0
        if len(args)>1:raise ValueError('pass JSON as a single argument or use stdin')
        raw=args[0] if args else ('-' if not sys.stdin.isatty() else '{}')
        if raw=='-':raw=sys.stdin.read(1048577) or '{}'
        if len(raw)>1048576:raise ValueError('payload exceeds 1 MiB')
        data=json.loads(raw,parse_constant=lambda x: (_ for _ in ()).throw(ValueError('nonfinite JSON number')))
        conn=connect()
        result=dispatch(conn,entity,action,data)
        print(json.dumps({'ok':True,'data':result},ensure_ascii=False,allow_nan=False))
        return 0
    except (ValueError,TypeError,sqlite3.Error,OSError,TimeoutError) as exc:
        print(json.dumps({'ok':False,'error':str(exc),**({'problems':exc.problems} if isinstance(exc,SequenceError) else {})},ensure_ascii=False))
        return 1
    finally:
        if conn is not None:conn.close()

if __name__=='__main__':sys.exit(main())
