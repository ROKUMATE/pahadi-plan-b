# Pahadi Plan B

An AWS-hosted agent that watches a family's winter road trip in Himachal (Delhi → Manali →
Atal Tunnel → Sissu/Keylong). It reads weather, alert and news feeds, scores risk per road
segment, and pings you on Telegram with a Plan B before the road turns on you.

## Who owns what

| Folder                                 | Owner | What lives there                                   |
| -------------------------------------- | ----- | -------------------------------------------------- |
| `shared/`                              | @A    | Frozen contracts: schemas, corridor, DynamoDB keys |
| `agent/`                               | @A    | AgentCore runtime (Strands), scoring, tools        |
| `infra/agent_stack.py`                 | @A    | Agent runtime stack                                |
| `infra/` (rest)                        | @B    | CDK app, core/collector/api stacks                 |
| `collector/`, `replay/`                | @B    | Feed adapters, scheduled collector, demo replay    |
| `api/`, `docs/api.md`                  | @B    | HTTP API, Telegram webhook, SES                    |
| `web/`, `docs/writeup.md`, `README.md` | @C    | Vite web app, submission writeup                   |

`.github/CODEOWNERS` enforces this. Replace `@A`/`@B`/`@C` with real handles.

## Setup and tests

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r agent/requirements.txt -r collector/requirements.txt \
            -r api/requirements.txt -r infra/requirements.txt ruff pytest pre-commit
pre-commit install
ruff check . && pytest            # run from the repo root
python -m collector.handler --local [--offline] [--reset]   # one collector tick, no AWS
cd infra && cdk synth             # needs the CDK CLI: npm i -g aws-cdk
```

## AWS region and credentials

Everything runs in one region, `shared.config.REGION` (env `PPB_REGION`, default `us-east-1`).
Every boto3 client, Bedrock model, browser session and the CDK env pass it explicitly, so your
profile's default region (e.g. `ap-south-1`) never redirects a call or a deploy.
`shared/tests/test_region.py` guards this.

Local runs use whatever profile you select (`export AWS_PROFILE=...`). Access-key profiles need
nothing extra; only credentials from `aws login` need `pip install "botocore[crt]"` for Python.

## Agent

The agent (`agent/pipeline.py`) is deterministic orchestration around two small LLM steps.

1. **Extract** turns each feed item into `RoadSignal`s, one Strands structured-output call per
   item, at most 10 per run.
2. **Score** uses `scoring.assess_trip` (no LLM).
3. **Plan** writes the alert and Plan B. It runs only when a band changes to amber or red. Its
   output is validated, retried once if invalid, and otherwise replaced by a template.

A hotel change request only ever becomes a PENDING `Draft`. Nothing is sent to third parties.

| env                  | default                                  |                                                                        |
| -------------------- | ---------------------------------------- | ---------------------------------------------------------------------- |
| `EXTRACT_MODEL_ID`   | `us.amazon.nova-2-lite-v1:0`             | extraction model (Bedrock inference profile)                           |
| `PLAN_MODEL_ID`      | `us.amazon.nova-pro-v1:0`                | alert / Plan B model                                                   |
| `USE_BROWSER`        | `true` in the runtime                    | lets extraction read articles that have no summary (AgentCore browser) |
| `TELEGRAM_BOT_TOKEN` | Secrets Manager `ppb/telegram-bot-token` | bot token                                                              |
| `DEMO_CHAT_ID`       | the trip's `chat_id`                     | send every alert to this chat                                          |
| `DEMO_HOTEL_EMAIL`   | `hotel@example.com`                      | `to` of hotel drafts                                                   |

```bash
python -m agent.app --local --payload shared/fixtures/new_items.json --notify print
python -m replay.replay --local --demo-dates --notify print       # scripted snow event
python -m collector.handler --local --demo-dates --invoke-local --notify telegram   # full loop
```

`--demo-dates` shifts the fixture trip so day 1 is today; local state lives in `.local/`
(`--reset` on the collector forgets seen items). The IAM identity needs
`bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream` on the `us.amazon.nova-*`
inference profiles and on the `amazon.nova-*` foundation models in every US region. For
`--browser` it also needs `bedrock-agentcore` browser-session access.

With the browser on, an item without a summary gets a `read_article` tool. The tool opens the
URL in an AgentCore browser session, which also follows Google News redirect links, and returns
at most 4000 characters of `<article>`/`<main>` text. That text is marked untrusted and never
stored. Each read takes about 12–17 s, plus about $0.005 of Nova tokens. AgentCore browser time
is billed separately. Local CLIs leave the browser off unless you pass `--browser`.

## Deploy

Everything goes to `us-east-1` (`PPB_REGION`). You need Docker running (the agent image is
built for linux/arm64), `uv` for the Lambda bundles (Docker is the fallback), and Node for
`npx aws-cdk@2`.

```sh
export AWS_PROFILE=ppb
cd infra && npx -y aws-cdk@2 bootstrap && npx -y aws-cdk@2 deploy --all --require-approval never
aws secretsmanager put-secret-value --secret-id ppb/telegram-bot-token \
    --secret-string "$TELEGRAM_BOT_TOKEN" >/dev/null
cd .. && SENDER_EMAIL=... DEMO_HOTEL_EMAIL=... python scripts/ses_verify.py   # click both links
(cd infra && npx -y aws-cdk@2 deploy PpbApi -c senderEmail=... -c hotelEmail=...)
python scripts/seed_demo_trip.py    # needs DEMO_CHAT_ID (+ DEMO_HOTEL_EMAIL)
python scripts/set_webhook.py       # registers <api>/telegram/webhook with the secret
curl -X POST "$API/replay" -H 'content-type: application/json' -d '{"trip_id": "fam-manali-dec26"}'
```

- **Stacks:** `PpbCore` (table, bucket, two secrets), `PpbAgent` (AgentCore Runtime + role, ARN in
  SSM `/ppb/agent-runtime-arn`), `PpbCollector` (Lambda + 30-minute schedule), `PpbApi` (HTTP
  API + Lambda; output `ApiUrl`).
- **Pause the tick:** `npx -y aws-cdk@2 deploy PpbCollector -c scheduleEnabled=false`.
- **SES sandbox:** both the sender and the hotel address must be verified before
  `approve:` can send.

## Imports and packaging

The repo root is the import root, and every import is absolute from it:
`from shared.schemas import Trip`, `from collector.feeds import sachet`. Nothing is
pip-installed.

- **pytest** adds the repo root via `pythonpath = ["."]` in `pyproject.toml`.
- **Lambda** assets (`infra/bundling.py`) use the repo root as the asset root and copy in only
  `shared/` + the function's folder (+ `replay/` for the collector) + its requirements as
  aarch64 wheels. The handler is `collector.handler.handler` or `api.handler.handler`.
- **Docker** (`agent/Dockerfile`, built from the repo root) copies `shared/` and `agent/`
  into `/app` and runs `python -m agent.app`.
- **CDK** runs from `infra/`. `infra/app.py` puts the repo root on `sys.path` so stacks can
  read `shared.keys`.

Contract samples live in `shared/fixtures/`. Build and test against them before the real
data exists.

## Git rules

- Branch from `main` with your prefix: `a/…`, `b/…`, `c/…` (e.g. `b/sachet-feed`).
- Rebase on `main` about every 2 hours: `git fetch && git rebase origin/main`.
- Squash-merge PRs into `main`.
- Never edit another owner's folder. Open an issue or ping them instead.
- Only @A changes `shared/`, and announces it to the team before merging.
- No secrets in git: tokens go in Secrets Manager and local values in `.env` (ignored).
- Commit often, in small commits with clear messages.
