# Simmer staging operations

## Dashboard cache and hot deployment

The Liveware public edge caches `.js` for 30 days as immutable and cannot be
invalidated by origin cache headers. A script content change must change its URL.
The server automatically rewrites the eight local script addresses in HTML
responses using the first 12 hex characters of SHA-256 of the actual served bytes,
including generated JSON-rule scripts. Keep `index.html` source names unversioned;
never serve a page that references unversioned local scripts through the edge.
Stale fingerprints return 404 rather than serving different bytes at one address.

For a manual hot update, back up SQLite using its online backup interface and
retain code rollback copies outside the public directory. Install and syntax-check
the fingerprint-aware server first, then restart only the kitchen service while
keeping the existing fingerprinted page. Write new scripts atomically, write the
page last, and verify all eight response URLs, bytes and hashes before removing
obsolete manual fingerprint copies. The server resolves current fingerprint URLs
from source files and generated data, so copies are unnecessary. Keep household
data intact. A rollback must restore the prior server together with its prior
fingerprinted page and script copies; do not restore a live household database.

## Portable clone startup (v1.0.1)

Install the authored per-profile files once with
`python3 pack-1-agent-orchestration/tools/clone_bootstrap.py install --profile /opt/data --workspace /opt/data/workspace/simmer`.
The persistent `hooks/simmer-startup` handler re-runs the idempotent bootstrap on gateway startup.
It reapplies its own Supervisor service, then uses the native local operator agent and official
ClawChat tools to set/read back the approved bot identity and register this clone's own Liveware.
It never edits platform plugins or reads credentials, never reuses another account's app, and
does not send chat messages. A failed check leaves `clone-startup.json` not-ready.

Before publishing, stop the gateway and kitchen service so the hook cannot race sanitization.
Run `SIMMER_PROFILE_HOME=/opt/data SIMMER_SANITIZE_PROFILE=1 bash ops/sanitize-for-market.sh`.
This removes temporary startup readiness and the staging's Liveware CLI login stores without reading
them. Keep the hook, custom greeting template and code. Do not restart the gateway before submission;
the next clone's first startup must register its own account/app. Never ship `simmer-startup.disabled`.
The selected normal spec is retained; resource/ownership/security denials must be reported, not bypassed.

The approved UI reference is immutable. Production `index.html` keeps its style
block and complete bottom navigation intact; `app-wiring.js` adds persistence,
empty inventory, actual input and emergency drawers. Assets are defined by the
manifest and stored locally in `public/assets/`.

Runtime requires Node22+ with `node:sqlite`, Python3.9+, FFmpeg/ffprobe and the
media dependencies listed in `pack-1-agent-orchestration/tools/requirements.txt`.
Install media packages in `~/.kitchen-agent/venv`, then pre-cache faster-whisper
tiny using CPU/int8. The scraper automatically uses that venv when installed.
No third-party scraper or speech API keys are required. Image OCR and household
recipe adaptation use the platform's configured Hermes model route.

Initialize with `python3 pack-1-agent-orchestration/schema/seed_recipes.py`.
Run `PORT=8787 node pack-2-liveware-dashboard/server/liveware-server.mjs`.
The server binds only127.0.0.1. All application/API/static routes require the
identity header injected by the authenticated Liveware gateway; health is the
only anonymous route. Local test identities are only for loopback acceptance.

Both processes use `~/.kitchen-agent/kitchen.db` with private permissions and WAL.
HTTP cook settlement invokes the deterministic database CLI in one transaction,
including stock, meal log, receipt-based savings and optional planned meal.
Inventory quantity changes preserve the original expiry clock.

Install `ops/supervisor-kitchen.conf` through the host's supported Supervisor
configuration directory. Register `cron_daily_check.py` in Hermes No-Agent mode
at 10:00 and 20:30 daily, and Wednesday/Sunday 16:30 in the household timezone.
Expiry and nutrition due together are merged into one wake-up. Quiet hours and
persistent quotas apply to every category. Empty output consumes no model tokens.
Every inbound family chat must call `cron_daily_check.py --record-reply` before
replying, as specified in kitchen-steward. The no-agent cron reserves each emitted
wake-up conservatively as a message even if delivery fails; do not split a payload
into multiple messages. No reply is inferred from UI reads or scheduled runs.

Before packaging, run `ops/sanitize-for-market.sh` and recheck bootstrap12/0.
It removes all household test data and imported media, resets the profile and
reseeds only the twelve approved starter recipes. Do not copy source snapshots,
credentials, chat history, evidence or temporary SSH keys into the package.
Platform-owned runtime credentials must be managed by the platform publishing
pipeline; never expose them in source or ask a clone user for external keys.

The third staging attempt reached ready successfully. Its Hermes CLI then failed
with `unsafe_control_path`: the profile root directory belongs to UID0 while
its gateway runs as UID10000. The staging user cannot change its ownership.
Platform administrators must repair that directory ownership before model cold
smoke, actual receipt OCR/adaptation and registered Liveware tools can complete.
Never bypass gateway ownership checks or call ClawChat APIs directly.

For native Hermes No-Agent scheduling, install `tools/cron_scheduled.py` under
profile `scripts/` and shared Python CLIs under profile `tools/`, keeping `schema/`
beside them. Schedule `--script cron_scheduled.py --no-agent`. The wrapper calls
`cron_daily_check.py --speak`: SQLite checks and reserves first; only a due payload
calls the configured platform Hermes model, and stdout is one natural reminder.
Model failure emits no stdout, retains its reservation and reports on stderr.
Quiet hours are checked again after generation before delivery. Keep staging jobs
paused while the platform's gateway ownership check is blocked. Cloned household
delivery targets and timezone are configured on onboarding through native Hermes.

## Public releases and consented updates

The source repository remains private because its historical operations contain
account/instance metadata. Publish only an independently audited, single-root
snapshot to `dannyzuo27-cpu/simmer-kitchen-public`; never push source history there.
Exclude historical reports, approval receipts, local mission notes, machine paths,
credentials and household state. Generic operational scripts may remain.
Anonymous update checks require no GitHub token. The fourth No-Agent job is
`simmer-update-check`, `0 11 * * *` in the household timezone, delivering to ClawChat.
Use `scripts/update_scheduled.py` because Hermes restricts cron scripts to scripts/;
it runs the same anonymous check with shared quota reservation before model speech.
A current version emits nothing. Never schedule --apply. Explicit human approval
is mandatory for every upgrade. An updater failure reports whether old code was
restored and whether the restarted service became healthy; keep its private backup.
