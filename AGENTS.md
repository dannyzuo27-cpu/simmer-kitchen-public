# Engineering charter (v2.2)

Keep this file, `docs/API_AND_DB.md`, and `.env.example` aligned with code changes.
Preserve household privacy, deterministic SQLite settlement, and existing business behavior.

## Layout and sources of truth

- `pack-1-agent-orchestration/`: agent instructions, startup hook, Python tools, shared SQLite schema and seed data.
- `pack-2-liveware-dashboard/`: loopback HTTP server, public dashboard, assets and frontend tests.
- `tests/`: Python unit/integration/browser checks and Node server/contract checks.
- `ops/`: packaging, sanitization, staging deployment and operational guidance. Historical evidence is local-only.
- `docs/API_AND_DB.md`: implementation-derived database and HTTP contract.
- Shared data lives in `pack-1-agent-orchestration/schema/`: `starter_recipes.json` is the starter recipe source, `ingredient-emojis.json` the ingredient emoji source, and `basic-seasonings.json` the pantry-basic seasoning source. Change these JSON files rather than duplicating their rules in Python/JS. `ingredient-aliases.json` separately owns canonical ingredient aliases. `recipe-emojis.json` owns dish-type keywords and recipe category emoji fallbacks. `event-text.json` owns bilingual operation-trail text. `dietary-rules.json` owns bilingual hard-restriction aliases and ingredient groups shared by browser screening and Python nutrition recommendations. Emoji aliases match longest first; specific custom recipe emojis remain authoritative.

## Runtime and protected reference

Use **`/opt/homebrew/opt/node@22/bin/node`** for local server execution and tests (requires `node:sqlite`). Put `/opt/homebrew/opt/node@22/bin` first on PATH when Python checks spawn Node. Python tools use Python 3; media tooling dependencies are in `pack-1-agent-orchestration/tools/requirements.txt`.
Recipe imports accept complete share text, validate the first HTTP(S) URL and every redirect/media address, and store media under `$KITCHEN_AGENT_HOME/imports` (default `~/.kitchen-agent/imports`). Optional Playwright/Chromium reads public Douyin pages only, with a 20s limit; never interact with or bypass CAPTCHA, slider challenges or login walls. Return `blocked` with reason `login_or_antibot` and request an upload.

**READ ONLY:** `pack-2-liveware-dashboard/public/ui_master_reference.html`. Never edit, regenerate or format it. Implement dashboard changes in production files. Verify its SHA-256 before and after work; baseline:
`b0d70f7c1b7473eab0564edefa861305419559a732ac42a513132f4909b7ab32`.

SQLite state belongs outside Git (`KITCHEN_AGENT_HOME`, default `~/.kitchen-agent`). Never commit household data, credentials, approval receipts, SSH access files or generated release/media artifacts. The server trusts the authenticated gateway's identity header and binds only to loopback; do not expose it directly.

Dashboard HTML responses automatically fingerprint all eight local scripts by served bytes.
Cooking orders are shared in `cook_sequences`; Python `sequence set` alone validates payloads. The board debounces Hermes planning, preserves chat overrides, and retains a rule order internally. Home whole-order tickets show steps only after a matching agent order applies; pending/stale orders show a waiting card, and failed/unusable orders show retry only, never rule steps. Agent orders normalize prep first and cooking by start minute, stably on writes and legacy reads; board checklists use action start minutes. Numbered prep/action checklists remain frontend-only; preserve original action indexes, its open-order snapshot and pass `plan_id` on per-dish settlement.
Home ticket prep rows use step titles; overview keeps full prep instructions. Dish/action labels use ` · `; dish, ingredient and diner names always wrap in full, including first-action and serving labels. Hands-off callouts allow wrapping after the separator, keeping the separator with the dish name. Agent-applied ticket footnotes credit the agent; waiting/retry tickets have no rule-estimate footnote; successful order transitions and replanning stay silent.
Adding a dish reveals and briefly highlights its menu row/card before reporting success; saved-but-display-failed errors must say the dish was saved.
Thawing is opt-in per frozen ingredient from the fridge page; keep the legacy toggle for staged page compatibility. Sequence diagnostics log only counts and fixed issue codes.
Keep source script names unversioned; never hand-maintain versions. See `ops/README.md`
for the immutable public-edge cache and safe deployment order.

## Shared clock and memory

`public/festival-clock.js` owns server/browser festival calendar arithmetic; use household timezone on the server and browser local date offline. Never trust seed countdowns. Memory tables retain 30 events; `action`/`summary` and note `scope`/`expires_at` are virtual compatibility aliases. Both runtimes must migrate them without replacing household data. `expires_on` is the first absent day; `expires_at` is the inclusive last active day.

## Verification (from repository root)

```sh
PATH=/opt/homebrew/opt/node@22/bin:$PATH python3 -m unittest discover -s tests -p 'test_*.py' -v
/opt/homebrew/opt/node@22/bin/node --test tests/*.mjs pack-2-liveware-dashboard/tests/*.mjs
shasum -a 256 pack-2-liveware-dashboard/public/ui_master_reference.html
```

Browser checks may skip if Playwright is unavailable; report skips and failures accurately. Keep schema changes compatible in both `kitchen_db.py` and `liveware-server.mjs`; update the contract and run both suites.

## ClawNest Hermes publishing guardrails

Publishing is a separate, explicitly authorized operation; a code/docs task never authorizes release submission. Use the official ClawNest creator workflow and inspect the concrete package and approval request before submission. **Never pass `template_id`; never change `package.mode`; never auto-approve** a publish/clone/shop request. Retain human approval as the final gate. Do not bypass platform ownership/security guards, reuse another profile's account/app, or include source account state. Follow `ops/README.md` for stopped-service sanitization, clean seeding and clone startup readback.

## Anonymous creator updates

`tools/check_update.py` checks the clean public release repository anonymously.
`--check` is silent for errors, current versions and already notified SHAs.
Never run `--apply` from cron: it requires explicit household approval and
`--confirm-user-approved`. Only the two pack directories and authored container
runtime tools/schema/skill/greeting may change; preserve private state and the
immutable reference. SQLite online backup precedes sync; rollback restores code
and version without replacing a live household database. Report rollback health.
The fourth No-Agent job uses `update_scheduled.py` at local 11:00 and shares
existing proactive quotas. Keep private operational history out of public releases.
