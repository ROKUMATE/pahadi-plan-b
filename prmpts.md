# Pahadi Plan B: remaining Claude Code prompts

Deadline: **midnight IST, Sun Dec 20**. Feature freeze: **Sun 6 pm**.

Run them in this order. Before each prompt, merge the previous branch and start a new one:

```bash
git checkout main && git merge --ff-only <prev-branch> && git push origin main
git checkout -b <new-branch>
```

| #   | Prompt                                           | Branch   | When          |
| --- | ------------------------------------------------ | -------- | ------------- |
| P0  | CLAUDE.md handoff (run first on the new account) | main     | now           |
| P4  | Polish + api + deploy                            | a/deploy | Sat evening   |
| P4b | Only if P4 stops on the AgentCore CDK construct  | a/deploy | if needed     |
| P4c | Debug template (anything fails after deploy)     | same     | if needed     |
| P5  | Web app + itinerary parser + Amplify             | a/web    | Sun morning   |
| P6  | Demo hardening + docs + writeup                  | a/docs   | Sun afternoon |
| P7  | Final submission check (repo goes public)        | main     | Sun ~9 pm     |

If a model isn't available on the other account, use **Sonnet 5.5 at effort xhigh** in place of Opus 5.5.

---

## P0: CLAUDE.md handoff

**Model:** Sonnet 5.5 · **Mode:** auto-accept edits · **Effort:** medium

```
Read the whole repo (README.md, shared/, agent/, collector/, replay/, api/, infra/, docs/,
git log). Write CLAUDE.md at the repo root so any new Claude Code session (or teammate)
gets full context. Keep it under ~150 lines, factual, no marketing. Include:

1. What this is: Pahadi Plan B, WeMakeDevs x AWS Winter Hacks entry (deadline midnight IST
   Sun 20 Dec 2026). An agent watches a family's winter road trip on the Delhi → Manali →
   Atal Tunnel → Sissu/Keylong corridor, reads weather/alerts/news, scores route risk per
   segment, and sends a Telegram alert with a Plan B; any message to a third party (hotel)
   needs a human tap first.
2. Architecture as it exists now (read the code, don't guess): collector tick → dedupe →
   agent (Strands; Nova 2 Lite extracts RoadSignals, deterministic scoring.assess_trip,
   Nova Pro writes alert/plan B with validation → retry → template fallback) → Telegram;
   replay path; LocalStore vs DynamoStore; Browser read_article tool.
3. Hard decisions (do not change without asking):
   - Region pinned via shared/config.py PPB_REGION (default us-east-1). Never rely on the
     default region; my CLI profile defaults to ap-south-1.
   - AWS_PROFILE=ppb (IAM user rohit-dev). Never use root.
   - Models: Nova only (Sonnet is not available on this account). Env-swappable
     EXTRACT_MODEL_ID / PLAN_MODEL_ID; no Claude-specific params.
   - Never store article text; evidence = one-line paraphrase; replay items written in our
     own words.
   - Hotel draft is a rule (future day's activity segment is red), LLM only words it;
     agent never sends to third parties.
   - Alert text: no internal codes/confidence numbers/overconfident phrases (post-check).
   - Feeds reality: SACHET serves HTML (parsed), IMD CAP feed empty since Sep 2026, Google
     News RSS titles are weak, so the LLM filters relevance; items > 48h dropped pre-model.
4. Dev commands: venv setup, pytest, ruff, the --local CLIs (collector, agent, replay,
   --demo-dates, --notify print|telegram, --invoke-local), env vars needed
   (TELEGRAM_BOT_TOKEN, DEMO_CHAT_ID, DEMO_HOTEL_EMAIL, AWS_PROFILE, PPB_REGION) and that
   they live in ~/.zshrc, so run subprocesses via `zsh -ic` if env doesn't propagate.
5. Conventions: branch per task (a/<topic>), small logical commits, never push without
   being asked, keep CI green, no secrets in code/logs/commits, folder ownership from
   CODEOWNERS.
6. Status: what's done, what's next (deploy → web → docs/video → submit).
Commit it as "docs: CLAUDE.md handoff context" on main. Don't push.
```

---

## P4: Polish, then deploy

**Before:** Docker Desktop running · `npm i -g aws-cdk` · `export DEMO_HOTEL_EMAIL=you+hotel@gmail.com` in `~/.zshrc`

**Model:** Opus 5.5 · **Mode:** plan mode · **Effort:** high

```
Context: pahadi-plan-b, branch a/deploy. Read CLAUDE.md, README, shared/, agent/,
collector/, api/, infra/ first. AWS_PROFILE=ppb (IAM admin), project region
PPB_REGION=us-east-1 via shared/config.py. Run AWS commands through `zsh -ic` if env vars
don't reach subprocesses.

## 0. Demo polish (small, do first, own commit)
- Alerts must read like a human wrote them: no internal codes (restricted_4x4, 2wd,
  segment ids), no confidence numbers. Format sources as "Kullu Police, 12 min ago".
  Add a deterministic post-check on alert_text/plan_b: banned tokens
  [restricted_4x4, one_way, confidence, segment ids, "2wd"] and overconfident phrases
  ["cannot", "will not be able", "impossible", "guaranteed"] → retry once with the
  problems listed, else the template fallback. The template must follow the same rules.
- Hotel draft becomes a rule, not an LLM choice: create a Draft iff a FUTURE day's
  planned activity uses a segment that is red in this decision. The LLM only words the
  request (hotel_request text); if it returns None, use a template sentence.
- Snap extracted confidence to {0.5, 0.7, 0.9} before scoring, to cut band flip-flop.
- Persist a RunReport per agent run under the trip (SK "RUN#<utc iso>") with: trigger,
  items_in, items_kept, items_rejected (title + reason, short), articles_opened (count),
  signals_saved, bands, alerted, draft_id, models used, tokens, duration_ms. Add the key
  builder to shared/keys.py. The web timeline will show these as the agent's steps.
- Update tests. Re-run the replay once with --notify print and paste the alert.

## 1. Implement api/ (it's still stubs) per docs/api.md (update the doc to match)
Lambda (Python 3.12, arm64), routes on an HTTP API:
- POST /trips: create trip + days (body: label, vehicle, start_date, days[{date,
  segment_ids, activity}], chat_id optional) → store. Return trip_id.
- GET /trips/{id} → trip + days + latest decision.
- GET /trips/{id}/timeline → newest first (limit 50): decisions (bands, risks, why,
  alert_text, plan_b), run reports, drafts with status, merged and sorted by time.
- POST /replay {trip_id} → async-invoke the collector Lambda with
  {"mode":"replay","trip_id":...} (InvocationType=Event), return 202. (API Gateway's 30s
  limit is too short to wait for the agent.)
- POST /telegram/webhook: verify header X-Telegram-Bot-Api-Secret-Token against secret
  "ppb/telegram-webhook-secret" (reject otherwise). Handle callback_query:
    ack:<trip>:<ts> → answerCallbackQuery "Noted" + edit message to append "✅ Acknowledged"
    approve:<draft_id> → send the draft via SES (sesv2 send_email, from SENDER_EMAIL env)
      → mark SENT → edit message "📨 Sent to hotel"; already SENT → idempotent no-op
    ignore:<id> → mark IGNORED if draft → edit message "Ignored"
  Always return 200 fast to Telegram.
- CORS: allow GET/POST from any origin for now (web comes later).
Unit tests with fakes (no network): webhook auth reject, each callback path, idempotent
approve, replay returns 202 and calls invoke with Event.

## 2. Collector Lambda gets a replay mode
handler(event): if event.mode == "replay": build the payload from replay/items.json via
replay.shift(now) for event.trip_id and invoke the agent runtime; else normal tick.
Lambda package must include shared/, collector/, replay/ (asset root = repo root, exclude
web/, infra/, tests, .local, cdk.out, .venv, node_modules).

## 3. infra/ (CDK v2, Python), all in PPB_REGION
- core_stack: keep; add secret "ppb/telegram-webhook-secret" (generated value).
- agent_stack: build agent/Dockerfile as linux/arm64 DockerImageAsset; create the
  AgentCore runtime. Check whether the installed aws-cdk-lib has an AgentCore L1
  (e.g. aws_bedrockagentcore.CfnRuntime). If yes, use it. If not, STOP and tell me.
  Execution role: bedrock InvokeModel/InvokeModelWithResponseStream on the two Nova
  profiles + underlying foundation models, DynamoDB RW on the table, secret read (bot
  token), AgentCore browser session actions, CloudWatch logs, ECR pull. Env: PPB_TABLE,
  PPB_BUCKET, PPB_REGION, EXTRACT_MODEL_ID, PLAN_MODEL_ID, USE_BROWSER=true. Write the
  runtime ARN to SSM /ppb/agent-runtime-arn. Output the ARN.
- collector_stack: Lambda (arm64, 3 min timeout, 512 MB) with deps bundled; IAM for
  table/bucket/SSM read/invoke agent runtime; EventBridge Scheduler rate(30 minutes),
  with a CDK context flag `scheduleEnabled` (default true) so I can pause it.
- api_stack: HTTP API + Lambda; IAM: table RW, both secrets read, sesv2 SendEmail,
  lambda:InvokeFunction on the collector. Env: SENDER_EMAIL, DEMO_HOTEL_EMAIL from
  context/env. Output the API URL.
- CDK assertion tests: each stack synthesizes and has the key resources.

## 4. Scripts (scripts/ at repo root, own commit)
- scripts/ses_verify.py: create SES email identities for SENDER_EMAIL and
  DEMO_HOTEL_EMAIL (skip if present), print verification status.
- scripts/seed_demo_trip.py: write the fixture trip to DynamoDB with days shifted so
  day 1 = today (IST), chat_id from DEMO_CHAT_ID, hotel email from DEMO_HOTEL_EMAIL.
  Print the trip_id.
- scripts/set_webhook.py: read API URL from stack outputs + webhook secret, call Telegram
  setWebhook with secret_token and allowed_updates ["callback_query","message"]; then
  getWebhookInfo and print it (token never printed).

## 5. Deploy and smoke test (run it, don't just write it)
cdk bootstrap (if needed) → cdk deploy --all --require-approval never → put the bot token:
aws secretsmanager put-secret-value --secret-id ppb/telegram-bot-token --secret-string
"$TELEGRAM_BOT_TOKEN" (never echo it) → ses_verify (then pause and tell me to click the
verification emails; wait for me) → seed_demo_trip → set_webhook →
curl -X POST <api>/replay -d '{"trip_id":"..."}' → tail the collector + agent runtime logs
until the run finishes → confirm a decision exists via GET /trips/{id}/timeline.
Then tell me to tap the buttons in Telegram, and verify the draft flipped to SENT.

## Rules
- Commits on a/deploy: (0) polish, (1) api, (2) collector replay mode, (3) infra,
  (4) scripts. Don't push.
- ruff/format/pytest clean. No secrets in code, logs or commits.
- Report: stack outputs, what you deployed, smoke-test results, CloudWatch log excerpts on
  failure, and the command to pause the scheduler.
```

---

## P4b: Fallback if P4 stops on the AgentCore CDK construct

**Model:** Opus 5.5 · **Mode:** plan mode · **Effort:** high

```
The installed aws-cdk-lib has no usable AgentCore runtime construct. Switch the agent
deploy to the bedrock-agentcore-starter-toolkit, keep everything else in CDK.

1. pip install bedrock-agentcore-starter-toolkit into a tools venv (not agent/
   requirements). Run `agentcore --help` and the subcommand helps; use the real flags you
   see, don't guess.
2. Create the execution role in CDK (agent_stack keeps only the IAM role + SSM parameter
   placeholder) with the same permissions as planned; output its ARN.
3. scripts/deploy_agent.sh: agentcore configure with entrypoint agent/app.py, that role,
   region from PPB_REGION, env vars (PPB_TABLE, PPB_BUCKET, PPB_REGION, EXTRACT_MODEL_ID,
   PLAN_MODEL_ID, USE_BROWSER=true); then `agentcore launch` (CodeBuild/arm64 if it
   offers it, so local Docker isn't required). Make sure shared/ ends up in the
   container (adjust the requirements/entrypoint layout if the toolkit only packages one
   folder, e.g. a build step that copies shared/ next to agent/).
4. After launch, write the runtime ARN to SSM /ppb/agent-runtime-arn.
5. Invoke it once with shared/fixtures/new_items.json (agentcore invoke or boto3) and
   show the response. Then continue P4 step 5 (smoke test) from where it stopped.
Commit as "feat(infra): deploy agent via AgentCore starter toolkit". Don't push.
```

---

## P4c: Debug template (paste the error under it)

**Model:** Opus 5.5 · **Mode:** auto-accept edits · **Effort:** high

```
Something failed after deploy. Error/symptom below. Diagnose from real evidence first:
CloudWatch logs for the collector Lambda, api Lambda and the AgentCore runtime (last 30
min), stack outputs, IAM role policies, and the exact request. State the root cause in
one or two sentences before changing anything. Fix the smallest thing, redeploy only the
affected stack, re-run the failing step, and show it passing. Don't weaken auth (webhook
secret) or widen IAM to "*" to make it pass. Commit the fix on the current branch.

<paste error here>
```

---

## P5: Web app + itinerary parser + Amplify

**Model:** Sonnet 5.5 · **Mode:** plan mode · **Effort:** high

```
Context: pahadi-plan-b, branch a/web. Read CLAUDE.md, docs/api.md, shared/schemas.py,
shared/corridor.py, api/handler.py first. The backend is deployed; API URL is in the
ApiStack output (read it with aws cloudformation describe-stacks, region PPB_REGION).
Goal: a clean, demo-ready web app judges will see in the video ("Design and usability").

## 1. Backend addition (small, api/ only, own commit)
POST /trips/parse {text} → call Bedrock converse on EXTRACT_MODEL_ID (boto3, region from
shared/config.py, no Strands) to turn a pasted itinerary ("Dec 26 drive Delhi to Manali,
27 Sissu snow day, 28 Solang, 29 back") into {label, vehicle guess or null, days[{date,
segment_ids, activity}]}. Give the model the corridor segments + aliases; validate with
pydantic + corridor ids; one retry with errors; return 422 with a message if still
invalid. Never auto-create the trip: the UI shows the parsed days for the user to confirm.
Deploy only the api stack. Unit test with a fake client.

## 2. web/ (Vite + React + TypeScript), mobile-friendly
- Stack: Vite, React, TypeScript, react-leaflet with OpenStreetMap tiles (attribution
  shown), plain CSS modules or Tailwind (pick one, keep it light). No component library
  needed.
- api.ts: one client, base URL from VITE_API_URL; mock mode from public/mock/*.json
  (copied from shared/fixtures) when unset.
- Pages:
  1. Setup: textarea "Paste your itinerary" → Parse → editable day list (date, activity,
     segment chips toggleable from the corridor list) + vehicle toggle (2WD / 4x4) +
     Telegram chat id field (prefilled from VITE_DEMO_CHAT_ID if set) → Create trip →
     go to dashboard.
  2. Dashboard /trip/:id:
     - Map: corridor segments as polylines coloured by band (green #2e7d32, amber
       #f9a825, red #c62828), segment names on hover/tap, legend.
     - Day strip: each trip day with its activity and worst band that day.
     - "Agent activity" timeline (newest first, polls every 5 s for 2 min after replay,
       else every 60 s): for each run show the steps from RunReport in plain words
       ("Checked 4 items → 3 were road reports, 1 travel guide skipped → opened 1 article
       in a cloud browser → risk changed on 3 segments → alert sent on Telegram → hotel
       request waiting for approval"), then the alert text and Plan B, then draft status
       (PENDING / SENT / IGNORED) with a badge. Collapsible "why" list per decision.
     - "Replay Dec 5 closure" button → POST /replay → toast "Agent is checking…" →
       timeline updates when the run lands. Label it clearly as a replay of a real event.
     - Small footer: "Advisory only. Follow police and district administration
       instructions."
- Look: calm winter palette (snow white, slate, a deep blue accent), good contrast,
  readable at 1280×720 for screen recording, no emoji overload. Loading and error states
  everywhere; empty timeline state explains what will appear.
- Accessibility basics: labels on inputs, buttons are buttons, colour is never the only
  signal (band text next to colour).

## 3. Deploy on Amplify Hosting (manual deploy, repo stays private)
scripts/deploy_web.sh: npm ci && npm run build with VITE_API_URL from the stack output →
zip dist/ → if no Amplify app "pahadi-plan-b-web" exists, create it + branch "main"
(aws amplify create-app / create-branch, region PPB_REGION) → create-deployment → upload
the zip to the returned URL → start-deployment → poll get-job until SUCCEED → print the
app URL (https://main.<appId>.amplifyapp.com). Add the Amplify URL to the API's CORS
allowed origins (keep "*" only if tightening breaks something; say which).

## 4. Verify (run it)
npm run build and npm run lint clean; open the deployed URL; create a trip via the parser
with the sample itinerary; trigger Replay; confirm the timeline shows the run steps and
alert within ~60 s and the Telegram message arrives. Take screenshots of the setup page,
dashboard before replay and after replay into docs/screenshots/ (use Playwright from a
tools venv if available; otherwise tell me to take them).

Commits on a/web: (1) parse endpoint, (2) web app, (3) Amplify deploy script. Don't push.
Report the Amplify URL, the API URL, and anything that's mocked.
```

---

## P6: Demo hardening, docs, writeup

**Model:** Sonnet 5.5 · **Mode:** auto-accept edits · **Effort:** medium

```
Context: pahadi-plan-b, branch a/docs. Read CLAUDE.md, README, every docs/ file, stack
outputs. Everything is deployed. Goal: make the demo repeatable and the repo/writeup
judge-ready. Judging criteria: Idea and impact, Built on AWS, Design and usability, The
execution, The demo video. Judges only see the repo, the video and the writeup.

## 1. Demo reset (own commit)
scripts/demo_reset.py: for the demo trip, delete its decisions, run reports, drafts and
signals on its segments from the last 24h; re-seed the trip with today's dates; print the
dashboard URL. Also scripts/scheduler.sh on|off to enable/disable the collector schedule.
Run both once to prove they work, then leave the scheduler ON.

## 2. docs/architecture.md
Mermaid diagram of the real deployed system (Scheduler → collector Lambda → S3 +
DynamoDB → AgentCore Runtime (Strands; Nova 2 Lite extract; AgentCore Browser; scoring;
Nova Pro plan) → Telegram; API Gateway + api Lambda (trips, timeline, parse, replay,
webhook) → SES; Amplify web). Render it to docs/architecture.png with
`npx -y @mermaid-js/mermaid-cli` (1600px wide, white background). Short sections:
data flow per tick, why code decides and the LLM extracts/writes, human approval for
third-party messages, cost per run (use the measured numbers from git history/notes:
≈$0.004–0.008 per agent run), failure handling (feed down, model output invalid,
browser fails).

## 3. README.md (rewrite for judges, top to bottom)
Title + one-line pitch; the problem in 3 sentences (Dec 5 2026 Atal Tunnel event:
200+ vehicles stranded overnight; tourists check IMD/police/district notices by hand);
screenshot; demo video link placeholder; architecture.png; "Where AWS fits" table
(service → what it does here: Bedrock Nova 2 Lite, Nova Pro, AgentCore Runtime,
AgentCore Browser, Lambda, EventBridge Scheduler, DynamoDB, S3, API Gateway, SES,
Secrets Manager, SSM, Amplify Hosting, CloudWatch); how the agent decides (risk formula in
a code block); honest limitations (no official road-status API; news lag; SACHET Hindi
alerts partly missed; IMD feed empty; Nova Pro planner needs guardrails; one corridor
only; advisory not a safety system); run locally; deploy; repo layout; credits/licences
for OSS libraries and data sources (Open-Meteo CC BY 4.0 attribution, OpenStreetMap
attribution, NDMA SACHET, Google News RSS links only); AI tools used (Claude Code with the
models actually used; Amazon Nova at runtime). Add MIT LICENSE.

## 4. docs/writeup.md (for the submission form, ≤ 500 words)
Sections: Problem, What we built, How it works, Where AWS fits (concrete, matches the
video), Challenges (messy/contradictory sources, model overconfidence → guardrails,
Sonnet unavailable → Nova-only), What's next (more corridors, CAP file parsing for Hindi
alerts, push to SACHET-style geo alerts), AI tools used. Plain, human tone, no hype words.

## 5. docs/video-shotlist.md
A 2:50 shot list with exact timings, what's on screen, and the voiceover line for each
beat: problem (news headline screenshot, our own words) → paste itinerary → parsed days →
dashboard → Replay → AgentCore runtime console + Browser session (if a run opens an
article) → timeline fills → Telegram alert on phone → tap "Ask hotel" → SES email arrives
→ architecture.png with AWS services → scoring formula → close. Include the exact AWS
console URLs (region us-east-1, resource names from stack outputs) for each console shot.

Commits on a/docs, one per section. Don't push. Paste the README's first 40 lines.
```

---

## P7: Final submission check (Sun ~9 pm)

**Model:** Sonnet 5.5 · **Mode:** plan mode (it makes the repo public; review first) · **Effort:** medium

```
Final pre-submission check for pahadi-plan-b. Do these in order, report each result,
and ASK me before anything irreversible.

1. git status clean on main; all branches merged; pytest, ruff, web build pass.
2. Secret scan of the full history: run gitleaks (brew or docker) or, if unavailable,
   grep the full `git log -p` for bot token patterns (\d{8,10}:[A-Za-z0-9_-]{35}),
   AKIA[0-9A-Z]{16}, aws_secret, "BEGIN PRIVATE KEY", @gmail.com addresses that aren't
   meant to be public. If anything is found, STOP and tell me (don't rewrite history
   without asking).
3. Commit dates: print first and last commit dates; confirm all are within
   17–20 Dec 2026 (the hackathon window).
4. README: demo video link placeholder replaced (ask me for the YouTube URL), live URL
   present, screenshots render, LICENSE present, credits present, AI tools listed.
5. Live check: Amplify URL loads; GET /trips/{demo}/timeline returns data; scheduler ON.
6. Ask me, then: gh repo edit ROKUMATE/pahadi-plan-b --visibility public
   --accept-visibility-change-consequences, and open the repo URL in a signed-out
   context (curl -I) to confirm it's public.
7. Print the final submission bundle: repo URL, video URL, writeup text from
   docs/writeup.md, live URL.
```

---

## Manual steps that no prompt does for you

- **SES:** click both verification emails when P4 pauses.
- **Telegram:** tap the buttons during the P4 smoke test.
- **Video (Sun 6–9 pm):** record at 1280×720 or 1920×1080. Run `scripts/demo_reset.py` before each take. Keep it **under 3:00**, upload to YouTube as **Unlisted**, and open the link in a private window to check it plays.
- **Submit** on the hackathon form before midnight. Aim for 10–11 pm.
- **After judging:** `scripts/scheduler.sh off`, or `cdk destroy --all`, so the credits aren't drained.
