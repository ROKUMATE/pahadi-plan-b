# Pahadi Plan B

**An AWS agent that watches your Himachal winter road trip and tells you, with a Plan B, before the road turns on you.**

![The dashboard after a replay of the 5 December closure: the map shows Sissu to Manali blocked, and the agent's alert and Plan B sit beside it](docs/screenshots/07-dashboard-after-replay.png)

|                  |                                                                                  |
| ---------------- | -------------------------------------------------------------------------------- |
| **Live demo**    | https://main.d1prw1jj8bmdmo.amplifyapp.com (demo trip: `/trip/fam-manali-dec26`) |
| **Demo video**   | https://www.youtube.com/watch?v=xLJsMR6qh5M                                      |
| **Writeup**      | [docs/writeup.md](docs/writeup.md)                                               |
| **Architecture** | [docs/architecture.md](docs/architecture.md)                                     |

## The problem

On 5 December 2026 snow closed the road near the Atal Tunnel and more than 200 vehicles were stranded
overnight. Tourists driving Delhi → Manali → Sissu get road status from police posts, district
notices, IMD and local news, and they check by hand, usually after the road has already shut. Nobody
tells them early, and nobody tells them what to do instead.

## What it does

You paste your itinerary. The agent works out which road stretches each day uses, then every 30
minutes it reads weather and road reports for those stretches and scores the risk. When a stretch
turns amber or red it sends a Telegram alert and a Plan B written for your own plan. If a later
day's drive is blocked, it drafts a message to your hotel, which goes out only after you tap
"approve". A web dashboard shows the map and a timeline of everything the agent did and why.

![Architecture](docs/architecture.png)

## Where AWS fits

| Service                      | Job                                                                                      |
| ---------------------------- | ---------------------------------------------------------------------------------------- |
| Amazon Bedrock, Nova 2 Lite  | Reads each report and returns a structured road signal; also parses the pasted itinerary |
| Amazon Bedrock, Nova Pro     | Writes the alert and the Plan B, only when a band got worse                              |
| Bedrock AgentCore Runtime    | Hosts the Strands agent as an arm64 container                                            |
| Bedrock AgentCore Browser    | Built and tested, but off in the live deployment: see Limitations                        |
| AWS Lambda                   | The collector (the 30-minute tick, and replay) and the API                               |
| Amazon EventBridge Scheduler | Fires the collector every 30 minutes; one flag turns it off                              |
| Amazon DynamoDB              | Single table: trips, days, decisions, run records, hotel drafts, road signals, weather   |
| Amazon S3                    | Raw feed snapshots, one per tick                                                         |
| Amazon API Gateway           | HTTP API for the web app and the Telegram webhook                                        |
| Amazon SES                   | Sends the hotel email after approval                                                     |
| AWS Secrets Manager          | Telegram bot token and webhook secret                                                    |
| AWS Systems Manager (SSM)    | Parameter Store holds the agent runtime ARN                                              |
| AWS Amplify Hosting          | Serves the React dashboard                                                               |
| Amazon CloudWatch            | Logs for every function and the agent runtime                                            |

The backend is defined in CDK (`infra/`, four stacks) and runs in `us-east-1`. Three things are not
in CDK: the Amplify site (`scripts/deploy_web.sh` publishes it), the SES sender and hotel identities
(`scripts/ses_verify.py`), and the Telegram bot token (put in Secrets Manager by hand).

## How the agent decides

The language model reads and writes. It does not judge risk. Each road segment gets a score from a
fixed formula (`agent/scoring.py`, unit-tested), so the same inputs always give the same bands:

```
signal risk  = status_weight × source_trust × confidence × 0.5 ^ (age_h / 6)
reports      = max signal risk on the segment (× 0.3 if a newer "open" report exists)
weather risk = min(1, snow_12h / 20) + 0.2 black ice + 0.1 low visibility, capped at 1
segment risk = 1 - (1 - reports) × (1 - 0.6 × weather risk)

status_weight: closed 1.0 · 4x4 only 0.8 · one way 0.4 · unknown 0.2 · open 0
source_trust:  police 1.0 · SACHET 0.9 · IMD 0.9 · news 0.6
band:          red ≥ 0.6 · amber ≥ 0.3 · else green
```

Model confidence is snapped to 0.5, 0.7 or 0.9 before scoring, and reports older than 48 hours never
reach the model. Whether a hotel draft exists is also a rule: a future day's drive uses a red segment.

**The Plan B guardrail.** The planner is given a closed list of places reachable over clear road plus
the day's safe stop, the activities that are affected, and two short examples. Its answer is then
checked in code. It is rejected if it names a place reachable only over an amber or red stretch,
uses internal codes, or sounds overconfident ("cannot", "guaranteed"). The agent asks once more with
the problems listed, and otherwise sends a deterministic template that names the affected day, the
safe place to wait, when the agent checks again, and a conditional line ("if the road beyond Manali
is reported open by then, you can still go ahead; otherwise swap with Wednesday"). The rejection
reason is stored on the run and shown in the dashboard's "why".

## Screenshots

|                                                               |                                                             |
| ------------------------------------------------------------- | ----------------------------------------------------------- |
| ![Home](docs/screenshots/01-home.png)                         | ![Itinerary review](docs/screenshots/03-setup-review.png)   |
| Home page                                                     | Paste an itinerary, check the days it found                 |
| ![Dashboard](docs/screenshots/05-dashboard-before-replay.png) | ![Telegram alert](docs/screenshots/08-telegram-preview.png) |
| Dashboard before any event                                    | The Telegram alert and its three buttons                    |

## Limitations

- **No official road-status API.** Road conditions come from news, alerts and police posts. They lag
  and sometimes contradict each other. The score is an estimate.
- **Google News gives a headline and a link, and the AgentCore Browser tool is off.** The agent has
  a `read_article` tool that opens a link in an AgentCore Browser session. From the cloud runtime,
  Google News links never left Google's own page (the log line read
  `host=news.google.com title="Google News" chars_returned=85`), so it read nothing and added 15 to
  22 seconds per item. It does reach the article when run from a laptop. We switched it off in the
  deployed agent (`USE_BROWSER=false` in `infra/agent_stack.py`), so the agent judges news from the
  headline alone, and a missing or late report means a late alert.
- **SACHET** is HTML and about half its alerts are Hindi; only English, district-named ones match
  today. **The IMD CAP mirror has been empty since September.** Parsing the CAP files is next.
- **Nova planners need guardrails.** In testing the planner often named blocked places, which is why
  the check and the template exist.
- **One corridor today** (Delhi to Manali to Atal Tunnel to Sissu/Keylong). An itinerary elsewhere
  is refused with a "not covered yet" message. One that is partly on the corridor is accepted, and
  the days off it are shown greyed out and are not watched.
- **No sign-in on the API.** Anyone with the URL can read the demo trip, create trips, parse an
  itinerary (which spends Bedrock tokens) and start a `/replay`. The routes are throttled, not
  authenticated. Only the Telegram webhook is checked, against Telegram's secret token.
- **SES sandbox in the demo.** Emails reach verified addresses only, from a personal sender. The
  setup page warns when the hotel email isn't verified, and approving a request to such an address
  shows "Couldn't send" in Telegram and FAILED on the dashboard. We never verify addresses for you.
- **Advisory, not a safety system.** Follow the police and district administration. Do not rely on
  this to decide whether it is safe to drive.

The replay uses saved reports written in our own words, dated to the last 20 minutes, based on the
5 December event. It is a demonstration of the pipeline, not a live feed of that day.

## Run it locally

Python 3.12 and Node 20+. No AWS account is needed for the first block.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r agent/requirements.txt -r collector/requirements.txt \
            -r api/requirements.txt -r infra/requirements.txt ruff pytest
ruff check . && pytest -q                                    # offline, no AWS needed

cd web && npm ci && npm run dev                              # dashboard on mock data, localhost:5173
```

With AWS credentials that can call Bedrock (`bedrock:InvokeModel` on the `us.amazon.nova-*`
profiles), you can run the agent end to end on your machine. State goes to `.local/`:

```bash
python -m replay.replay --local --demo-dates --notify print     # the scripted snow event
python -m collector.handler --local --demo-dates --invoke-local --notify print
```

## Deploy

You need AWS credentials, Docker (the agent image is arm64), `uv` for the Lambda bundles and Node
for the CDK. Everything goes to `us-east-1`; `PPB_REGION` overrides it.

```bash
export AWS_PROFILE=...
cd infra && npx -y aws-cdk@2 bootstrap && npx -y aws-cdk@2 deploy --all --require-approval never \
    -c senderEmail=you@example.com -c hotelEmail=hotel@example.com -c webOrigin=https://<your-amplify-url>
aws secretsmanager put-secret-value --secret-id ppb/telegram-bot-token --secret-string "$TELEGRAM_BOT_TOKEN"
python scripts/ses_verify.py          # click both verification links
DEMO_CHAT_ID=... python scripts/seed_demo_trip.py
python scripts/set_webhook.py         # Telegram webhook with the generated secret
scripts/deploy_web.sh                 # builds and publishes the dashboard to Amplify
```

Step-by-step deploy, use, stop and restart: [docs/runbook.md](docs/runbook.md). `scripts/service.sh
stop|start|status` turns the whole service off and on.

Demo helpers: `python scripts/demo_reset.py` puts the demo trip back to a clean slate with today's
dates, `scripts/scheduler.sh on|off|status` toggles the 30-minute tick, and
`python scripts/browser_check.py` runs one real news item through the agent's browser tool
(meaningful only with `USE_BROWSER=true`). Details:
[CLAUDE.md](CLAUDE.md), [docs/api.md](docs/api.md).

## Repo layout

| Path                    | What lives there                                                          |
| ----------------------- | ------------------------------------------------------------------------- |
| `agent/`                | The Strands agent: pipeline, scoring, prompts, Plan B guardrail, Telegram |
| `collector/`, `replay/` | Feed adapters, the scheduled collector, the scripted demo event           |
| `api/`                  | HTTP API, itinerary parser, Telegram webhook, SES                         |
| `shared/`               | Schemas, corridor definition, DynamoDB keys, store, shared fixtures       |
| `infra/`                | CDK app: `PpbCore`, `PpbAgent`, `PpbCollector`, `PpbApi`                  |
| `web/`                  | React + Vite dashboard (see [web/README.md](web/README.md))               |
| `scripts/`              | Seed, demo reset, scheduler toggle, deploy and screenshot scripts         |
| `docs/`                 | Architecture, API, writeup, video shot list, screenshots                  |

## Credits and licences

This project is MIT licensed ([LICENSE](LICENSE)). It builds on:

- **Open-source libraries:** Strands Agents, Pydantic, boto3, httpx, feedparser, Playwright and the
  AWS CDK (Python); React, Vite, Tailwind CSS, Leaflet, React Leaflet, lucide, Motion and Vitest
  (web). Each keeps its own licence.
- **Fonts**, from `@fontsource`: Inter, Instrument Serif and JetBrains Mono, under the SIL Open Font
  License 1.1.
- **Weather:** [Open-Meteo](https://open-meteo.com/), CC BY 4.0.
- **Map:** Esri Dark Gray Canvas tiles, and the underlying data © OpenStreetMap contributors (ODbL).
- **Alerts:** [NDMA SACHET](https://sachet.ndma.gov.in/) public alerts.
- **News:** Google News RSS. We keep only the headline, link and time, never article text.

## AI tools used

Claude Code (Claude Opus 5.5 and Claude Sonnet 5.5) for building; Amazon Nova 2 Lite and Nova Pro at runtime.
