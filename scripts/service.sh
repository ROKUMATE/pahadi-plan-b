#!/usr/bin/env bash
# Stop, start or inspect the whole running service with one command.
#
#   scripts/service.sh status   what is on or off right now (changes nothing)
#   scripts/service.sh stop     tick OFF + Telegram webhook removed: nothing runs by itself and
#                               button taps are ignored. Data, code and the web app stay as they are.
#   scripts/service.sh start    tick ON + webhook registered again + a health check
#
# Everything else (Lambda, API Gateway, AgentCore, DynamoDB, Amplify) is on-demand: it costs
# nothing while nothing calls it. Needs AWS credentials (AWS_PROFILE) and, for the Telegram part,
# TELEGRAM_BOT_TOKEN or the Secrets Manager secret. Run it as `zsh -ic 'scripts/service.sh ...'`
# if your env vars live in ~/.zshrc. Does not touch the demo trip: run scripts/demo_reset.py for that.
set -euo pipefail

REGION="${PPB_REGION:-us-east-1}"
cd "$(dirname "$0")/.."
# shellcheck source=scripts/_env.sh
source scripts/_env.sh
PY=python3

api_url() {
  aws --region "$REGION" cloudformation describe-stacks --stack-name PpbApi \
    --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text
}

health() {
  local url code
  url="$(api_url)"
  code="$(curl -s -o /dev/null -w '%{http_code}' "$url/trips/fam-manali-dec26" || true)"
  echo "api: $url/trips/fam-manali-dec26 -> HTTP $code (200 = demo trip exists, 404 = API up but trip not seeded)"
}

case "${1:-status}" in
  status)
    scripts/scheduler.sh status
    echo "--- telegram webhook"
    "$PY" scripts/set_webhook.py --status | grep -E "^(url|pending_update_count|last_error_message)" \
      | sed -E 's#(https://)[^/]+#\1<api-host>#'
    echo "--- api"
    health
    ;;
  stop)
    scripts/scheduler.sh off
    "$PY" scripts/set_webhook.py --delete >/dev/null
    echo "stopped: tick is OFF and the Telegram webhook is removed."
    scripts/service.sh status
    ;;
  start)
    scripts/scheduler.sh on
    "$PY" scripts/set_webhook.py >/dev/null
    echo "started: tick is ON and the Telegram webhook is registered."
    scripts/service.sh status
    echo "Tip: run 'python scripts/demo_reset.py' for a clean demo, then replay from the dashboard."
    ;;
  *)
    echo "usage: $0 status|stop|start" >&2
    exit 2
    ;;
esac
