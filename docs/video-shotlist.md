# Demo video: 2:50 shot list

Total 170 s. Voiceover runs at about 2.5 words a second, so each line below fits its beat.
Record at 1280×720, browser zoom 100%. Live site: https://main.d1prw1jj8bmdmo.amplifyapp.com

## Beats

| #   | Time      | On screen                                                                                                                                        | Voiceover                                                                                                                                                                                                                                                                                                                  |
| --- | --------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | 0:00–0:15 | A screenshot of a news headline about the 5 Dec Atal Tunnel night (capture one yourself, headline only), then the corridor map in the dashboard. | "On December 5th, heavy snow near the Atal Tunnel trapped more than two hundred cars overnight. Families driving to Manali check police posts, weather warnings and news by hand, usually after the road has already shut. This is Pahadi Plan B: an agent on AWS that watches your trip and tells you what to do instead" |
| 2   | 0:15–0:25 | Home page (`/`): headline, the sample alert card, "Built on AWS" chips.                                                                          | "Pahadi Plan B watches your trip so you don't have to. It reads weather and official alerts and tells you early, with a plan."                                                                                                                                                                                             |
| 3   | 0:25–0:40 | `/new`: click "Use example itinerary", then Continue. Review step: the day cards, segment chips, 2WD/4x4 switch.                                 | "Paste your itinerary. A Nova model reads it and works out which road stretches each day uses. You confirm, because a model can get a day wrong."                                                                                                                                                                          |
| 4   | 0:40–0:50 | The "agent armed" step, then "Start watching".                                                                                                   | "That's all the setup. From here the agent checks every thirty minutes."                                                                                                                                                                                                                                                   |
| 5   | 0:50–1:00 | Dashboard (`/trip/fam-manali-dec26`), empty state: green map, "next check in" countdown, stat strip.                                             | "Everything is clear right now. To show what happens next, I'll replay the 5 December closure."                                                                                                                                                                                                                            |
| 6   | 1:00–1:10 | Click "Replay Dec 5 closure". The toast "Agent is checking the corridor…" shimmers.                                                              | "The replay feeds the agent reports written in our own words, dated to now. It runs on AgentCore Runtime."                                                                                                                                                                                                                 |
| 7   | 1:10–1:25 | AWS console: AgentCore runtime page, then the CloudWatch log group of the runtime (the "Invocation completed" line).                             | "Here's that run in the console, on AgentCore Runtime. Nova 2 Lite reads each report and turns it into a structured signal."                                                                                                                                                                                               |
| 8   | 1:25–1:50 | Back on the dashboard. The run card fills: stepper, alert, Plan B, the "why" list, the map turns amber and red. Expand "Why".                    | "Code scores each stretch: source, age, snow forecast. Only then does Nova Pro write an alert and a Plan B for your own days. Code checks the text, so it can't send you to a blocked place."                                                                                                                              |
| 9   | 1:50–2:05 | Phone, screen-recorded or mirrored: the Telegram alert arrives with three buttons.                                                               | "The family gets it on Telegram, within seconds, in plain language."                                                                                                                                                                                                                                                       |
| 10  | 2:05–2:20 | Tap "Ask hotel to adjust". Telegram message edits to "sent". Cut to the inbox: the email has arrived.                                            | "The agent can only draft messages to others. Nothing is sent until a person taps approve. Then SES sends it."                                                                                                                                                                                                             |
| 11  | 2:20–2:35 | `docs/architecture.png` full screen, slow pan left to right.                                                                                     | "Under the hood: Scheduler, Lambda, DynamoDB, AgentCore, Bedrock, API Gateway, SES, Amplify. An alert run costs under a cent."                                                                                                                                                                                             |
| 12  | 2:35–2:45 | The risk formula from the README, full screen. Highlight "snap confidence" and "the model never sets the risk".                                  | "The model reads and writes. A fixed, tested formula decides how worried to be, so the same inputs always give the same answer."                                                                                                                                                                                           |
| 13  | 2:45–2:50 | Dashboard, final frame, the map and timeline together.                                                                                           | "Pahadi Plan B: know before the road turns."                                                                                                                                                                                                                                                                               |

Beat 8 and the guardrail: the "why" list only mentions the guardrail when the model's Plan B was
rejected. The three live replays on 19 Dec all passed on the first try, so a live take usually shows
"plan by planning model". To show the guardrail working, run the web app in mock mode
(`cd web && npm run dev`, no `VITE_API_URL`), open the dashboard and expand "Why": the mock run
reads "Model plan rejected: named Sissu, which is blocked." Cut it in after beat 8 with the line
"When the model names a blocked place, the check rejects it and the reason is logged."

## AWS console shots

All in us-east-1. Sign in first and pin the region; take each shot with the account menu closed (it
shows the account id).

**Status of these links.** The resources below were checked against the live account on 20 Dec
(each exists in us-east-1, names from the stack outputs). The console pages themselves were **not
opened**, because that needs an interactive sign-in. Deep links marked "standard" use AWS's usual
pattern; for the pages where we could not confirm a deep link, the row gives the documented landing
page and the click path instead. Open each once before recording.

| Beat | Page                    | Open this                                                                                                                                                                          | Then                                                                                             |
| ---- | ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------ |
| 7    | AgentCore runtime logs  | https://us-east-1.console.aws.amazon.com/cloudwatch/home?region=us-east-1#logsV2:log-groups/log-group/$252Faws$252Fbedrock-agentcore$252Fruntimes$252Fppb_agent-zxGFRi9VtP-DEFAULT | Standard deep link. Open the newest log stream; look for the `read_article host=…` line.         |
| 7    | AgentCore runtime       | https://us-east-1.console.aws.amazon.com/bedrock-agentcore/home?region=us-east-1                                                                                                   | Documented landing page. Left menu: Runtime, then agent `ppb_agent` (id `ppb_agent-zxGFRi9VtP`). |
| 11   | Collector Lambda        | https://us-east-1.console.aws.amazon.com/lambda/home?region=us-east-1#/functions/PpbCollector-Function76856677-HfiaJxTBg5CL                                                        | Standard deep link.                                                                              |
| 11   | EventBridge schedule    | https://us-east-1.console.aws.amazon.com/scheduler/home?region=us-east-1#schedules/default/PpbCollector-Tick6513F4AE-147DQUBHWFR24                                                 | Standard deep link. State must read Enabled, rate(30 minutes).                                   |
| 11   | DynamoDB table          | https://us-east-1.console.aws.amazon.com/dynamodbv2/home?region=us-east-1#item-explorer?table=PpbCore-TableCD117FA1-RO9ZJ0CXPEZW                                                   | Standard deep link. Pick the table, then Scan to show `RUN#` and `DECISION#` items.              |
| 11   | S3 bucket               | https://s3.console.aws.amazon.com/s3/buckets/ppbcore-bucket83908e77-8r1pmch1idr5?region=us-east-1&tab=objects                                                                      | Standard deep link.                                                                              |
| 11   | API Gateway             | https://us-east-1.console.aws.amazon.com/apigateway/main/apis?region=us-east-1                                                                                                     | Landing list. Click `HttpApi` (id `ehhj62xyke`), then Routes.                                    |
| 11   | Amplify                 | https://us-east-1.console.aws.amazon.com/amplify/home?region=us-east-1                                                                                                             | Documented landing page. Click `pahadi-plan-b-web` (id `d1prw1jj8bmdmo`), then Hosting.          |
| 10   | SES verified identities | https://us-east-1.console.aws.amazon.com/ses/home?region=us-east-1                                                                                                                 | Documented landing page. Left menu, under Configuration: Verified identities.                    |

If a "standard" deep link lands on a list instead of the resource, click the name from the "Then"
column: the names are exact. Fix the URL in this file if you find a better one.

**No browser shot.** The AgentCore Browser tool is switched off in the live deployment, so do not show
or mention it as working. After a fix, `read_article` logs one line per call (`host`, `status`,
`title`, `chars_returned`, `duration_ms`). From the cloud it read
`host=news.google.com title="Google News" chars_returned=85`: Google's own page, not the article. Only
if a future run logs a real article host and thousands of characters is it worth a shot (set
`USE_BROWSER` to `"true"` in `infra/agent_stack.py`, redeploy `PpbAgent`, run
`python scripts/browser_check.py`, open the AgentCore Browser page from the console's left menu).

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
