# API and database reference (v2.2)

Implementation sources: `pack-1-agent-orchestration/schema/init.sql`,
`pack-1-agent-orchestration/tools/kitchen_db.py`, and
`pack-2-liveware-dashboard/server/liveware-server.mjs`. Update this reference with changes to those files.

## SQLite storage

Both runtimes open `<KITCHEN_AGENT_HOME>/kitchen.db` (default `~/.kitchen-agent/kitchen.db`).
Directory mode 0700, database mode 0600, WAL, foreign keys ON, busy timeout 5000 ms.
`init.sql` creates twelve application tables and inserts singleton profile/proactive rows (id 1).
SQLite also maintains `sqlite_sequence(name, seq)` for AUTOINCREMENT tables; both columns have
no declared type, no NOT NULL/default/key constraint. This is internal bookkeeping.

Both runtimes migrate missing columns: `household_profile.auto_dish_image`,
`fridge_items.receipt_remaining_value`, and `shopping_items.canonical_key`, `qty_count`, `qty_text`,
using the definitions below. Python also runs `PLAN_SQL`, repeating the planned-meals table/index DDL.
No separate migration-version table exists.

### Field definitions

Tables below reflect SQLite PRAGMA metadata from `init.sql`. “—” means no declared default.
Nullable follows SQLite constraints: TEXT PRIMARY KEY can contain NULL in these rowid tables;
INTEGER PRIMARY KEY is the non-null rowid alias (NULL on insert allocates an ID).
Application-created text IDs are normally UUIDs. `*_json` columns store JSON **text**, not SQLite JSON types.
`datetime('now')` is UTC text (`YYYY-MM-DD HH:MM:SS`). Boolean fields use INTEGER 0/1 by convention.

#### `household_profile`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| `id` | INTEGER | no | — | PK |
| `auto_dish_image` | INTEGER | no | `1` |  |
| `onboarded` | INTEGER | no | `0` |  |
| `kitchen_name_json` | TEXT | no | `'{"zh":"小咕噜的厨房","en":"Simmer Kitchen"}'` |  |
| `locale` | TEXT | no | `'zh-CN'` |  |
| `timezone` | TEXT | no | `'Asia/Shanghai'` |  |
| `unit_system` | TEXT | no | `'metric'` |  |
| `currency_symbol` | TEXT | no | `'¥'` |  |
| `postal_code` | TEXT | yes | `''` |  |
| `appliances_json` | TEXT | no | `'["stovetop","oven"]'` |  |
| `appliance_quirks_json` | TEXT | no | `'{}'` |  |
| `near_festival` | INTEGER | no | `0` |  |
| `holiday_region` | TEXT | no | `'all'` |  |
| `festival_index` | INTEGER | no | `0` |  |
| `thaw_note_text` | TEXT | yes | `''` |  |
| `thaw_checked` | INTEGER | no | `0` |  |
| `zero_waste_streak_days` | INTEGER | no | `0` |  |
| `total_saved_amount` | REAL | no | `0.0` |  |
| `updated_at` | TEXT | no | `datetime('now')` |  |

#### `family_members`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| `id` | TEXT | yes | — | PK |
| `clawchat_user_id` | TEXT | yes | `NULL` |  |
| `name_json` | TEXT | no | — |  |
| `role_json` | TEXT | no | `'{"zh":"均衡饮食","en":"Balanced Diet"}'` |  |
| `emoji` | TEXT | no | `'🧑🏻'` |  |
| `bg_class` | TEXT | no | `'bg-orange-100'` |  |
| `active` | INTEGER | no | `1` |  |
| `hard_restrictions_json` | TEXT | no | `'[]'` |  |
| `favorites_json` | TEXT | no | `'[]'` |  |
| `created_at` | TEXT | no | `datetime('now')` |  |

#### `fridge_items`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| `id` | TEXT | yes | — | PK |
| `canonical_key` | TEXT | no | — |  |
| `name_json` | TEXT | no | — |  |
| `icon` | TEXT | no | `'🥬'` |  |
| `asset_key` | TEXT | yes | `NULL` |  |
| `zone` | TEXT | no | `'fridge'` |  |
| `shelf` | TEXT | no | `'mid'` |  |
| `level` | INTEGER | no | `4` |  |
| `qty_json` | TEXT | no | `'{"metric":"1份","imperial":"1 pack"}'` |  |
| `days_left` | INTEGER | no | `5` |  |
| `receipt_remaining_value` | REAL | yes | `NULL` |  |
| `unit_price` | REAL | yes | `NULL` |  |
| `is_specialty_herb` | INTEGER | no | `0` |  |
| `source` | TEXT | no | `'manual'` |  |
| `updated_at` | TEXT | no | `datetime('now')` |  |

#### `recipes`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| `id` | TEXT | yes | — | PK |
| `category` | TEXT | no | `'main'` |  |
| `mood` | TEXT | no | `'rescue'` |  |
| `region` | TEXT | no | `'all'` |  |
| `fest_id` | TEXT | yes | `NULL` |  |
| `days_to_fest` | INTEGER | yes | `NULL` |  |
| `badge_json` | TEXT | yes | `NULL` |  |
| `skin_name_json` | TEXT | yes | `NULL` |  |
| `fx_emojis_json` | TEXT | yes | `NULL` |  |
| `title_json` | TEXT | no | — |  |
| `tag_json` | TEXT | no | `'{"zh":"家常菜","en":"Home Dish"}'` |  |
| `emoji` | TEXT | no | `'🍲'` |  |
| `asset_key` | TEXT | yes | `NULL` |  |
| `time_str` | TEXT | no | `'20m'` |  |
| `timer_min` | INTEGER | no | `15` |  |
| `source` | TEXT | no | `'Built-in'` |  |
| `source_url` | TEXT | yes | `NULL` |  |
| `bento_json` | TEXT | yes | `NULL` |  |
| `sweetness` | INTEGER | yes | `NULL` |  |
| `kcal` | TEXT | yes | `NULL` |  |
| `safe_note_json` | TEXT | no | `'{"zh":"","en":""}'` |  |
| `fav_keywords_json` | TEXT | no | `'[]'` |  |
| `votes_json` | TEXT | no | `'[]'` |  |
| `ingredients_json` | TEXT | no | `'[]'` |  |
| `adapted_json` | TEXT | no | `'{"zh":"","en":""}'` |  |
| `orig_json` | TEXT | no | `'{"zh":"","en":""}'` |  |
| `house_calibration_json` | TEXT | no | `'{}'` |  |
| `prep_list_json` | TEXT | no | `'[]'` |  |
| `anti_fail_json` | TEXT | yes | `NULL` |  |
| `steps_json` | TEXT | no | `'[]'` |  |
| `prep_flags_json` | TEXT | no | `'[]'` |  |
| `is_saved` | INTEGER | no | `1` |  |
| `created_at` | TEXT | no | `datetime('now')` |  |

#### `shopping_items`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| `id` | TEXT | yes | — | PK |
| `canonical_key` | TEXT | yes | `NULL` |  |
| `qty_count` | INTEGER | no | `1` |  |
| `qty_text` | TEXT | yes | `NULL` |  |
| `name_json` | TEXT | no | — |  |
| `emoji` | TEXT | no | `'🛒'` |  |
| `note_json` | TEXT | no | `'{"zh":"手动加购","en":"Manual add"}'` |  |
| `done` | INTEGER | no | `0` |  |
| `target_zone` | TEXT | no | `'fridge'` |  |
| `created_at` | TEXT | no | `datetime('now')` |  |

#### `meal_logs`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| `id` | INTEGER | no | — | PK |
| `recipe_id` | TEXT | yes | — |  |
| `title_json` | TEXT | no | — |  |
| `day_label` | TEXT | no | — |  |
| `note` | TEXT | no | `''` |  |
| `emoji` | TEXT | no | `'🍲'` |  |
| `photo_path` | TEXT | yes | `NULL` |  |
| `rot_class` | TEXT | no | `'rotate-1'` |  |
| `cooked_at` | TEXT | no | `datetime('now')` |  |

#### `secret_cravings`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| `id` | INTEGER | no | — | PK |
| `clawchat_user_id` | TEXT | no | — |  |
| `craving_text` | TEXT | no | — |  |
| `target_date` | TEXT | no | — |  |
| `fulfilled` | INTEGER | no | `0` |  |
| `created_at` | TEXT | no | `datetime('now')` |  |

#### `proactive_state`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| `id` | INTEGER | no | — | PK |
| `unanswered` | INTEGER | no | `0` |  |

#### `proactive_deliveries`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| `id` | INTEGER | no | — | PK |
| `emitted_at` | TEXT | no | — |  |
| `categories_json` | TEXT | no | — |  |

#### `planned_meals`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| `id` | TEXT | yes | — | PK |
| `recipe_id` | TEXT | yes | — |  |
| `target_date` | TEXT | no | — |  |
| `home_cook` | INTEGER | no | `1` |  |
| `settled` | INTEGER | no | `0` |  |
| `note` | TEXT | no | `''` |  |
| `meal_log_id` | INTEGER | yes | — |  |
| `created_at` | TEXT | no | `datetime('now')` |  |

#### `kitchen_events`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| id | INTEGER | no | allocated | PRIMARY KEY AUTOINCREMENT |
| source | TEXT | no | 'agent' | |
| kind | TEXT | no | — | |
| text | TEXT | no | — | |
| created_at | TEXT | no | datetime('now') | |

#### `kitchen_notes`

| Field | Type | Nullable | Default | Key |
|---|---|---|---|---|
| id | TEXT | yes | — | PRIMARY KEY |
| content | TEXT | no | — | |
| pinned | INTEGER | no | 0 | |
| expires_on | TEXT | yes | NULL | |
| source | TEXT | no | 'agent' | |
| created_at | TEXT | no | datetime('now') | |

### Constraints, relationships and meanings

- kitchen_events records recent public household operations from board/chat, capped at 30 rows.
- kitchen_notes are shared fridge-door notes, active when pinned=1 OR expires_on > household today.
  Expiry date is the first day off the door; bootstrap sorts pinned first, then newest first.
  Server startup purges expired notes; source is board or agent.


- CHECKs: `household_profile.id = 1`, `proactive_state.id = 1`, `fridge_items.level BETWEEN 0 AND 4`.
- AUTOINCREMENT: `meal_logs.id`, `secret_cravings.id`, `proactive_deliveries.id`, `kitchen_events.id`.
- Foreign keys, all `ON DELETE SET NULL`: `meal_logs.recipe_id → recipes.id`,
  `planned_meals.recipe_id → recipes.id`, `planned_meals.meal_log_id → meal_logs.id`.
- Explicit nonunique indexes: `idx_fridge_zone(zone)`, `idx_fridge_canonical(canonical_key)`,
  `idx_recipes_cat(category)`, `idx_proactive_emitted(emitted_at)`,
  `idx_planned_date(target_date, settled)`. Primary keys have SQLite's implicit indexing as applicable.
- Profile: locale/timezone/units/currency, appliances and calibration, festival/thaw UI state,
  onboarding and accumulated waste savings. `kitchen_name_json` is localized text.
- Family: optional ClawChat identity, localized name/role, UI emoji/background, active diner flag,
  hard restriction identifiers and favorite dish strings.
- Fridge: canonical ingredient key, localized name/quantity, asset/icon and storage zone/shelf,
  stock level (0 empty through 4 full), expiry days anchored to `updated_at`, receipt unit price,
  remaining receipt value for proportional settlement, source and specialty-herb flag.
- Recipes: category/mood/region and optional festival presentation, localized title/tag/safety,
  media/source/time, optional bento proportions/sweetness/kcal, favorites/votes, ingredients,
  original/adapted instructions, household calibration, prep list/flags, anti-failure note and steps.
  `is_saved=0` marks an AI rescue candidate; starter/private saved recipes use 1.
- Shopping: localized name/note, canonical ingredient, emoji, count/specification, completion and restock zone.
- Meal logs: recipe reference plus title snapshot, day label, note, emoji/photo/rotation and cooking time.
- Cravings: private user's text, target date and fulfillment. Not exposed through HTTP bootstrap.
- Proactive state/deliveries: unanswered count and emitted timestamp/category reservations. Not exposed over HTTP.
- Planned meals: household-local date, recipe, home-cook/settled flags, note and settlement log reference.

JSON conventions: localized text `{zh:string,en:string}`; quantity `{metric:string,imperial:string}`;
recipe ingredients `[{id,name:{zh,en},qty:{metric,imperial}}]`; steps commonly
`[{badge:{zh,en},title:{zh,en},desc:{zh,en}}]`; prep lists/flags, restrictions, favorites, votes and
FX emoji fields are arrays; appliance quirks/house calibration are objects; bento commonly `{veg,pro,carb}`.
These shapes describe consumers, not extra SQL CHECK constraints. Python validation is stricter than HTTP:
see `FIELDS`, `REQUIRED`, `ENUMS`, `BOOLS`, `INTS`, `ARRAYS`, `NULLABLE` and `validate()` in `kitchen_db.py`.
Python returns decoded values under original `_json` keys; HTTP uses the aliases below.

## HTTP contract

The server listens on **127.0.0.1**, default port **8787**. Only `GET /api/health` is anonymous.
Every other request, including static files, requires `X-ClawChat-User-Id`: a nonblank string of at most
200 characters. This header is trusted from the authenticated Liveware gateway, not verified as a bearer token.
Missing/invalid identity returns 401 `{ok:false,error:"ClawChat authentication required"}`.
Data is household-shared, not partitioned by that header; bootstrap reports it as `viewer_user_id`.

For writes (anything except GET/HEAD), an Origin header, if present, must parse and have a host matching
`Host` or `X-Forwarded-Host`; otherwise 403. No Origin header is required. JSON request bodies are accepted
regardless of Content-Type; prefer `application/json`. Empty body becomes `{}`. Body limit is 12 MiB (413).
Malformed JSON/path escaping is 400. Multipart is interpreted as a receipt upload (see below).

JSON success responses use `application/json; charset=utf-8`. Errors are `{ok:false,error:string}`.
Common statuses: 400 explicit validation or SQLite errors; 401 identity; 403 origin; 404 missing row/route;
413 body size; 422 incomplete imported recipe; 502 invalid structured model output;
503 unavailable/failed platform tool or ownership guard; 504 tool timeout; 500 other uncaught errors.
SQLite and unexpected errors use `error:"Request could not be completed"`; explicitly raised errors expose their message.
API method mismatches fall through to **404**, not 405. Non-API unsupported methods return 405.
Responses disable caching; static files use `no-cache, max-age=0, must-revalidate`.

### Row serialization and writes

`Row(table)` means all database columns, with `_json` suffix removed and its value JSON-parsed (invalid JSON
becomes null), then these common aliases applied:

| Stored field | HTTP field |
|---|---|
| name_json, role_json, favorites_json | name, role, favorites |
| bg_class, days_left, qty_json, note_json | bg, days, qty, note |
| title_json, tag_json, time_str, timer_min | title, tag, time, timerMin |
| safe_note_json, fav_keywords_json, prep_list_json, anti_fail_json | safeNote, favKeywords, prepList, antiFail |
| fest_id, days_to_fest, fx_emojis_json, skin_name_json | festId, daysToFest, fxEmojis, skinName |
| bento_json, ingredients_json, steps_json | bento, ingredients, steps |
| adapted_json, orig_json, votes_json, hard_restrictions_json | adapted, orig, votes, hardRestrictions |

Other names stay unchanged, except generic `_json` suffix removal (e.g. `house_calibration`).
`active` and `done` become booleans; other integer flags remain integers.
Fridge `days` is stored days minus whole elapsed UTC days since `updated_at` (may be negative).
Meal logs also add `day=day_label` and `rot=rot_class`, retaining the original columns.

`Profile` retains all decoded snake_case profile fields and adds:
`autoDishImage:boolean`, `kitchenName` (localized), `lang:"zh"|"en"` (locale starting zh → zh, otherwise en),
`unit`, `nearFestival:boolean`, `region`, `festivalIndex`, `thawChecked:boolean`.
Profile writes accept stored names or these aliases mapped to the corresponding columns;
`lang:"zh"|"en"` writes `zh-CN`/`en-US`. `onboarded` has no special camelCase alias.

Generic CRUD bodies must be JSON objects. Stored column names and common aliases are accepted;
unknown fields and `created_at`, `updated_at`, `receipt_remaining_value` are silently ignored.
IDs are supplied or UUID-generated on insert; PATCH ignores id changes. JSON fields accept objects/arrays
or strings parsing to them (also null where SQL permits). Scalars accept string/number/boolean/null;
booleans are stored as 0/1. Nonempty localized `name`/`title` requires an object with at least one nonblank string.
`autoDishImage`/`auto_dish_image` specifically requires a boolean.

HTTP validation: `qty_count` integer 1..100000, `qty_text` string/null; `level` integer 0..4;
`days`/`days_left` integer 0..3650; `unit_price` finite nonnegative/null;
`zone` fridge/freezer/pantry/low; `target_zone` fridge/freezer/pantry;
`unit` metric/imperial; profile `region` all/cn/west; `timezone` valid Intl timezone.
Other SQL columns are not subject to the Python CLI's full enum/type checks on generic HTTP writes.

`Bootstrap` is exactly:
`{ok:true,version:string,serverToday:"YYYY-MM-DD",todayDate:"YYYY-MM-DD",todayPlan:PlanWithRecipe[],viewer_user_id:string|null,
profile:Profile,diners:Row(family_members)[],fridge:Row(fridge_items)[],recipes:RecipeWithMatch[],
shop:Row(shopping_items)[],polaroids:Row(meal_logs)[],notes:Row(kitchen_notes)[]}`.
`PlanWithRecipe` is a raw planned_meals row plus `recipe:Row(recipes)|null`;
only unsettled plans for the household timezone's current date appear, ordered by created_at/rowid.
`RecipeWithMatch` adds `matchInfo:{haveList:Ingredient[],missingList:Ingredient[],ready:boolean}`;
implicitly available pantry basics in haveList add `pantryBasic:true`, unless explicitly out of stock.

### Routes

All routes below use the identity header except health. No undocumented GET collection/recipe CRUD endpoints exist.

| Method | Path | Request | Success status and response |
|---|---|---|---|
| POST | `/api/notes` | note add payload and validation below | 201 `{ok:true,item}`; identical active content returns existing item |
| DELETE | `/api/notes/:id` | none; purge expired first within transaction | 200 `{ok:true}`; absent/expired 404 |
| GET | `/api/health` | none; anonymous | 200 `{ok:true}` |
| GET | `/api/bootstrap` | none | 200 `Bootstrap`, viewer_user_id = request identity |
| GET | `/api/version` | none | 200 `{ok:true,data_version:number,tables:{[table]:{count:number,latest_timestamp:string|null,fingerprint:string}},version:string}` |
| POST | `/api/plan` | `{recipe_id:string,target_date?:"YYYY-MM-DD",note?:string}` | 201 `{ok:true,item:raw planned_meals row}` |
| DELETE | `/api/plan/:id` | none | 200 `{ok:true}`; only today's unsettled plan may be deleted, otherwise 404 |
| PATCH | `/api/profile` | partial profile columns/aliases | 200 `{ok:true,profile:Profile}` |
| POST | `/api/diners` | family member fields, required `name` | 201 `{ok:true,item:Row(family_members)}` |
| PATCH | `/api/diners/:id` | partial family fields | 200 `{ok:true,item:Row(family_members)}`; missing id 404 |
| DELETE | `/api/diners/:id` | none | 200 `{ok:true}`; missing id 404 |
| POST | `/api/fridge` | fridge fields, required `name` | 201 `{ok:true,item:Row(fridge_items)}` (also on merge) |
| PATCH | `/api/fridge/:id` | partial fridge fields | 200 `{ok:true,item:Row(fridge_items)}`; missing id 404 |
| DELETE | `/api/fridge/:id` | none | 200 `{ok:true}`; missing id 404 |
| POST | `/api/shop` | shopping fields, required `name` | 201 `{ok:true,item:Row(shopping_items)}` (also on merge) |
| PATCH | `/api/shop/:id` | partial shopping fields | 200 `{ok:true,item:Row(shopping_items)}`; missing id 404 |
| DELETE | `/api/shop/:id` | none | 200 `{ok:true}`; missing id 404 |
| POST | `/api/shop/restock` | `{ids?:string[]}` | 200 `Bootstrap` plus `restocked:number`; viewer_user_id null |
| POST | `/api/fridge/scan-receipt` | receipt payload below | 200 `{ok:true,items:Row(fridge_items)[]}` |
| POST | `/api/recipes/import` | `{url:string}` | 200 `{ok:true,recipe:Row(recipes)}` or blocked result below |
| POST | `/api/cook/sos` | SOS payload below | 200 SOS result below |
| POST | `/api/cook/finish` | settlement payload below | 200 `Bootstrap`; viewer_user_id null |
| POST | `/api/prices/compare` | `{query?:string,name?:string}` (query takes precedence) | 200 price result below |
| GET, HEAD | `/api/dish-images/:filename` | none | 200 image/png, image/jpeg or image/webp bytes; HEAD has no body |

Version tables: household_profile, family_members, fridge_items, recipes, shopping_items, planned_meals,
meal_logs, kitchen_notes. kitchen_events is excluded. Each fingerprint hashes JSON of all rows ordered by id; latest_timestamp is the lexicographic maximum
of updated_at/created_at/cooked_at or null. Overall SHA-256 also includes PRAGMA data_version and household date;
it is a polling change signal, not a global revision counter.

Plan creation validates an existing recipe (404), real ISO calendar date (400; default household today) and string note.
An existing unsettled recipe/date plan is returned unchanged with 201. A settled plan is preserved as history; adding that recipe/date again creates a new unsettled plan.

Fridge/shop inserts derive canonical keys from ingredient aliases and fill generic emoji icons from shared rules.
Fridge inserts default zone fridge and days 3 (freezer 90, pantry 180), overriding the SQL default of 5 days.
Same ingredient+zone merges stock, resets level to 4, adds quantities, resets expiry anchor and clears remaining receipt value.
Shopping inserts merge into an unfinished canonical match: counts add; differing specifications combine into `qty_text`
prefixed `合计 `. PATCH count changes proportionally rescale such combined specifications. Generic fridge PATCH resets
updated_at only when days_left is changed. Restock moves only done items (all done if ids omitted), merges quantity into
stock at target_zone and deletes those shopping rows, atomically.

Receipt inputs: JSON `{items:[FridgeInput,...]}` bypasses OCR and atomically inserts with source receipt_ocr;
or JSON `{image:"data:image/png;base64,..."}` (aliases `data_url`, `imageData`, JPEG/WebP also allowed);
or multipart/form-data with file field `file`, `receipt`, or `image`. MIME must be image/png, image/jpeg or image/webp;
nonempty image max 10 MiB (validation 400), whole request max 12 MiB (413). OCR calls Hermes and accepts up to
100 extracted items (invalid extraction 502); temporary private receipt image is deleted afterward.

Import accepts a URL or complete Chinese share text; both server and scraper extract the first HTTP(S) link, stripping trailing punctuation. Python validates public DNS addresses and pins connections for every redirect/download. Import runs the Python scraper (360 s timeout), then Hermes for extraction/adaptation as needed. A blocked scraper
returns HTTP **200** `{ok:false,status:"blocked",fallback:"ask_user_upload",reason:string}`.
Accepted recipes must have title, nonempty ingredients/steps, at least two prepList actions, antiFail, adapted and orig;
incomplete data returns 422. Stored recipe has `source:"Imported"` and source_url=resolved public page URL (fallback: extracted request URL). No invented nutrition or
procedural facts should be supplied; upstream tool failures use common error statuses above.

Public Xiaohongshu/Douyin pages use an iPhone User-Agent and a 6s fetch budget. Challenge/login detection precedes extraction and returns `reason:"login_or_antibot"`; there is no challenge interaction. Xiaohongshu `xhs_images` returns `material:{images:[local_path,...],cover_image:local_path,title,description}` (max 9, each max 10 MiB, PNG/JPEG/WebP magic checked). Hermes inspects every image; the first image is saved with `recipe save-image` as a local same-origin cover. Cover failure preserves the recipe and adds `warnings:["cover_save_failed"]`.
`xhs_subtitles` returns title, description and `subtitles:[{text}]` from public SRT/VTT links (max 2 MiB each), avoiding video download. Both tiers set `needs_agent_extraction:true`. In adapted/ingredient quantities Hermes estimates concrete home-cooking grams/ml/spoon counts for 适量/少许, labels estimates and retains original wording in orig.

Public video state resolves media first; Douyin can optionally use an isolated Playwright/Chromium child process for at most 20s, with guarded HTTP egress, no service workers/WebSockets or cookies, and immediate shutdown on a detected wall. Missing browser dependencies return an upload fallback. Direct media is bounded to 80 MiB; FFmpeg samples `max(6,min(36,round(duration/4.0)))` timestamped frames into 3×3 sheets (9 per sheet). Cached local Whisper tiny transcription is optional. Imported media lives in `$KITCHEN_AGENT_HOME/imports/recipe-*` (default `~/.kitchen-agent/imports`); failed downloads are removed. No schema changes.

SOS request: `{issue?:string,text?:string,problem?:string,recipe_id?:string,step_index?:integer}`;
first truthy issue/text/problem is stringified and trimmed, empty → 400. Result:
`{ok:true,advice:string,fallback:boolean,current_step:Step|null,recipe:LocalizedTitle|null,
available_ingredients:string[],recipe_id:string|null}`. Current step is zero-based. Unknown recipe does not return 404;
recipe/current_step become null. Model failures fall back to deterministic safety advice with HTTP 200.

Finish request: `{recipe_id:string, deductions?:[{id:string,levels:integer /* 1..4 */}],note?:string,
day_label?:string,plan_id?:string,photo_path?:string,save_recipe?:boolean}`; `recipeId` aliases recipe_id.
Missing recipe → 404. Omitted deductions default to one level for each matching in-stock recipe ingredient, deduplicated
by stock id. Python CLI settles atomically: validates deductions, decrements stock, logs meal, updates receipt-based
savings/streak, optionally saves recipe and settles plan (explicit plan or first matching unsettled plan today).
Deduction IDs must be unique existing stock IDs with enough inventory; levels must be integers 1..4.
Explicit plans must be unsettled, home-cooked and match the recipe if assigned. Validation failures → 400. Finish delegates to Python with 10 s timeout and returns fresh Bootstrap.

Price result: `{ok:true,reference_prices:[{name:LocalizedText,unit_price:number,currency:string,
source:"historical_receipt"}],links:[{country:"CN"|"US"|"UK",name:string,url:string}],live_prices:false}`.
Search matches canonical key or serialized localized name; empty query returns all recorded unit prices.
Links are JD, Walmart and Tesco search URLs, not live quotes.

Dish image filenames must match `[a-zA-Z0-9_-]+\.(png|jpg|jpeg|webp)` (400 otherwise), resolve to a regular file
under the private dish-images directory, and directory must not be a symlink (404 when unavailable).
Images are added through `kitchen_db.py recipe save-image`, not an HTTP upload endpoint.

### Non-API resources

Authenticated GET `/ingredient-emojis-data.js` and `/basic-seasonings-data.js` return JavaScript assigning
`globalThis.ingredientEmojiRules` / `globalThis.basicSeasoningRules` from the shared JSON sources.
Other authenticated GET/HEAD paths serve files below public/, with `/` mapped to index.html, MIME by extension;
missing/out-of-root paths return 404. There are no CORS/preflight or login endpoints in this server.

### Emoji resolution

`ingredient-emojis.json` is shared by Python, Node and the browser. Aliases match
in descending length across all rules (ties retain source order); English word
boundaries, plurals, NFKC normalization and Chinese whitespace handling are preserved.
Specific ingredient icons override inference; generic 🥬/🛒 icons are resolved as before.

Recipe add (Python), server recipe insertion/import and browser dish image fallback
preserve any nonempty emoji other than 🍲, including all 12 starter icons. Missing,
empty or 🍲 icons resolve from title dish keywords in `recipe-emojis.json`, then
ingredient aliases, then category: dessert 🍮, festival 🏮, main/unknown 🍲.
Dish keyword aliases also match longest first. The existing
`/ingredient-emojis-data.js` script supplies both `ingredientEmojiRules` and
`recipeEmojiRules` and `starterRecipeEmojis` for the browser. The starter map is
derived from `starter_recipes.json` and preserves explicit starter choices, including
r4’s 🍲, when rendering. No schema migration or configuration is required.

### Shared memory CLI

`python3 tools/kitchen_db.py snapshot` takes no arguments and returns
`{ok:true,data:{generated_at,timezone,today,profile:{onboarded,locale,unit_system,auto_dish_image},diners,fridge,empty,today_plan,shopping,shopping_bought,notes,recent_changes,shopping_pending,active_notes,recent_liveware_events}}`.
Fridge includes only level > 0 with remaining days adjusted for updated_at; empty contains zero-stock names.
Plans are today's unsettled plans, shopping is unbought, shopping_bought contains checked names awaiting restock.
Notes are active notes; recent_changes is newest first with `{at,source,kind,text}`.

`python3 tools/kitchen_db.py note list` returns active notes. `note add JSON` accepts
`{content,days?:3,expires_on?:"YYYY-MM-DD",pinned?:boolean,scope?:"temp"|"long",expires_at?:"YYYY-MM-DD"|null}`; `note delete '{"id":"..."}'` tears one off.
Content must be nonempty trimmed text, at most 160 characters. Days is an integer 1..3650 (default 3).
An explicit expires_on must be a real future household-local date; days and expires_on are mutually exclusive.
Pinned notes cannot specify days or expires_on. Unknown fields and custom IDs are rejected.
Identical active content returns the existing note. Each note operation purges expired notes.

Operation trails share `schema/event-text.json` as the bilingual text source. Writes and their trail entry
commit atomically. Source is agent by default, board for HTTP writes and delegated CLI settlement via
`KITCHEN_EVENT_SOURCE=board`. Keep only the newest 30 entries. Batch add/restock produce one entry;
reads, private cravings and CLI profile/recipe updates produce none. HTTP profile logs only changed values;
duplicate plans produce none. Cook finish logs once within Python settlement.

HTTP notes use the same validation as CLI notes above (invalid input 400); GET/PATCH notes are unsupported.


## Real festival clock and compatible memory fields (2026-12-09)

`public/festival-clock.js` is shared by server and browser. Bootstrap calculates `serverToday`
(and legacy `todayDate`) from `household_profile.timezone`. Every festival recipe receives runtime
`daysToFest` (0 on the day, otherwise nonnegative), `festDate` (YYYY-MM-DD), and a bilingual `badge`.
Stored seed countdowns/badges are overridden without changing recipes in SQLite. Christmas is
December 25, Halloween October 31, Qingming uses `floor((year%100)*0.2422+4.81)-floor((year%100)/4)`
for April's day. CNY uses 2026-02-17, 2027-02-06, 2028-01-26, 2029-02-13, 2030-02-03,
2031-01-23, 2032-02-11, 2033-01-31, 2034-02-19, 2035-02-08. Select the next date including today.
Unknown festivals or exhausted CNY coverage return null date/countdown and a neutral badge.
Calendar subtraction uses UTC midnights of local dates, so DST does not alter day counts.
Frontend region filtering sorts by countdown ascending before applying the cycle index;
offline rendering recomputes from the browser's local current date, including failed polling after hydration; recovery refreshes the household date. Version includes household
today so midnight triggers the existing three-second poll.

Both schema initialization and idempotent runtime migrations expose these TEXT virtual columns
(`PRAGMA table_xinfo` includes them): `kitchen_events.action AS (kind)` and `summary AS (text)`;
`kitchen_notes.scope AS (CASE WHEN pinned=1 THEN 'long' ELSE 'temp' END)` and
`expires_at AS (CASE WHEN pinned=1 THEN NULL ELSE date(expires_on,'-1 day') END)`.
These aliases preserve existing writers, rows and first-absent-day semantics. Direct SQL writes
use legacy `kind/text/pinned/expires_on`; CLI and REST accept the canonical note aliases.
`expires_at` is the inclusive final active day, thus only dates before household today expire.
`scope:'long'` maps to pinned; `scope:'temp'` maps to unpinned. `expires_at:null` means long-term.
Reject conflicting scope/pinned, expiry/days, invalid dates and expired inputs. Existing days
options (default 3, range 1–3650), pinned notes, deduplication and REST authentication remain.
POST `/api/notes` and DELETE `/api/notes/:id` record events; `/api/version` fingerprints all note fields.

`snapshot` additionally returns `profile.auto_dish_image` (boolean), `shopping_pending`
(alias of shopping), `active_notes` (alias of notes, including scope/expires_at), and
`recent_liveware_events` (latest 10 raw shared event rows, including action/summary; both sources).
Legacy `recent_changes` remains household-local, newest first; both runtimes retain 30 rows.
No private cravings, account credentials or chat transcripts are included in the snapshot.


### Persistent recipe voting and dietary screening

`POST /api/recipes/:id/vote` requires the authenticated gateway's
`x-clawchat-user-id`, ignores client-supplied voter identity, and toggles that
identity in `recipes.votes_json` inside `BEGIN IMMEDIATE`. It returns
`{ok:true, recipe}` using the frontend recipe shape; unknown recipes return 404,
missing/invalid gateway identity returns 401. The same transaction records a
`recipe_vote` household event. `/api/version` already fingerprints every recipe
column, so vote changes refresh all viewers. The UI derives each heart and count
from that recipe's votes and bootstrap `viewer_user_id`.

`schema/dietary-rules.json` supplies bilingual aliases and ingredient groups for
halal, kosher (including meat plus dairy), vegan, vegetarian, gluten-free, nuts,
seafood, shellfish, dairy and egg restrictions. Browser screening reads recipe
title and ingredients against `active === true` diners' `hardRestrictions`.
Missing restrictions invite family setup; conflicts show a red warning naming
family members and matched terms. Unknown restrictions require manual checking
and are excluded from Python recommendations. This is deterministic ingredient
screening, not certification of preparation, cross-contact, halal or kosher status.
The authenticated `/dietary-rules-data.js` route supplies the shared rules.

The thaw button targets the first stocked freezer item and posts its name to
`POST /api/notes` with `days:1`. Its checked state comes from active notes whose
content begins `🧊 睡前把冷冻室的「`; cancellation deletes those notes with
`DELETE /api/notes/:id`. This reuses note deduplication, household-date expiry,
shared snapshot visibility and note event logging. Legacy `thaw_checked` remains
compatible in storage but no longer drives this button.

Nutrition review chooses a real SQLite recipe after filtering active family
restrictions: vegetables >=45%, protein >=35%, carbs <=25%, or an unsweetened/
low-sweetness main or soup (known sweetness <=25), according to the trigger.
Rank by number of addressed triggers, then stocked ingredient matches, then recipe
ID for deterministic ties. Without a match return general `proposal.guidance`;
otherwise return `recipe_id`, `dish_zh`, `dish_en`. No invented fallback dish.
Missing dessert calories render no calorie label; empty meal logs show the first
cooking check-in invitation in the household UI language. No schema migration or
new environment variables are required.

## Anonymous creator update CLI

`pack-1-agent-orchestration/tools/check_update.py` uses Python stdlib, no token.
Environment: `SIMMER_UPDATE_REPO` defaults to `dannyzuo27-cpu/simmer-kitchen-public`,
`SIMMER_UPDATE_BRANCH` to `main`, `SIMMER_WORKSPACE` to the checkout root inferred
from the script (copied profile tools discover the sibling workspace/simmer checkout), `KITCHEN_AGENT_HOME` to `~/.kitchen-agent`.
`--check`: installed SHA from `.simmer-version` or Git; public GitHub commit API
(10s timeout, SimmerKitchen/1.0, HTTPS host allowlist, globally routable DNS,
pinned IP/TLS hostname and redirect validation). Empty stdout + exit 0 for
network/rate-limit failures, same SHA or last_notified_sha. New versions atomically
store `update_state.json` and emit update_available/repo/current_sha/latest_sha/
short_sha/summary/published_at JSON. A private lock prevents concurrent updates.
`--apply --confirm-user-approved [--sha FULL_SHA]`: resolves immutable SHA,
bounded codeload archive, rejects traversal, links, special files and multiple
roots. Requires both packs. Backs up code and SQLite via online backup under
`backups/pre-update-<UTC timestamp>/`; only authored pack/runtime files are copied.
Private database/media/env/bindings/tunnels and ui_master_reference.html are excluded.
Writes `.simmer-version`, restarts simmer-kitchen if Supervisor is installed and
polls anonymous loopback `/api/health`. Failure restores code/version; live DB
is never overwritten. JSON reports ok/updated_from/updated_to/backup_dir or
ok=false/rolled_back/rollback_healthy/error. Exit 1 on apply failure; absent approval
flag is a usage error. No HTTP or SQLite schema changes.
`update_scheduled.py` is the Hermes scripts entrypoint: shares proactive_deliveries
and proactive_state quotas, marks the SHA only after quota reservation, and invokes
Hermes solely for an eligible new-version message. No-Agent cron is not approval.

## Dashboard script delivery and recovery

Authenticated `GET /` and `GET /index.html` rewrite the eight local script URLs
in the response to `name.<sha256-first-12-hex>.js`; the source HTML stays unversioned.
Five disk scripts and three generated rule scripts share one byte/hash cache,
invalidated by source mtime, ctime and size (including every JSON dependency).
`GET`/`HEAD` on a current fingerprint returns the same bytes as the original URL
(`HEAD` has no body); stale fingerprints return 404 before static-file lookup.
Original script URLs remain available for compatibility. Existing fingerprinted
HTML is also rewritten to the current content addresses during hot deployment.
The public gateway can cache JavaScript for 30 days, overriding origin headers.

Bootstrap and rendering failures keep writes disabled with an honest loading
message. The 3-second heartbeat retries initial hydration, with one attempt in
flight; only a successful hydration/render sets `ready`. Initial render errors
do not prevent hydration. A separate inline watchdog shows a persistent reload
notice after 4.5 seconds if `ready` is absent, uninitialized or false, even when
the adapter script fails. Bootstrap failures show that notice immediately; it
hides on recovery. Pending writes alone use the syncing message.

### 整单出餐顺序（看板前端计算）

今晚出单中至少两道菜具备可用步骤时，看板以 `buildCookSequence`
纯函数生成备菜、下锅动作和出锅顺序，不落库、不新增接口。连续的开头备菜步骤
先集中处理，腌制/浸泡优先；烹饪按总时长降序，同长时可等待的炖焖菜优先，
再按主菜、出单顺序排序。现炒菜出锅时间逐道错开 3 分钟；有明确分钟数的
等待动作会提示下一道菜。中英文步骤共同参与判断，界面语言不改变顺序。
缺少可用步骤的菜逐道跳过并提示；缺少时长的菜按 15 分钟估算。

该顺序仅知道每道菜总时长和步骤文字，不知道灶眼数量和每步实际时长，
需要按火候调整。无法推算的动作时点不显示精确分钟。整单跟做保留打开时的
菜谱及出单 ID 快照，逐道调用既有 `POST /api/cook/finish`，发送
`recipe_id`、去重的 `deductions` 和对应 `plan_id`。单道跟做也发送匹配的
`plan_id`。服务端继续在原事务内结算，已完成的菜不会因刷新今晚出单而丢失进度。

Whole-order presentation uses a single numbered checklist: each nonempty dish
prep group followed by each existing cooking action, preserving scheduler order.
Home shows compact menu tiles, first-step entry, phase groups and serving chips;
overview reuses the checklist and attaches anti-failure notes to each dish's last
action. Step mode includes prep navigation, progress and next-two-step previews.
Presentation indexes map to original cooking action indexes; settlement payloads,
open-order snapshots and scheduling rules are unchanged. Counts reflect actual
recipe actions rather than an illustrative fixed step count. Checklist checkmarks
are browser-only and never settle a dish or deduct stock.

Home ticket prep rows and the first-action card use available prep step titles
(joined by locale), falling back to prepList when titles are absent. Overview
and step previews retain full prepList instructions. Dish/action pairs use ` · `.
First-action text and serving button labels wrap in full; serving labels
are `📸 菜名 · 出锅` / `📸 Serve dish name`, with no settlement behavior change.

## Shared agent cooking order

`cook_sequences(target_date TEXT PRIMARY KEY, state TEXT NOT NULL, signature TEXT
NOT NULL, via TEXT NOT NULL DEFAULT 'board', payload_json TEXT, reason TEXT,
updated_at TEXT NOT NULL DEFAULT (datetime('now')))` is derived household data;
no events are added. State is pending/ready/failed; via is board/agent.
Signature is lowercase hex SHA-256 of `target_date + '|' + sorted(plan_id + ':' +
recipe_id).join(';')`, using unsettled plans with an existing recipe and nonempty
steps list. Fewer than two eligible plans means null signature and no board row.

Payload has fixed keys `{v:1,totalMinutes,summary,steps,dishes}`. Each step is
`{dish,prep:[indexes],minutes,note}` or
`{dish,step:index,at, handsOff,minutes,note}`. Each dish is
`{dish,start,finish,canWait}`. References are plan IDs; no recipe prose is stored.
Python CLI is the sole normalizer and validator (tools/README.md). All steps are
covered once; cooking indexes and times are monotonic within each dish, final step cooks/serves.
On write and legacy reads, prep entries come first in their original relative
order, then cooking entries sort stably by `at` (ties retain written order).
The board also sorts agent actions/timeline by start minute and uses action
start minutes for checklist headings.
Board writes cannot replace a matching ready agent order. Writes are atomic and
reject stale signatures, and purge older dates without changing household data.

`bootstrap.cookSequence` is null or
`{state,signature,matches,via,payload,reason,updatedAt}`. Version fingerprints
include this table. `POST /api/sequence/regenerate` uses the usual gateway auth
and origin checks, returns `{ok:true,state:"pending"}` immediately, or 400
`先加两道菜，小咕噜才能排`. Concurrent requests reuse the pending job. Version,
bootstrap, menu changes, settlement and recipe import check eligibility. The
single task queue debounces changes for 5 seconds, calls the existing Hermes
model bridge (60s), then Python sequence set; one repair round (45s) appends the
prior output and validation problems. Failed state stores only
`timeout|no_json|invalid|cli` and polling does not retry it. Signature changes
discard in-flight results and enqueue the current menu. Startup clears abandoned
pending rows. Ready/matching payloads adapt into the existing frontend sequence;
all other states and malformed payloads retain the rule data skeleton internally. Home whole-order tickets (two or more usable dishes) expose steps, durations, serving rows and the cooking entry only for an applied agent order. Missing, pending and stale records show a waiting card; matching failed or unusable ready records show a retry card. Neither card exposes rule steps or a default-order entry. Open cooking
orders retain their original recipes and settlement plan IDs; focus aligns by
plan and original step when a replacement order arrives. Model text is escaped
at the normal rendering boundary. Replanning and polling succeed silently. Failed replan requests show localized retry copy, never raw API errors. Agent-applied tickets say `顺序由小咕噜排的，请结合火候调整。` / `Arranged by Simmer; adjust to your own stove.`; waiting/retry tickets have no instruction-estimate footnote. Hands-off callouts wrap in full, with a nonbreaking space keeping the separator after the dish name.

Snapshot adds `cook_order` after `today_plan`: non-ready `{state}` (failed also
reason), or `{state:"ready",total,summary,steps:[numbered title references]}`
limited to 700 characters, with ellipsis when truncated. `.env.example` needs no
new variables: existing KITCHEN_AGENT_HOME, KITCHEN_PYTHON and KITCHEN_HERMES apply.

加菜成功后看板定位并短暂高亮今晚出单中的对应菜卡；仅在菜卡已渲染后提示成功。保存成功但刷新或显示失败会明确提示已保存及显示失败，避免重复加菜。

同日同菜仅对未结算的出单幂等；已出锅后再次加菜会创建新的未结算行，保留原出单和 meal_log_id。HTTP 与 Python meal plan 使用相同规则。

解冻是按需操作：首页冷冻抽屉仅预览库存；冰箱页冷冻标题旁有「📌 安排解冻 / 📌 Thaw overnight」（仅在有 level>0 冷冻库存时显示）。thaw 弹层逐食材使用 POST /api/notes（days:1）和 DELETE /api/notes/:id。便签保持 `🧊 睡前把冷冻室的「食材」挪到冷藏慢解冻`，首页冰箱门照常展示。旧 toggleThaw 保留用于部署兼容。
排序提示词包含当前 level>0 的 frozenIngredients，要求在用到冷冻食材的备菜 note 中提醒解冻（最多30字）。cook_sequence_attempt 的 invalid 日志新增 problemCount 和 problemCodes（固定验证问题短码，未识别为 validation_unknown），不记录提示词、模型原文、菜名或家庭文本。校验底线及重试次数不变。

Dashboard recognizable names (dishes, ingredients and diners) wrap in full without ellipsis. Order tiles use two columns for two or four dishes, otherwise three; dish/action separators stay with the dish name. Sequence summaries have no line clamp. Ingredient preview summaries and the kitchen header retain their existing presentation. This is presentation only; HTTP and database contracts are unchanged.
