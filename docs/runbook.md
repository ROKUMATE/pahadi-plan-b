# Runbook: deploy, use, stop and restart

Commands assume you are in the repo root. Region is always `us-east-1`.

Tested against the live deployment on 20 Dec 2026: sections 3, 4 (`service.sh`), 5 and the
troubleshooting rows. **Not re-run from scratch:** section 2 (first deploy) follows the steps used on
the original deploy, and section 7 (teardown) has not been run. Treat those two as a checklist, and
read the output of each step before the next.

## 0. What is actually running

Almost nothing runs by itself, which is what makes stopping easy.

| Piece                                         | Runs when                       | Costs while idle |
| --------------------------------------------- | ------------------------------- | ---------------- |
| **EventBridge schedule** (the tick)           | Every 30 minutes, on its own    | Tokens per tick  |
| **Telegram webhook** (registered at Telegram) | Someone taps a button           | Nothing          |
| Lambda, API Gateway, AgentCore Runtime        | Only when called                | Nothing          |
| DynamoDB (on-demand), S3, Secrets, SSM        | Storage only                    | Pennies          |
| Amplify web app                               | Static files, served on request | Pennies          |

So "the service" is two switches: **the schedule** and **the Telegram webhook**.
`scripts/service.sh stop|start|status` flips both (section 4).

## 1. Prerequisites

- An AWS account with credentials that can deploy (we use an IAM user in profile `ppb`, never root),
  access to **Amazon Nova 2 Lite and Nova Pro** on Bedrock in `us-east-1` (the agent calls the
  `us.amazon.nova-2-lite-v1:0` and `us.amazon.nova-pro-v1:0` inference profiles), and AgentCore
  available in `us-east-1`.
- Installed: Python 3.12, Node 20+, **Docker running** (the agent image is arm64), `uv` (Lambda
  bundles), `aws` CLI v2, `curl`.
- A Telegram bot (create it with @BotFather) and the numeric chat id of the chat that should get
  alerts. Message your bot once first, then get your id from @userinfobot.
- Two email addresses you control for SES (sandbox): a sender, and a "hotel" address. A `+hotel`
  alias on your own inbox works.

Set these in your shell (we keep them in `~/.zshrc`; a subprocess that does not see them needs
`zsh -ic '...'`). Never paste the bot token into a command you share.

```bash
export AWS_PROFILE=ppb
export PPB_REGION=us-east-1
export TELEGRAM_BOT_TOKEN=...        # from BotFather
export DEMO_CHAT_ID=...              # numeric chat id
export SENDER_EMAIL=you@example.com
export DEMO_HOTEL_EMAIL=you+hotel@example.com
```

Check without printing secrets, and check who you are (the account id is private; do not paste it):

```bash
for v in AWS_PROFILE TELEGRAM_BOT_TOKEN DEMO_CHAT_ID SENDER_EMAIL DEMO_HOTEL_EMAIL; do
  printenv $v >/dev/null && echo "$v set" || echo "$v MISSING"; done
aws sts get-caller-identity --query Arn --output text
docker info >/dev/null 2>&1 && echo "docker up" || echo "docker DOWN: start Docker Desktop"
```

Python environment (once). Use **Python 3.12**: the project pins to it, and a newer default `python3`
(for example 3.15) may lack wheels for the dependencies. `scripts/service.sh` and
`scripts/scheduler.sh` use `./.venv` automatically, so you do not need to activate it first.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r agent/requirements.txt -r collector/requirements.txt \
            -r api/requirements.txt -r infra/requirements.txt ruff pytest
ruff check . && pytest -q           # 370 passed, 6 skipped, no AWS needed
```

## 2. First deploy from zero

Skip to section 3 if the stacks already exist (`aws cloudformation describe-stacks --stack-name PpbApi`).

1. **Bootstrap CDK** (once per account and region): `cd infra && npx -y aws-cdk@2 bootstrap`
2. **Deploy the four stacks.** Pass `webOrigin` on every `PpbApi` deploy or its CORS falls back to
   `*`. On the very first run you do not have the Amplify URL yet, so leave `webOrigin` out, then
   redeploy `PpbApi` in step 7.
   ```bash
   cd infra
   npx -y aws-cdk@2 deploy --all --require-approval never \
     -c senderEmail="$SENDER_EMAIL" -c hotelEmail="$DEMO_HOTEL_EMAIL"
   ```
   It builds the agent image (about 5 minutes the first time). Stack order is handled by CDK:
   `PpbCore`, `PpbAgent`, `PpbCollector`, `PpbApi`.
3. **Put the bot token in Secrets Manager** (the stack only creates an empty secret):
   ```bash
   aws secretsmanager put-secret-value --secret-id ppb/telegram-bot-token \
     --secret-string "$TELEGRAM_BOT_TOKEN" >/dev/null
   ```
4. **Verify the SES addresses.** `python scripts/ses_verify.py --wait`, then click the verification
   link AWS emails to each address. Until both are verified, "Ask hotel" cannot send.
5. **Seed the demo trip** (day 1 = today IST): `python scripts/seed_demo_trip.py`
6. **Register the Telegram webhook:** `python scripts/set_webhook.py`. It prints the registered URL
   and any `last_error_message`.
7. **Deploy the web app:** `scripts/deploy_web.sh`. It builds against your API, creates the Amplify
   app `pahadi-plan-b-web` on first run and prints the live URL. Then redeploy the API with that
   origin so CORS is tight:
   ```bash
   cd infra && npx -y aws-cdk@2 deploy PpbApi --exclusively --require-approval never \
     -c senderEmail="$SENDER_EMAIL" -c hotelEmail="$DEMO_HOTEL_EMAIL" \
     -c webOrigin=https://main.<appId>.amplifyapp.com
   ```
8. **Smoke test** (section 3, "Run the demo").

Our live values: API `https://ehhj62xyke.execute-api.us-east-1.amazonaws.com`, web
`https://main.d1prw1jj8bmdmo.amplifyapp.com`, demo trip `fam-manali-dec26`.

## 3. Using it

### Run the demo

1. `python scripts/demo_reset.py` clears the trip's old decisions, runs, drafts and last-24 h signals,
   re-seeds with today's dates and prints the dashboard URL. **Do this before every demo**: a replay
   on an unchanged state sends no alert.
2. Open `https://main.d1prw1jj8bmdmo.amplifyapp.com/trip/fam-manali-dec26`. Everything is green and
   the header shows "next check in".
3. Click **Replay Dec 5 closure**. In about 15–30 seconds the timeline fills: what the agent read,
   which segments changed, the alert and the Plan B.
4. On Telegram you get the same alert with three buttons. **Got it** acknowledges; **Ask hotel to
   adjust** sends the drafted email through SES to `DEMO_HOTEL_EMAIL`; **Ignore** drops it.
5. Replay again? Run step 1 first.

The same replay from the command line:

```bash
API=https://ehhj62xyke.execute-api.us-east-1.amazonaws.com
curl -s -X POST $API/replay -H 'content-type: application/json' -d '{"trip_id":"fam-manali-dec26"}'
# 202 Accepted. Then read it back:
curl -s $API/trips/fam-manali-dec26/timeline | python3 -m json.tool | head -60
```

### Plan your own trip

Open `/new`, paste an itinerary (or click "Use example itinerary"), check the days the model found,
choose 2WD or 4x4, enter your Telegram chat id and a hotel email, and press Continue, then "Start
watching". The agent then checks it on every tick. A model can misread a day, so always check the
review step.

### Watch it work

- Dashboard timeline: every run, including quiet ones, with the reason for each change.
- Agent logs: CloudWatch log group `/aws/bedrock-agentcore/runtimes/ppb_agent-zxGFRi9VtP-DEFAULT`.
- Collector logs: the `PpbCollector-Logs…` group. Ticks land at :21 and :51 UTC (:51 and :21 IST).

### The browser tool (off)

The agent's `read_article` tool (AgentCore Browser) is switched off in the live deployment:
`USE_BROWSER` is `"false"` in `infra/agent_stack.py`, because from the cloud Google News links never
reached the article. To try again, set it to `"true"`, redeploy `PpbAgent`, then run
`python scripts/browser_check.py`, which sends one real news item to the cloud agent (about 25 s), and
read the `read_article host=… chars_returned=…` line in the agent log group. It needs a real article
host and thousands of characters to count as working. It can send a real alert if the item is a road report,
so run `demo_reset.py` afterwards.

## 4. Stop and restart the whole service

### Fastest: one command

```bash
zsh -ic 'scripts/service.sh status'   # what is on right now, changes nothing
zsh -ic 'scripts/service.sh stop'     # tick OFF + Telegram webhook removed
zsh -ic 'scripts/service.sh start'    # tick ON + webhook registered + health check
```

(Plain `scripts/service.sh stop` works if your env vars are already in the shell. Use `PYTHON=.venv/bin/python` if `python` is not your venv.)

What **stop** does: no more scheduled ticks (so no model tokens are spent on their own) and Telegram
no longer calls your API, so button taps do nothing. Data, code and the website are untouched.

What **stop** does _not_ do:

- `POST /replay` and the web app still work if someone calls them; each replay spends tokens and
  sends a real Telegram alert. To block that too, destroy the API stack (section 7).
- The dashboard's "next check in" countdown was baked into the web build and keeps counting. Redeploy
  the web app (`scripts/deploy_web.sh`) after stopping or starting if you want it to say "paused".

### After a restart, do this in order

1. `scripts/service.sh start`, and confirm the output shows `ENABLED` for the schedule and a
   webhook `url` under "telegram webhook".
2. `python scripts/demo_reset.py` for a clean demo state.
3. `scripts/deploy_web.sh` (about 1–2 minutes) so the countdown matches the new tick phase. The tick
   phase resets whenever the schedule is changed.
4. Replay once and confirm you get the Telegram alert.

### Piece by piece

| What               | Stop                                                                       | Start                           |
| ------------------ | -------------------------------------------------------------------------- | ------------------------------- |
| The 30-minute tick | `scripts/scheduler.sh off`                                                 | `scripts/scheduler.sh on`       |
| Telegram buttons   | `python scripts/set_webhook.py --delete`                                   | `python scripts/set_webhook.py` |
| Check either       | `scripts/scheduler.sh status` and `python scripts/set_webhook.py --status` |                                 |

`scheduler.sh` redeploys only `PpbCollector` with the `scheduleEnabled` flag (about 30 seconds). If
you ever deploy `PpbApi` yourself, include `-c webOrigin=...`.

## 5. Redeploy after a change

| You changed                  | Run                                                                                                 |
| ---------------------------- | --------------------------------------------------------------------------------------------------- |
| `agent/`, `agent/Dockerfile` | `cd infra && npx -y aws-cdk@2 deploy PpbAgent --exclusively --require-approval never` (about 6 min) |
| `collector/`, `replay/`      | same, with `PpbCollector`                                                                           |
| `api/`                       | same, with `PpbApi` and `-c senderEmail=... -c hotelEmail=... -c webOrigin=...`                     |
| `shared/` schemas            | deploy **`PpbAgent PpbApi PpbCollector` together**: schemas reject unknown fields                   |
| `web/`                       | `scripts/deploy_web.sh`                                                                             |

Before a deploy: `ruff check . && ruff format --check . && pytest -q` and, for `web/`,
`cd web && npm test && npm run build`.

## 6. Cost

- An alert run: about $0.008 in Nova tokens. A tick with nothing new: no model calls.
- Browser reads are off. If you turn them on: about $0.005 in tokens plus AgentCore Browser time each.
- Everything else is on-demand and is pennies for a project this size.
- **If you are not demoing, run `scripts/service.sh stop`.**

## 7. Tear it all down

This **deletes the table, bucket and secrets** (they are set to be destroyed). The demo trip and
history are lost.

```bash
scripts/service.sh stop
cd infra && npx -y aws-cdk@2 destroy --all --force
aws amplify delete-app --app-id d1prw1jj8bmdmo --region us-east-1        # the web app (not in CDK)
aws sesv2 delete-email-identity --email-identity "$SENDER_EMAIL"          # repeat for the hotel address
```

To take only the API down (which also blocks `/replay` and the webhook):
`cd infra && npx -y aws-cdk@2 destroy PpbApi --force`, and bring it back with the deploy command in
section 2, step 7. A fresh `PpbCore` recreates the two secrets empty: repeat section 2, step 3.
Secrets Manager keeps a deleted secret in a recovery window, which can block recreating the same
name. If `PpbCore` fails for that reason, run
`aws secretsmanager delete-secret --secret-id ppb/telegram-bot-token --force-delete-without-recovery`
(and the same for `ppb/telegram-webhook-secret`), then deploy again. We have not hit this ourselves.
The CDK bootstrap stack stays; delete `CDKToolkit` only if you are leaving the account.

## 8. When something breaks

| Symptom                                                                    | Likely cause and fix                                                                                                                    |
| -------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| Replay runs but no Telegram alert                                          | The state is unchanged: run `demo_reset.py` first. Else check `TELEGRAM_BOT_TOKEN` is in Secrets Manager (section 2, step 3).           |
| Telegram buttons do nothing                                                | Webhook is off or broken: `python scripts/set_webhook.py` and read `last_error_message`.                                                |
| "Ask hotel" says it could not send                                         | SES identities not verified (`python scripts/ses_verify.py`), or the sender is not the verified one.                                    |
| Dashboard empty or "could not reach the API"                               | The API URL or CORS: `PpbApi` must be deployed with the right `-c webOrigin=...`; redeploy the web app after API changes.               |
| Timeline never updates after Replay                                        | Look at the agent log group. A Bedrock access error means Nova model access is missing in `us-east-1`.                                  |
| `cdk deploy` fails at the agent image                                      | Docker is not running, or no network. Start Docker and rerun.                                                                           |
| `cdk deploy` says "Other CLIs are reading cdk.out"                         | Another deploy is still running. Wait for it, or check `ps` for a `cdk` process.                                                        |
| Deploy bundling error for Lambda                                           | `uv` is missing from `PATH` (Docker is the fallback).                                                                                   |
| `ModuleNotFoundError: No module named 'aws_cdk'`                           | No project venv: CDK runs `python3 app.py` with whatever `python3` is on `PATH`. Create `./.venv` (section 1); the scripts then use it. |
| Something went to `ap-south-1`                                             | Your CLI default region leaked in. Always `export PPB_REGION=us-east-1`.                                                                |
| Dashboard countdown wrong                                                  | Baked in at build time: rerun `scripts/deploy_web.sh`.                                                                                  |
| `read_article` log shows `host=news.google.com` and a few dozen characters | Google's redirect did not finish (or returned HTTP 429). This is why the browser tool is off; see "The browser tool (off)".             |
