# CLAUDE.md: Pahadi Plan B

Read this first. It is the handoff context for a new session. README.md has setup detail,
`docs/api.md` the HTTP contract, `prmpts.md` the remaining prompts (P6–P7).

## 1. What this is

WeMakeDevs × AWS Winter Hacks entry. **Deadline: midnight IST Sun 20 Dec 2026. Feature freeze:
Sun 20 Dec 6 pm IST.** An agent watches a family's winter road trip on the Delhi → Manali →
Atal Tunnel → Sissu/Keylong corridor. It reads weather, official alerts and news, scores risk per
road segment, and sends a Telegram alert with a Plan B. Anything addressed to a third party (the
hotel) is only a draft until a human taps "approve" in Telegram.

## 2. Deployed architecture (us-east-1, 4 CDK stacks in `infra/`)

| Stack          | What                                                                                                                                               |
| -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| `PpbCore`      | DynamoDB single table (PK/SK, ttl), S3 bucket, secrets `ppb/telegram-bot-token` (set by hand) and `ppb/telegram-webhook-secret` (generated)        |
| `PpbAgent`     | arm64 container from `agent/Dockerfile` as an AgentCore Runtime (`aws_bedrockagentcore.CfnRuntime`, L1), role, ARN in SSM `/ppb/agent-runtime-arn` |
| `PpbCollector` | Lambda (py3.12 arm64, 3 min, 512 MB) + EventBridge Scheduler `rate(30 minutes)`, context flag `scheduleEnabled` (default true)                     |
| `PpbApi`       | HTTP API + Lambda (`api.handler.handler`), CORS `*`, stage throttle 5 rps / burst 10                                                               |

Flow:

1. Collector tick fetches SACHET, IMD CAP, 3 Google News queries and Open-Meteo weather, dedupes
   (`SEEN#` markers), and invokes the agent runtime once per active trip that has a new relevant item
   or heavy forecast snow.
2. Agent (`agent/pipeline.py`, Strands): Nova 2 Lite extracts `RoadSignal`s per item (at most 10),
   then deterministic `agent/scoring.py::assess_trip` scores each segment, then Nova Pro writes
   `alert_text` and `plan_b` (only when a band changed to amber/red). The plan is checked
   (`style_problems`, `agent/places.py` off-corridor check), retried once with the problems listed,
   else replaced by a template that follows the same rules.
3. It writes a `Decision` (and a `Draft` when the rule below fires) to DynamoDB, returns a
   `RunReport` (logged) and stores a compact `RunRecord` under `RUN#<iso>` (7-day ttl), and sends the Telegram alert
   with buttons: ✅ Got it (`ack:<trip>:<ts>`), 📨 Ask hotel (`approve:<draft_id>`), ❌ Ignore
   (`ignore:<draft_id|ts>`).
4. Telegram → `POST /telegram/webhook` (header `X-Telegram-Bot-Api-Secret-Token` must match the
   secret) → `api/telegram.py` → on approve: claim the draft PENDING→SENT (conditional update), send
   via SES (`api/ses.py`), edit the message.
5. Replay: `POST /replay {"trip_id"}` → async-invoke the collector Lambda with
   `{"mode":"replay","trip_id":...}` → it feeds `replay/items.json` (re-dated to the last 20 min)
   to the agent. Nothing is marked seen, but a repeat on the same trip finds an unchanged decision
   and sends no alert.

## 3. Live facts

- API: `https://ehhj62xyke.execute-api.us-east-1.amazonaws.com` (`/trips`, `/trips/{id}`,
  `/trips/parse`, `/trips/{id}/timeline`, `/replay`, `/telegram/webhook`). Demo trip id:
  `fam-manali-dec26`.
- **Web app (Amplify Hosting, manual deploy)**: `https://main.d1prw1jj8bmdmo.amplifyapp.com`
  (app `pahadi-plan-b-web`, branch `main`). Redeploy with `scripts/deploy_web.sh`. The API's CORS
  allows only that origin and `http://localhost:5173`: **pass `-c webOrigin=<that url>` on every
  `PpbApi` deploy**, or CORS falls back to `*`.
- Stack outputs: `aws cloudformation describe-stacks --stack-name PpbApi --region us-east-1
--query 'Stacks[0].Outputs'` (also `PpbCore`, `PpbAgent`, `PpbCollector`). Logs: collector
  `PpbCollector-Logs…`, API `PpbApi-Logs…`, agent `/aws/bedrock-agentcore/runtimes/ppb_agent-…-DEFAULT`.
- **Stop/start everything** (tick + Telegram webhook): `scripts/service.sh stop|start|status`.
  Full guide: `docs/runbook.md`.
- **Pause only the 30-minute tick** (it spends Bedrock tokens): `scripts/scheduler.sh off` (`on`,
  `status`); it wraps `deploy PpbCollector -c scheduleEnabled=...`. Leave it ON for the video
  (the dashboard countdown comes from it).
- **Re-demo**: `python scripts/demo_reset.py` (deletes the trip's decisions, runs, drafts and the
  last 24 h of signals on its segments, re-seeds with day 1 = today IST, prints the dashboard URL),
  then `curl -X POST $API/replay -H 'content-type: application/json' -d '{"trip_id":"fam-manali-dec26"}'`.
  Each replay sends a real Telegram alert.
- SES is in sandbox: `SENDER_EMAIL` and `DEMO_HOTEL_EMAIL` are verified identities and are baked
  into the API Lambda env at deploy (`-c senderEmail=… -c hotelEmail=…`, or the env vars).

## 4. Hard decisions (don't change without asking)

- **Region** is pinned in `shared/config.py` (`PPB_REGION`, default `us-east-1`) and every boto3
  client, Bedrock model, browser session and the CDK env gets it explicitly. The CLI default
  profile region is `ap-south-1`: never rely on it. `shared/tests/test_region.py` guards this.
- **Credentials**: `AWS_PROFILE=ppb` (IAM user, AdministratorAccess), never root.
- **Models: Nova only** (Sonnet is unavailable): `EXTRACT_MODEL_ID` = `us.amazon.nova-2-lite-v1:0`,
  `PLAN_MODEL_ID` = `us.amazon.nova-pro-v1:0`, both env-swappable.
- **Never store article text.** Evidence is a one-line paraphrase (≤ 200 chars). Replay items are
  written in our own words. `read_article` output is untrusted and never persisted.
- **The hotel draft is a rule, not an LLM choice**: a Draft is created iff a _future_ day's planned
  activity uses a segment that is red in this decision. The LLM only words it (template if it returns
  None or codes). The agent never sends to third parties.
- **Alert text** has no internal codes (`restricted_4x4`, `one_way`, segment ids, "2wd"), no
  confidence numbers, no overconfident phrases ("cannot", "will not be able", "impossible",
  "guaranteed"). Sources read like "Kullu Police, 12 min ago". Plan B uses only corridor places and
  suggests no alternative route.
- **Confidence is snapped to {0.5, 0.7, 0.9}** before scoring. Items older than 48 h are dropped
  before the model (no model call).
- **Feed reality**: SACHET is HTML and about half its alerts are Hindi, so only English,
  district-named ones match. The IMD CAP mirror has been empty since Sep 2026. Google News titles
  are weak, so the LLM filters relevance (`is_road_status_report`).

## 5. Contract changes since the freeze (`shared/` is owned by @A: heads-up needed)

- `shared/schemas.py`: `Trip.hotel_email: str | None`.
- `shared/keys.py`: `draft_pk()` and the pointer row `DRAFT#<draft_id>/META {trip_id}` (find a draft
  from a Telegram button). `shared/store.py` gained trips/drafts/decisions API methods and a
  conditional `set_draft_status`.
- `shared/config.py`: secret names, agent ARN param, default model ids (stdlib only: infra imports it).
- `shared/keys.py` `run_sk()` (`RUN#<iso>`, ttl 7 days), `shared/schemas.py` `RunRecord` and
  `Store.put_run` / `list_runs`: one compact record per agent run for the dashboard timeline
  (owner-approved). `GET /trips/{id}/timeline` returns merged `entries` (see `docs/api.md`).
- `RunRecord.plan_notes` (up to 4 lines, each at most 160 chars; owner-approved): why the model's
  Plan B was rejected, shown in the dashboard's "why". `PpbAgent` and `PpbApi` must be deployed
  together after a schema change (`extra="forbid"`).
- `shared/schemas.py` (owner-requested, 20 Dec): `Draft.status` gains `"FAILED"` and `Draft.status_reason`
  (`str | None`, at most 200 chars), set by `Store.set_draft_status(..., reason=...)`.
  `TripDay.segment_ids` may now be empty (a day off the monitored route). Deploy `PpbAgent`,
  `PpbCollector` and `PpbApi` together after this change (`extra="forbid"`).
- `RunReport` (`agent/pipeline.py`) is still the runtime's return value; `RunRecord` is its stored form.

## 6. Dev commands

Env vars (`TELEGRAM_BOT_TOKEN`, `DEMO_CHAT_ID`, `DEMO_HOTEL_EMAIL`, `SENDER_EMAIL`, `AWS_PROFILE`,
`PPB_REGION`) live in `~/.zshrc`: if a subprocess doesn't see them, run it as `zsh -ic '…'`. Never
print or log the bot token; check presence with `printenv X >/dev/null`.

```bash
python3.12 -m venv .venv && source .venv/bin/activate   # then pip install the 4 requirements.txt + ruff pytest
ruff check . && ruff format --check . && pytest -q       # from the repo root; live tests need RUN_LIVE=1
pre-commit run --all-files                               # prettier reformats md/json: re-stage after

python -m collector.handler --local --demo-dates --invoke-local --notify print [--offline] [--reset] [--browser]
python -m agent.app --local --payload shared/fixtures/new_items.json --notify print|telegram
python -m replay.replay --local --demo-dates --notify print|telegram [--trip-id ID] [--browser]

python scripts/ses_verify.py [--wait]     # needs SENDER_EMAIL, DEMO_HOTEL_EMAIL
python scripts/seed_demo_trip.py          # needs DEMO_CHAT_ID (+ DEMO_HOTEL_EMAIL)
python scripts/set_webhook.py             # setWebhook with the generated secret, prints getWebhookInfo

cd infra && npx -y aws-cdk@2 deploy --all --require-approval never   # or one stack, add --exclusively
```

Deploy needs Docker running (arm64 image) and `uv` (Lambda bundles; Docker is the fallback).
Local state is `.local/` (gitignored). Imports are absolute from the repo root; nothing is pip-installed.
`pyproject.toml`: ruff line length 100, pytest importlib mode, testpaths cover every folder.

## 7. Conventions

- One branch per task (`a/<topic>`, a normal git branch, never a Claude worktree), small logical
  commits, commit messages end with the session line the harness asks for.
- Never push unless asked. Keep ruff + pytest + pre-commit green. No secrets in code, logs or
  commits (redact account ids and bot tokens in anything pasted).
- `shared/` is frozen: change it only with a heads-up. Don't send anything to third parties from
  the agent.

## 8. Status and next

Done and deployed (P4): polish, API, replay mode, infra, scripts. Smoke-tested live: replay →
Telegram alert → ack → approve → SES email received; draft flipped to SENT.

Done and deployed (P5, branch `a/web`, not yet merged or pushed): Plan B only names places
reachable over clear road (`agent/places.py`, retry then template); one `RunRecord` per agent run
and a merged timeline API; `POST /trips/parse`; the React app in `web/` (see `web/README.md`) on
Amplify; `scripts/deploy_web.sh`, `scripts/export_web_data.py` (corridor and mock data),
`scripts/screenshots.py`; screenshots in `docs/screenshots/`.

Done (design, branch `a/design`, not pushed): "Night Watch" redesign of `web/` (Tailwind v4,
@fontsource fonts, lucide, motion; see `web/README.md`). Setup moved to `/new` (`/setup`
redirects). Basemap is Esri Dark Gray Canvas (CARTO now needs an API key). The countdown is
baked in by `deploy_web.sh` from the collector schedule. Screenshots in `docs/screenshots/`
(01–08) come from `scripts/screenshots.py`.

Done (docs, branch `a/docs`, not pushed):

- Plan B: the planner gets the allowed places, the affected days and two examples; the template
  names the day, the safe stop, the next check time and a conditional line; the rejection reason
  is a `RunRecord.plan_notes` line. Three live replays after deploy: 3 of 3 used the model plan.
- `scripts/demo_reset.py`, `scripts/scheduler.sh`, `scripts/browser_check.py`.
- **Browser tool is OFF in the cloud (`USE_BROWSER=false`, `infra/agent_stack.py`).** Two bugs were
  fixed first (Playwright's node driver needs `libatomic1`, now in `agent/Dockerfile`; wait for the
  Google News redirect). `read_article` now logs one INFO line per call (host, status, title cut to
  80 chars, chars_returned, duration_ms; never text), and the agent loggers write INFO to stdout (the
  runtime used to drop all agent INFO). Cloud result on 20 Dec, twice:
  `host=news.google.com status=200 title="Google News" chars_returned=85`, redirect wait gave up
  after 10 s. From a laptop the same code reached the article (herzindagi.com, 4000 chars) in 4 of 5
  runs; the 5th got Google's HTTP 429. So it is unproven in the cloud and costs 15-22 s per item for
  nothing. To retry: set `"true"`, redeploy `PpbAgent`, `python scripts/browser_check.py`, read the
  log line. Docs say "built, off" until a log line shows a real article host.
- `docs/architecture.md` (+ `architecture.png`, rendered with `@mermaid-js/mermaid-cli`),
  `docs/writeup.md` (under 500 words), `docs/video-shotlist.md`, README rewritten, MIT `LICENSE`.
  `prmpts.md` is untracked and gitignored (kept locally).

Next (see `prmpts.md`, local file):

- Record the video from `docs/video-shotlist.md`, then add its link to the README.
- Re-shoot `docs/screenshots/` with `scripts/screenshots.py` if you want them to show the newer
  Plan B wording (the current ones show the older template text).
- **P7**: final check before submission (feature freeze 6 pm IST Sun 20 Dec).

Done (fixes, branch `a/fixes`): the itinerary parser checks coverage in code (`api/parse.py::ground`,
`shared/corridor.py::allowed_segment_ids`): Gwalior/Mussoorie text is `422` "not covered yet", a
partly covered text is accepted with unmonitored days (greyed in the wizard, not drawn on the
dashboard map). SES: `GET /email-status`, `hotel_email_status` on trip create, FAILED drafts with a
reason when SES rejects an unverified address (Telegram message, dashboard timeline).

Done (coverage UX, branch `a/coverage-ux`, web only): the setup page shows "Where Pahadi Plan B
watches" (panel, mini-map and places per stretch from `src/data/coverage.json`, also on the
not-covered card and a "Covered routes" section on Home), an itinerary guide with two examples, and
a cleaner review step (unmonitored days hide road chips, monitored days show selected ones, a
banner link opens the covered places, long labels are shortened). Open item: the parser prompt
drops later days of long multi-line texts and echoes a dated label example; the fix is committed
on `a/parse-prompt` (not merged, not deployed: it needs a `PpbApi` deploy).

Known gaps: AgentCore Browser is off (above); no auth on `/replay` and the webhook (only throttling); SES sandbox with a personal
sender; the guardrail "why" line only appears when the model's Plan B was rejected (the live replays on
19 Dec all passed first time, so use the mock dashboard to show it); the parser is Nova 2 Lite on a
prompt only, so the user confirms its days on `/new`; AgentCore console URLs in the shot list are
unverified.
