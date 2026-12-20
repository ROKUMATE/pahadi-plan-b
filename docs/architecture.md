# Architecture

Pahadi Plan B runs entirely in one AWS account (us-east-1) as four CDK stacks. A schedule wakes a
collector every 30 minutes; the collector hands new road news and snow forecasts to an agent running
on AgentCore Runtime; the agent decides in plain code and tells the family on Telegram.

![Architecture](architecture.png)

```mermaid
flowchart LR
  SRC["Public sources<br/>NDMA SACHET · IMD CAP<br/>Google News · Open-Meteo"]
  SCH["EventBridge Scheduler<br/>every 30 minutes"]

  SRC --> COL["Collector Lambda<br/>dedupe · 48 h cutoff"]
  SCH --> COL
  COL --> S3[("S3<br/>raw snapshots")]
  COL -->|"new item<br/>or heavy snow"| AGENT

  subgraph AGENT["AgentCore Runtime · Strands agent"]
    direction TB
    EX["1 · Extract signals<br/>Nova 2 Lite"] --> SC["2 · Score risk<br/>plain Python"] --> PL["3 · Write alert + Plan B<br/>Nova Pro"] --> GD["4 · Guardrail<br/>allowed places only"]
    BR["AgentCore Browser<br/>built, off in the live deployment"] -.- EX
  end

  AGENT --> DDB[("DynamoDB<br/>single table")]
  AGENT -->|"alert + Plan B"| TG["Telegram bot"]
  TG --> FAM(["Family"])
  FAM -->|"Ask hotel<br/>to adjust"| TG
  TG -->|"webhook"| API

  subgraph WEB["Dashboard and API"]
    direction TB
    AMP["Amplify Hosting<br/>React dashboard"] --> API["API Gateway + Lambda<br/>trips · parse · timeline<br/>replay · webhook"]
  end

  API --> DDB
  API -->|"replay"| COL
  API -->|"approved drafts only"| SES["Amazon SES"] --> HOTEL(["Hotel"])
  PLAT["Secrets Manager · SSM<br/>CloudWatch Logs"] ~~~ DDB
```

## Data flow per tick

1. **Schedule.** EventBridge Scheduler invokes the collector Lambda every 30 minutes.
2. **Collect.** The collector fetches SACHET, the IMD CAP feed, three Google News queries and the
   Open-Meteo forecast for each road segment. It saves each raw response to S3, drops items older
   than 48 hours and anything it has already seen (`SEEN#` markers in DynamoDB), and keeps items
   whose title names a corridor place.
3. **Wake.** For each active trip, it invokes the agent runtime only if a new item names a segment
   the trip still drives, or a segment driven in the next 48 hours has 5 cm or more of snow forecast.
   A quiet tick costs no model calls.
4. **Extract.** Nova 2 Lite reads each new item and returns structured road signals: which segment,
   what status (closed, 4x4 only, one way, open), who said it, how sure. News items arrive as a
   headline and a link, with no text, so the model works from the headline. The agent also has a
   `read_article` tool that opens the link in an AgentCore Browser session and returns at most
   4,000 characters, marked as untrusted and never stored. It is switched off in the deployed agent
   (`USE_BROWSER=false`): from the cloud runtime, Google News links never reached the article.
5. **Score.** Plain Python (`agent/scoring.py`) turns signals and weather into a risk and a band
   (clear, watch or blocked) per segment, then compares with the last decision.
6. **Plan.** Only if a band got worse, Nova Pro writes the alert and a Plan B for the family's own
   itinerary. A guardrail checks the text (see below) before it goes anywhere.
7. **Tell.** The agent stores a `Decision`, a compact `RunRecord` for the dashboard timeline and, if a
   later day's drive is blocked, a hotel draft. It sends the alert to Telegram with three buttons.
8. **Approve.** Tapping "Ask hotel to adjust" calls the API's Telegram webhook. The API flips the
   draft from pending to sent in one conditional write and only then sends the email through SES.

## Why code decides and the model only reads and writes

A language model is good at turning a messy sentence ("Lahaul police: tourist vehicles halted
beyond Atal Tunnel") into a structured record, and at wording a message in a calm tone. It is a poor
judge of how worried to be. So:

- The model never sets a risk number. Bands come from a fixed formula, which is in the README and
  unit-tested. The same inputs always give the same bands, which is also what makes replays
  repeatable.
- Model confidence is snapped to 0.5, 0.7 or 0.9 before scoring, so a model that says 0.99 cannot
  tip a band.
- Whether a hotel draft exists is a rule: a future day's planned drive uses a blocked segment.
- The Plan B text is checked by code. It may only name places reachable over clear road (plus the
  day's safe stop). If it names a blocked place, or uses internal codes or overconfident phrases such
  as "cannot" or "guaranteed", the agent asks once more with the problems listed. If that fails too, a
  deterministic template is sent. The reason is recorded on the run ("Model plan rejected: named
  Sissu, which is blocked.") and shown in the dashboard's "why".

## Human approval for third parties

The agent has no way to email anyone. It can only write a draft. The draft is sent when a person taps
the button in Telegram, the send is claimed once (a repeat tap does nothing), and the sender and
recipient are fixed at deploy time. SES is still in sandbox mode, which limits it to verified
addresses.

## Cost

Measured with local replays against Bedrock on the demo trip (one snow event, four Nova 2 Lite calls
and one Nova Pro call): about 9,000 input and 800 to 900 output tokens on Nova 2 Lite and about 2,700
input and 340 output on Nova Pro, which is about **$0.008 per alert run** (Nova 2 Lite about
$0.0053, Nova Pro about $0.0033). A run where no band got worse skips the planner and costs only the
extraction part. With the browser tool on, each article read would add about $0.005 of tokens plus AgentCore
Browser session time, billed separately. Lambda, DynamoDB, S3 and API Gateway are well inside free-tier and
pennies-a-month territory at this size.

## When something fails

| Failure                                                   | What happens                                                                                                                                            |
| --------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A feed is down or returns junk                            | That feed is skipped for the tick and logged. The others still run. Items are marked seen only after the agent invoke succeeds, so nothing is lost.     |
| The agent invoke fails                                    | The collector logs it and does not mark the items seen, so the next tick retries them.                                                                  |
| The model returns invalid output                          | Extraction output is validated against a schema. A bad item is dropped and the error is logged on the run report. Nothing invalid reaches scoring.      |
| The planner breaks the guardrail                          | One retry with the problems listed, then the deterministic template. The family always gets a usable alert.                                             |
| `read_article` or the browser fails (only if switched on) | The tool returns an error string and the model falls back to the headline. The run continues.                                                           |
| Telegram send fails                                       | The decision is stored before the send, so the dashboard still shows the alert. The run is marked as not alerted and the error is logged in CloudWatch. |
| The same event arrives twice                              | A replay on an unchanged state produces an unchanged decision and no second alert.                                                                      |

## Stacks

| Stack          | Contents                                                                                   |
| -------------- | ------------------------------------------------------------------------------------------ |
| `PpbCore`      | DynamoDB single table (TTL), S3 bucket, two Secrets Manager secrets                        |
| `PpbAgent`     | arm64 container as an AgentCore Runtime, its IAM role, the runtime ARN in an SSM parameter |
| `PpbCollector` | Lambda (Python 3.12, arm64) and the EventBridge Scheduler schedule                         |
| `PpbApi`       | HTTP API and Lambda, SES permissions, CORS limited to the Amplify origin                   |

The web app is static and is deployed to Amplify Hosting with `scripts/deploy_web.sh`.
