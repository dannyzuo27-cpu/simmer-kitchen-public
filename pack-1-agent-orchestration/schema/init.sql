-- ChefClaw Global Kitchen Steward — Shared SQLite Schema (WAL Mode)
-- Shared by Hermes Agent CLI tools AND Liveware Dashboard HTTP server.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

-- 1. Household Global Profile (Single Row id=1)
CREATE TABLE IF NOT EXISTS household_profile (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  auto_dish_image INTEGER NOT NULL DEFAULT 1,
  onboarded INTEGER NOT NULL DEFAULT 0,
  kitchen_name_json TEXT NOT NULL DEFAULT '{"zh":"小咕噜的厨房","en":"Simmer Kitchen"}',
  locale TEXT NOT NULL DEFAULT 'zh-CN',
  timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
  unit_system TEXT NOT NULL DEFAULT 'metric', -- 'metric' | 'imperial'
  currency_symbol TEXT NOT NULL DEFAULT '¥',
  postal_code TEXT DEFAULT '',                -- For future PriceProvider / Kroger API
  appliances_json TEXT NOT NULL DEFAULT '["stovetop","oven"]',
  appliance_quirks_json TEXT NOT NULL DEFAULT '{}', -- e.g. {"oven_offset_c":-10,"sweetness_scale":0.8}
  near_festival INTEGER NOT NULL DEFAULT 0,
  holiday_region TEXT NOT NULL DEFAULT 'all', -- 'all' | 'cn' | 'west'
  festival_index INTEGER NOT NULL DEFAULT 0,
  thaw_note_text TEXT DEFAULT '',
  thaw_checked INTEGER NOT NULL DEFAULT 0,
  zero_waste_streak_days INTEGER NOT NULL DEFAULT 0,
  total_saved_amount REAL NOT NULL DEFAULT 0.0,
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT OR IGNORE INTO household_profile (id) VALUES (1);

-- 2. Family Members & Favorites (Complete CRUD)
CREATE TABLE IF NOT EXISTS family_members (
  id TEXT PRIMARY KEY,
  clawchat_user_id TEXT DEFAULT NULL,
  name_json TEXT NOT NULL,                    -- {"zh":"老公","en":"Alex"}
  role_json TEXT NOT NULL DEFAULT '{"zh":"均衡饮食","en":"Balanced Diet"}',
  emoji TEXT NOT NULL DEFAULT '🧑🏻',
  bg_class TEXT NOT NULL DEFAULT 'bg-orange-100',
  active INTEGER NOT NULL DEFAULT 1,          -- 1 = eating at home tonight
  hard_restrictions_json TEXT NOT NULL DEFAULT '[]', -- ["gluten_free","halal","kosher","vegan","nut_allergy"]
  favorites_json TEXT NOT NULL DEFAULT '[]',  -- ["烤鸡腿","嫩豆腐"]
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 3. Fridge & Pantry Items (3 Zones + Low-Stock Staples)
CREATE TABLE IF NOT EXISTS fridge_items (
  id TEXT PRIMARY KEY,
  canonical_key TEXT NOT NULL,                -- Normalized key matching recipe ingredients (e.g. "chicken", "spinach")
  name_json TEXT NOT NULL,                    -- {"zh":"小菠菜","en":"Spinach"}
  icon TEXT NOT NULL DEFAULT '🥬',
  asset_key TEXT DEFAULT NULL,                -- Optional mapped image path in public/assets/ingredients/
  zone TEXT NOT NULL DEFAULT 'fridge',        -- 'fridge' | 'freezer' | 'pantry' | 'low'
  shelf TEXT NOT NULL DEFAULT 'mid',          -- 'top' | 'mid' | 'freeze' | 'pantry'
  level INTEGER NOT NULL DEFAULT 4 CHECK (level BETWEEN 0 AND 4),
  qty_json TEXT NOT NULL DEFAULT '{"metric":"1份","imperial":"1 pack"}',
  days_left INTEGER NOT NULL DEFAULT 5,
  receipt_remaining_value REAL DEFAULT NULL, -- Remaining receipt value for proportional settlement
  unit_price REAL DEFAULT NULL,               -- Captured from user receipt OCR
  is_specialty_herb INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL DEFAULT 'manual',      -- 'receipt_ocr' | 'voice' | 'restock' | 'manual'
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_fridge_zone ON fridge_items(zone);
CREATE INDEX IF NOT EXISTS idx_fridge_canonical ON fridge_items(canonical_key);

-- 4. Unified Recipe Vault (Main + Dessert + Festival)
CREATE TABLE IF NOT EXISTS recipes (
  id TEXT PRIMARY KEY,
  category TEXT NOT NULL DEFAULT 'main',      -- 'main' | 'dessert' | 'festival'
  mood TEXT NOT NULL DEFAULT 'rescue',        -- 'rescue' | 'fast' | 'light' | 'hearty'
  region TEXT NOT NULL DEFAULT 'all',         -- 'all' | 'cn' | 'west'
  fest_id TEXT DEFAULT NULL,                  -- 'cny' | 'qingming' | 'midautumn' | 'xmas' | 'halloween' | 'thanksgiving'
  days_to_fest INTEGER DEFAULT NULL,
  badge_json TEXT DEFAULT NULL,
  skin_name_json TEXT DEFAULT NULL,
  fx_emojis_json TEXT DEFAULT NULL,
  title_json TEXT NOT NULL,
  tag_json TEXT NOT NULL DEFAULT '{"zh":"家常菜","en":"Home Dish"}',
  emoji TEXT NOT NULL DEFAULT '🍲',
  asset_key TEXT DEFAULT NULL,                -- Optional mapped cover image in public/assets/dishes/
  time_str TEXT NOT NULL DEFAULT '20m',
  timer_min INTEGER NOT NULL DEFAULT 15,
  source TEXT NOT NULL DEFAULT 'Built-in',
  source_url TEXT DEFAULT NULL,
  bento_json TEXT DEFAULT NULL,               -- {"veg":40,"pro":35,"carb":25}
  sweetness INTEGER DEFAULT NULL,             -- 0-100 for dessert
  kcal TEXT DEFAULT NULL,                     -- e.g. "118 kcal"
  safe_note_json TEXT NOT NULL DEFAULT '{"zh":"","en":""}',
  fav_keywords_json TEXT NOT NULL DEFAULT '[]',
  votes_json TEXT NOT NULL DEFAULT '[]',
  ingredients_json TEXT NOT NULL DEFAULT '[]',-- [{"id":"chicken","name":{"zh":"鸡腿肉","en":"Chicken"},"qty":{"metric":"600g","imperial":"1.3 lb"}}]
  adapted_json TEXT NOT NULL DEFAULT '{"zh":"","en":""}',
  orig_json TEXT NOT NULL DEFAULT '{"zh":"","en":""}',
  house_calibration_json TEXT NOT NULL DEFAULT '{}', -- Learned family taste/temp tweaks
  prep_list_json TEXT NOT NULL DEFAULT '[]',
  anti_fail_json TEXT DEFAULT NULL,
  steps_json TEXT NOT NULL DEFAULT '[]',
  prep_flags_json TEXT NOT NULL DEFAULT '[]', -- ["thaw_12h","soak_2h"]
  is_saved INTEGER NOT NULL DEFAULT 1,        -- 1=saved private/starter, 0=AI rescue candidate
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_recipes_cat ON recipes(category);

-- 5. Thermal Grocery Ticket (Shopping Items)
CREATE TABLE IF NOT EXISTS shopping_items (
  id TEXT PRIMARY KEY,
  canonical_key TEXT DEFAULT NULL,
  qty_count INTEGER NOT NULL DEFAULT 1,
  qty_text TEXT DEFAULT NULL,
  name_json TEXT NOT NULL,
  emoji TEXT NOT NULL DEFAULT '🛒',
  note_json TEXT NOT NULL DEFAULT '{"zh":"手动加购","en":"Manual add"}',
  done INTEGER NOT NULL DEFAULT 0,
  target_zone TEXT NOT NULL DEFAULT 'fridge', -- 'fridge' | 'pantry'
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 6. Meal Logs (This Week's Polaroids)
CREATE TABLE IF NOT EXISTS meal_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  recipe_id TEXT REFERENCES recipes(id) ON DELETE SET NULL,
  title_json TEXT NOT NULL,
  day_label TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  emoji TEXT NOT NULL DEFAULT '🍲',
  photo_path TEXT DEFAULT NULL,
  rot_class TEXT NOT NULL DEFAULT 'rotate-1',
  cooked_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 7. Secret Cravings (ClawChat Private DM -> Blame-Free Group Decision)
CREATE TABLE IF NOT EXISTS secret_cravings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  clawchat_user_id TEXT NOT NULL,
  craving_text TEXT NOT NULL,
  target_date TEXT NOT NULL,                  -- YYYY-MM-DD
  fulfilled INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- No-Agent reservations: one merged wake-up counts as one proactive message.
CREATE TABLE IF NOT EXISTS proactive_state (
 id INTEGER PRIMARY KEY CHECK(id=1), unanswered INTEGER NOT NULL DEFAULT 0);
INSERT OR IGNORE INTO proactive_state(id) VALUES(1);
CREATE TABLE IF NOT EXISTS proactive_deliveries (
 id INTEGER PRIMARY KEY AUTOINCREMENT, emitted_at TEXT NOT NULL,
 categories_json TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_proactive_emitted ON proactive_deliveries(emitted_at);

-- Household-local menu, shared with the agent CLI.
CREATE TABLE IF NOT EXISTS planned_meals (
 id TEXT PRIMARY KEY, recipe_id TEXT REFERENCES recipes(id) ON DELETE SET NULL,
 target_date TEXT NOT NULL, home_cook INTEGER NOT NULL DEFAULT 1,
 settled INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '',
 meal_log_id INTEGER REFERENCES meal_logs(id) ON DELETE SET NULL,
 created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE INDEX IF NOT EXISTS idx_planned_date ON planned_meals(target_date,settled);

-- Recent household changes shared by the agent and the dashboard. Both runtimes
-- append one short line per write and keep only the newest 30 rows.
CREATE TABLE IF NOT EXISTS kitchen_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 source TEXT NOT NULL DEFAULT 'agent',       -- 'board' (Liveware) | 'agent' (ClawChat)
 kind TEXT NOT NULL,                         -- 'fridge_add' | 'plan_add' | 'note_remove' | ...
 text TEXT NOT NULL,                         -- One short household-language line
 action TEXT GENERATED ALWAYS AS (kind) VIRTUAL,
 summary TEXT GENERATED ALWAYS AS (text) VIRTUAL,
 created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Fridge-door sticky notes shared by chat and dashboard. A pinned note stays until
-- torn off; others leave the door once the household-local date reaches expires_on.
CREATE TABLE IF NOT EXISTS kitchen_notes (
 id TEXT PRIMARY KEY,
 content TEXT NOT NULL,
 pinned INTEGER NOT NULL DEFAULT 0,
 expires_on TEXT DEFAULT NULL,               -- 'YYYY-MM-DD', first day the note is gone
 scope TEXT GENERATED ALWAYS AS (CASE WHEN pinned=1 THEN 'long' ELSE 'temp' END) VIRTUAL,
 expires_at TEXT GENERATED ALWAYS AS (CASE WHEN pinned=1 THEN NULL ELSE date(expires_on,'-1 day') END) VIRTUAL,
 source TEXT NOT NULL DEFAULT 'agent',       -- 'agent' (ClawChat) | 'board' (Liveware)
 created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Derived shared cooking order; never adds household operation-trail rows.
CREATE TABLE IF NOT EXISTS cook_sequences (
  target_date TEXT PRIMARY KEY, -- Household local date; at most one order per day.
  state TEXT NOT NULL, -- pending | ready | failed
  signature TEXT NOT NULL, -- SHA-256 of the eligible unsettled plan references.
  via TEXT NOT NULL DEFAULT 'board', -- board | agent
  payload_json TEXT, -- Normalized references, timing and reminders only.
  reason TEXT, -- Short failure code; never raw model output.
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
