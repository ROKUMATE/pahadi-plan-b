# Pahadi Plan B

Demo video: https://www.youtube.com/watch?v=xLJsMR6qh5M

## Problem

On 5 December 2026 more than 200 vehicles spent a night stranded near the Atal Tunnel after snow.
Families driving Delhi → Manali → Sissu check police posts, district notices, IMD and local news by
hand, usually after the road has already shut.

## What we built

An agent that watches one trip. You paste your itinerary, it works out which road stretches each day
uses, and every 30 minutes it checks weather and road reports for them. When one turns
amber or red it sends a Telegram alert and a Plan B for your own plan ("stay in Manali; the agent checks again by 00:58 IST; if the road is still shut,
swap Monday with Wednesday").
If a later day's drive is blocked, it drafts a hotel message, sent only after you tap approve. The dashboard shows the map and a timeline of what the agent did and why.

## How it works

EventBridge Scheduler wakes a collector Lambda. It fetches NDMA SACHET, IMD, Google News and
Open-Meteo, drops old and duplicate items, and calls the agent only when something new touches the
trip. On AgentCore Runtime (Strands), Nova 2 Lite turns each report into a structured signal. A plain-Python formula scores each segment. Only if a band
got worse does Nova Pro write the alert and Plan B. Code, not the model, decides risk, whether a hotel
draft exists, and whether the Plan B text may go out.

## Where AWS fits

Bedrock Nova 2 Lite and Nova Pro; AgentCore Runtime; Lambda and EventBridge Scheduler
for the tick; DynamoDB for trips, decisions and runs; S3 for raw feed snapshots; API Gateway and
Lambda for the web app and Telegram webhook; SES for approved hotel emails; Secrets Manager and SSM
for the bot token and runtime ARN; Amplify Hosting; CloudWatch. An alert run costs about $0.008 in
tokens.

## Challenges

- Sources contradict each other and lag. Reports are weighed by source and age; a newer "open"
  report damps older bad news.
- The planner kept naming blocked places. Now it gets a closed list of places reachable over clear
  road, code checks its answer, and a template replaces it if it still fails. The timeline shows why.
- Sonnet was unavailable, so everything runs on Nova.
- A 2024 news item was read as current, so anything older than 48 hours is now dropped.
- CARTO map tiles needed an API key, so the map uses Esri's basemap.
- AgentCore Browser reached articles from a laptop but not from the cloud runtime, where Google News
  links never redirected. We switched it off; the agent reads headlines.

## What's next

More corridors; it watches one today. Parsing SACHET's Hindi CAP files, which we mostly miss today. Sign-in for the web
app and replay endpoint.

## AI tools used

Claude Code (Claude Opus 5.5 and Claude Sonnet 5.5) for building; Amazon Nova 2 Lite and Nova Pro at runtime.
