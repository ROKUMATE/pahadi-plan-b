# Demo video: 2:50 shot list

Total 170 s. Voiceover runs at about 2.5 words a second, so each line below fits its beat.
Record at 1280×720, browser zoom 100%. Live site: https://main.d1prw1jj8bmdmo.amplifyapp.com

## Beats

| #   | Time      | On screen                                                                                                                                                | Voiceover                                                                                                                                                                                     |
| --- | --------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | 0:00–0:15 | A screenshot of a news headline about the 5 Dec Atal Tunnel night (capture one yourself, headline only), then the corridor map in the dashboard.         | "On 5 December, more than two hundred vehicles were stranded overnight near the Atal Tunnel. Families find out from scattered notices, after the road has shut."                              |
| 2   | 0:15–0:25 | Home page (`/`): headline, the sample alert card, "Built on AWS" chips.                                                                                  | "Pahadi Plan B watches your trip so you don't have to. It reads weather and official alerts and tells you early, with a plan."                                                                |
| 3   | 0:25–0:40 | `/new`: click "Use example itinerary", then Continue. Review step: the day cards, segment chips, 2WD/4x4 switch.                                         | "Paste your itinerary. A Nova model reads it and works out which road stretches each day uses. You confirm, because a model can get a day wrong."                                             |
| 4   | 0:40–0:50 | The "agent armed" step, then "Start watching".                                                                                                           | "That's all the setup. From here the agent checks every thirty minutes."                                                                                                                      |
| 5   | 0:50–1:00 | Dashboard (`/trip/fam-manali-dec26`), empty state: green map, "next check in" countdown, stat strip.                                                     | "Everything is clear right now. To show what happens next, I'll replay the 5 December closure."                                                                                               |
| 6   | 1:00–1:10 | Click "Replay Dec 5 closure". The toast "Agent is checking the corridor…" shimmers.                                                                      | "The replay feeds the agent reports written in our own words, dated to now. It runs on AgentCore Runtime."                                                                                    |
| 7   | 1:10–1:25 | AWS console: AgentCore, then CloudWatch log group of the runtime (invocation completed line). If a browser session was caught: AgentCore Built-in tools. | "Here's that run in the console. Nova 2 Lite extracts signals. For a news link with no text, it opens the page in an AgentCore Browser session."                                              |
| 8   | 1:25–1:50 | Back on the dashboard. The run card fills: stepper, alert, Plan B, the "why" list, the map turns amber and red. Expand "Why".                            | "Code scores each stretch: source, age, snow forecast. Only then does Nova Pro write an alert and a Plan B for your own days. Code checks the text, so it can't send you to a blocked place." |
| 9   | 1:50–2:05 | Phone, screen-recorded or mirrored: the Telegram alert arrives with three buttons.                                                                       | "The family gets it on Telegram, within seconds, in plain language."                                                                                                                          |
| 10  | 2:05–2:20 | Tap "Ask hotel to adjust". Telegram message edits to "sent". Cut to the inbox: the email has arrived.                                                    | "The agent can only draft messages to others. Nothing is sent until a person taps approve. Then SES sends it."                                                                                |
| 11  | 2:20–2:35 | `docs/architecture.png` full screen, slow pan left to right.                                                                                             | "Under the hood: Scheduler, Lambda, DynamoDB, AgentCore, Bedrock, API Gateway, SES, Amplify. An alert run costs under a cent."                                                                |
| 12  | 2:35–2:45 | The risk formula from the README, full screen. Highlight "snap confidence" and "the model never sets the risk".                                          | "The model reads and writes. A fixed, tested formula decides how worried to be, so the same inputs always give the same answer."                                                              |
| 13  | 2:45–2:50 | Dashboard, final frame, the map and timeline together.                                                                                                   | "Pahadi Plan B: know before the road turns."                                                                                                                                                  |

Beat 8 and the guardrail: the "why" list only mentions the guardrail when the model's Plan B was
rejected. The three live replays on 19 Dec all passed on the first try, so a live take usually shows
"plan by planning model". To show the guardrail working, run the web app in mock mode
(`cd web && npm run dev`, no `VITE_API_BASE`), open the dashboard and expand "Why": the mock run
reads "Model plan rejected: named Sissu, which is blocked." Cut it in after beat 8 with the line
"When the model names a blocked place, the check rejects it and the reason is logged."

## AWS console shots

All in us-east-1. Sign in first and pin the region; take the shot with the account menu closed
(it shows the account id).

| Beat | Console                    | URL                                                                                                                                                                                |
| ---- | -------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 7    | AgentCore runtime logs     | https://us-east-1.console.aws.amazon.com/cloudwatch/home?region=us-east-1#logsV2:log-groups/log-group/$252Faws$252Fbedrock-agentcore$252Fruntimes$252Fppb_agent-zxGFRi9VtP-DEFAULT |
| 7    | AgentCore Browser sessions | https://us-east-1.console.aws.amazon.com/bedrock-agentcore/builtInTools (Built-in tools, then Browser, then Browser sessions)                                                      |
| 7    | AgentCore runtime          | https://us-east-1.console.aws.amazon.com/bedrock-agentcore/home?region=us-east-1 then Agent runtime, then `ppb_agent`                                                              |
| 11   | Collector Lambda           | https://us-east-1.console.aws.amazon.com/lambda/home?region=us-east-1#/functions/PpbCollector-Function76856677-HfiaJxTBg5CL                                                        |
| 11   | EventBridge schedule       | https://us-east-1.console.aws.amazon.com/scheduler/home?region=us-east-1#schedules/default/PpbCollector-Tick6513F4AE-147DQUBHWFR24                                                 |
| 11   | DynamoDB table             | https://us-east-1.console.aws.amazon.com/dynamodbv2/home?region=us-east-1#item-explorer?table=PpbCore-TableCD117FA1-RO9ZJ0CXPEZW                                                   |
| 11   | S3 bucket                  | https://s3.console.aws.amazon.com/s3/buckets/ppbcore-bucket83908e77-8r1pmch1idr5?region=us-east-1                                                                                  |
| 11   | API Gateway                | https://us-east-1.console.aws.amazon.com/apigateway/main/apis?region=us-east-1 (API `ehhj62xyke`)                                                                                  |
| 11   | Amplify                    | https://us-east-1.console.aws.amazon.com/amplify/apps/d1prw1jj8bmdmo                                                                                                               |
| 10   | SES identities             | https://us-east-1.console.aws.amazon.com/ses/home?region=us-east-1#/verified-identities                                                                                            |

Resource names come from the stack outputs (`PpbCore`, `PpbAgent`, `PpbCollector`, `PpbApi`). The
AgentCore, Amplify and API Gateway paths follow the console's usual layout; the AgentCore one is
taken from the docs, which show it for us-west-2. Open each once before recording and fix any
that redirect.

About the browser shot: on 19 Dec `scripts/browser_check.py` started AgentCore Browser session
`01MA7VAQV32VHYEEPZRG649R6T`, which is now terminated. The runtime has no session recording or
S3 recording configured, so there is nothing to replay afterwards. For beat 7, either show the
Built-in tools page listing the session, or run `python scripts/browser_check.py` just before the
take and open Live view while it runs (a run takes about 25 s).

## Before each take

1. `python scripts/demo_reset.py` (needs `DEMO_CHAT_ID`, `DEMO_HOTEL_EMAIL`): clears the trip's
   decisions, runs, drafts and last 24 h of signals, re-seeds with today's dates, prints the URL.
   A replay on an unchanged state sends no alert, so do this before every take.
2. Scheduler: leave it ON so the dashboard shows the countdown (`scripts/scheduler.sh status`).
   Ticks land at :21 and :51 IST. Don't start a take within five minutes before one; a real item
   could send an alert mid-take. If it does, run step 1 again.
3. Phone on Do Not Disturb, with Telegram allowed. Mute everything else, including the mail app.
4. Browser at 100% zoom, window exactly 1280×720, bookmarks bar hidden, all other tabs closed.
5. Telegram open on the demo chat, mail open on the inbox, console tabs from the table above
   signed in and loaded, `docs/architecture.png` and the README formula ready in tabs.
6. Do a dry run of the replay once, then run step 1 again before recording.
7. Remember: each replay sends a real Telegram alert, and "Ask hotel" sends a real email to the
   demo hotel address.
