# Simmer local tools

All tools run without a user API key. Python 3.9+ supports the core CLIs; media
packages should be installed in the deployment Python environment. Keep this
`tools/` directory beside `schema/` because database initialization reads
`../schema/init.sql`. Installation does not seed recipes: use the Stage 1 seeder.

## SQLite JSON CLI

```sh
python3 tools/kitchen_db.py profile get '{}'
python3 tools/kitchen_db.py profile update '{"locale":"en-US","timezone":"America/New_York","unit_system":"imperial"}'
printf '%s' '{"id":"spinach-1","canonical_key":"spinach","name_json":{"en":"Spinach"},"days_left":3}' | python3 tools/kitchen_db.py fridge add -
python3 tools/kitchen_db.py fridge update '{"id":"spinach-1","level":2}'
python3 tools/kitchen_db.py meal plan '{"id":"tonight","recipe_id":"r1","target_date":"2026-12-01"}'
python3 tools/kitchen_db.py cook-finish '{"recipe_id":"r1","plan_id":"tonight","deductions":[{"id":"spinach-1","levels":1}]}'
```

Success is one JSON line `{"ok":true,"data":...}` and exit 0; invalid operations
return `{"ok":false,"error":"..."}` and exit 1. Read JSON from a quoted argument,
`-`, or stdin. No arguments/payload on a terminal defaults to `{}`. JSON payloads
are limited to 1 MiB. No LLM performs these operations.

- `profile get/update` uses fixed singleton id 1; send only changed field names.
- `diner`, `fridge`, `recipe`, `shop`, `craving` support `list/get/add/update/delete`.
  `get/update/delete` require `id`; add creates an id unless explicitly supplied.
  Craving ids are integer SQLite ids. `*_json` accepts decoded objects/arrays or
  serialized JSON strings, and outputs decoded values under the same column name.
- `fridge batch-add` accepts `[{...},{...}]` or `{"items":[...]}`. The whole batch
  rolls back if any item fails validation.
- `shop restock` takes `{"items":[{"shop_id":"s1","canonical_key":"eggs",...}]}`;
  fridge name and zone default to the shopping row. Each purchased shopping row is removed
  in the same transaction, so repeated restock fails without duplication.
- `meal plan/list/get/update/delete` maintains additive `planned_meals` records:
  `id`, nullable `recipe_id`, `target_date`, `home_cook`, `note`, `settled`,
  nullable `meal_log_id`, `created_at`. Only settlement can set `settled`.
- `cook-finish` takes `recipe_id`, explicit `deductions:[{id,levels}]`, optional
  `plan_id`, `note`, `day_label`, `photo_path`, `save_recipe`. No inventory is
  guessed from recipe prose. Stock cannot go negative; duplicate deductions fail.
  A matched plan can be settled once. Without `plan_id`, a repeated call represents
  another meal. Inventory, receipt price balance, meal log, saved-recipe promotion,
  waste savings, and plan settlement commit together or roll back together.
- Savings apportion actual receipt `unit_price` by the consumed fuzzy stock
  fraction; no price is invented when it is unknown. The remaining receipt value
  is reduced in `receipt_remaining_value`; original `unit_price` stays unchanged for price references. `zero_waste_streak_days` counts rescue days (at most
  once per UTC day), rather than asserting an unbroken streak without history.

All SQL values are bound parameters and write fields/enums are whitelisted.
The shared location is always `~/.kitchen-agent/kitchen.db`; HOME can be isolated
for tests. Directory 0700, DB 0600, WAL, busy_timeout 5000, foreign_keys ON.
`fridge_items.updated_at` anchors shelf life: changing only quantity preserves it;
explicitly setting `days_left` resets the clock. Other DB writers must follow
this rule to avoid extending shelf life on each stock update.

## Public recipe and video import

```sh
python3 -m pip install -r tools/requirements.txt
# Install OS ffmpeg/ffprobe separately, then pre-cache the public tiny model:
python3 -c "from faster_whisper import WhisperModel; WhisperModel('tiny',device='cpu',compute_type='int8')"
python3 tools/scrape_recipe.py --url 'https://example.org/recipe'
```

The first public-page fetch is bounded to 2.6 seconds, including DNS. It parses
nested schema.org Recipe JSON-LD without media dependencies. A blocked/login page
returns `{"status":"blocked","fallback":"ask_user_upload","reason":"..."}`.
Video extraction metadata shares the initial 2.8-second discovery budget; media
processing begins only after successful public extraction and may take minutes.
A true public Recipe returns `status:ok,tier:json_ld,recipe:{...}`. This preserves
source ingredients/instructions; `needs_agent_extraction:true` means Hermes must
perform dietary adaptation and create the full database recipe. The scraper
never invents nutrition, substitutions, cooking steps, or a successful scrape.

Supported public video platforms use yt-dlp, with an embedded keyless public
Douyin share-page state resolver as an additional route. Existing native or
automatic subtitles are preferred. Otherwise download at most 80 MiB/7200 seconds
and produce two timestamped 3×3 JPEG contact sheets plus local tiny/int8 CPU
transcription. Scene changes are preferred; uniform samples fill clips with too
few scene changes. Pillow renders portable timestamps even when the FFmpeg build
lacks drawtext. `faster-whisper` runs out of process, using only the pre-cached
model; no remote speech endpoint is used. Results and truthful warnings identify
missing dependencies/models and partial material. Private local material lives
in `~/.kitchen-agent/imports/`; remove it after agent extraction/market sanitation.

Only public HTTP(S), ports 80/443, no userinfo or private/reserved DNS addresses.
HTTP page requests pin the verified address and revalidate each redirect. An
invocation-local loopback forward proxy guards yt-dlp connections, redirects and
media/manifest segments. FFmpeg receives only local files and a file/pipe protocol
whitelist. No browser cookies, paid scraper service, credentials, or user keys
are read. Redirecting to a private network always fails.

## No-Agent daily checks

```sh
python3 tools/cron_daily_check.py
```

Idle runs print nothing and exit 0. Actionable runs print one JSON object with
`status:action_required`, and any `expiring`, `festivals`, `unsettled_meals` arrays
or a `nutrition_review` object. All categories must become one message.
Actual inventory age is calculated from `days_left` and UTC `updated_at`; only
stocked fridge-zone items at <=48 hours wake the agent. Festival previews cover
1–3 days ahead, including New Year, Chinese lunar/fixed holidays and western
Christmas/Halloween/Thanksgiving/Easter, filtered by `holiday_region`.
`near_festival` is reset outside the preview window. `lunardate` extends Chinese
lunar dates; without it the embedded exact lunar calendar covers 2026–2030.
Home-cooked plans are returned only after 20:30 in the household timezone.

Register this command in Hermes No-Agent mode at 10:00 local time for expiry and
festival checks, and 20:30 for settlement checks. Registration is a deployment
step, not performed by this CLI. One-shot thaw/soak reminders require the agent's
scheduler integration after planning a recipe with those flags.

Wednesday/Sunday 16:30 checks review the last five local calendar days of meal logs
joined to recipes. At least three consecutive meals with <20% vegetables/protein,
>=80% carbs or sweetness >=70 trigger a warm balancing proposal. Active muscle-gain
roles raise the protein threshold to 30%. Cooking-minute groups approximate meals;
ratio means weight dishes equally. Unknown ratios break a streak. Oil content is
not inferred from titles or missing data.

All checks apply local 22:30–08:00 silence, two wake-up reservations per local day,
and category deduplication. `BEGIN IMMEDIATE` serializes concurrent schedulers.
Three unanswered reservations reduce checks to <=24h expiry only. On every real
inbound family message, before replying, execute:

```sh
python3 tools/cron_daily_check.py --record-reply
```

This command is also silent; it resets the unanswered streak, preserving the daily
quota. Never call it for assistant, cron, system messages, or dashboard reads.
Reservations count conservatively even if generation/delivery fails. Runtime
routing must deliver each merged payload at most once; never split it into multiple
messages. Operational errors exit 1 on stderr only, without a model wake-up.

For native Hermes No-Agent scheduling, install `tools/cron_scheduled.py` under
profile `scripts/` and shared Python CLIs under profile `tools/`, keeping `schema/`
beside them. Schedule `--script cron_scheduled.py --no-agent`. The wrapper calls
`cron_daily_check.py --speak`: SQLite checks and reserves first; only a due payload
calls the configured platform Hermes model, and stdout is one natural reminder.
Model failure emits no stdout, retains its reservation and reports on stderr.
Quiet hours are checked again after generation before delivery. Keep staging jobs
paused while the platform's gateway ownership check is blocked. Cloned household
delivery targets and timezone are configured on onboarding through native Hermes.


### Simmer v2 shared inventory and menu contract

`fridge add` derives `canonical_key` from `name_json` when omitted. Both runtimes
use `schema/ingredient-aliases.json`: builtin aliases retain their artwork and
recipe keys, arbitrary Unicode names receive stable normalized keys, and common
synonyms merge. Repeated adds merge only within the same zone, restore level 4,
refresh expiry and combine quantity text. Default expiry is 3/90/180 days for
fridge/freezer/pantry; pass a more conservative value for chilled meat.

`shop add` accepts positive integer `qty_count` (default 1) and optional
`qty_text` (per-pack size). Pending rows merge by normalized identity. When sizes
differ, `qty_text` records a clearly labeled `合计 ` total so restock does not
multiply incompatible pack sizes. Count edits proportionally adjust these totals;
an explicit specification edit replaces the per-pack size.

`shop restock` accepts pending or checked rows, carries their counts and sizes into
inventory and removes the purchased shopping row in the same transaction. Replays
fail because the row no longer exists, preventing dashboard double-restocking.

`meal plan` accepts `recipe_id`, optional `target_date` (defaults to household-local
today), and `note`. Same-day same-recipe unsettled plans deduplicate. Re-planning a served dish creates a fresh unsettled row and preserves its completed order and meal log. `cook-finish` settles the
matching open plan for today automatically, unless an explicit `plan_id` was
supplied. All deductions, logs and settlement remain one transaction.

Liveware exposes authenticated `/api/version` content fingerprints and includes
`todayPlan`, `todayDate`, `viewer_user_id` and `version` in bootstrap. Foreground
clients check every 3 seconds and protect active input and cooking state. Receipt
and import APIs remain available; rich media intake belongs primarily in ClawChat.

### Shared memory CLI

`python3 tools/kitchen_db.py snapshot` takes no arguments and returns
`{ok:true,data:{generated_at,timezone,today,profile:{onboarded,locale,unit_system},diners,fridge,empty,today_plan,shopping,shopping_bought,notes,recent_changes}}`.
Fridge includes only level > 0 with remaining days adjusted for updated_at; empty contains zero-stock names.
Plans are today's unsettled plans, shopping is unbought, shopping_bought contains checked names awaiting restock.
Notes are active notes; recent_changes is newest first with `{at,source,kind,text}`.

`python3 tools/kitchen_db.py note list` returns active notes. `note add JSON` accepts
`{content,days?:3,expires_on?:"YYYY-MM-DD",pinned?:boolean}`; `note delete '{"id":"..."}'` tears one off.
Content must be nonempty trimmed text, at most 160 characters. Days is an integer 1..3650 (default 3).
An explicit expires_on must be a real future household-local date; days and expires_on are mutually exclusive.
Pinned notes cannot specify days or expires_on. Unknown fields and custom IDs are rejected.
Identical active content returns the existing note. Each note operation purges expired notes.

Operation trails share `schema/event-text.json` as the bilingual text source. Writes and their trail entry
commit atomically. Source is agent by default, board for HTTP writes and delegated CLI settlement via
`KITCHEN_EVENT_SOURCE=board`. Keep only the newest 20 entries. Batch add/restock produce one entry;
reads, private cravings and CLI profile/recipe updates produce none. HTTP profile logs only changed values;
duplicate plans produce none. Cook finish logs once within Python settlement.

```sh
python3 tools/kitchen_db.py snapshot
python3 tools/kitchen_db.py note add '{"content":"明晚朋友来做客","days":3}'
python3 tools/kitchen_db.py note add '{"content":"家人来住","expires_on":"2030-01-02"}'
python3 tools/kitchen_db.py note add '{"content":"晚饭前提醒解冻","pinned":true}'
python3 tools/kitchen_db.py note list
python3 tools/kitchen_db.py note delete '{"id":"actual-note-id"}'
```

### Shared cooking order CLI

`python3 tools/kitchen_db.py sequence get` returns date, SHA-256 signature,
state (`none|missing|stale|pending|ready|failed`), reason, eligible dishes with
planId, recipeId, title, totalMinutes, prepList and indexed steps, and order.
`sequence set -` accepts stdin `{signature?, via?:"agent|board", payload:{v:1,
totalMinutes,summary,steps,dishes}}`. See kitchen-steward's cooking order section
for a complete example. dish references are plan IDs; prep indexes plus cooking
step indexes must cover every recipe step exactly once, ending in a cooking
step. Python alone validates and normalizes; errors exit 1 with Chinese problems.
String integers are accepted; summary/note strip controls and truncate to 60/30
characters. Omitted minutes/note become null. First cooking at wins over start;
maximum finish wins over totalMinutes (1–600). handsOff/canWait are booleans.
Stale signatures are rejected. Board writes cannot overwrite a matching ready
chat order (`superseded:true`). Successful writes delete dates before today;
this derived table never writes kitchen_events. Snapshot exposes compact
cook_order immediately after today_plan, at most 700 characters.
