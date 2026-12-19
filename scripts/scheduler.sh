#!/usr/bin/env bash
# Turn the 30-minute collector schedule on or off (it spends Bedrock tokens on every tick).
#
#   scripts/scheduler.sh on|off|status
#
# It redeploys only PpbCollector with the scheduleEnabled context flag, so CDK stays the source
# of truth. PpbApi is not touched; if you ever deploy it, pass -c webOrigin=<Amplify URL> or CORS
# falls back to "*". Needs Docker or uv (Lambda bundling) and AWS credentials (AWS_PROFILE).
set -euo pipefail

REGION="${PPB_REGION:-us-east-1}"
WEB_ORIGIN="${WEB_ORIGIN:-https://main.d1prw1jj8bmdmo.amplifyapp.com}"
cd "$(dirname "$0")/.."
# shellcheck source=scripts/_env.sh
source scripts/_env.sh

state() {
  local name
  name="$(aws --region "$REGION" cloudformation describe-stacks --stack-name PpbCollector \
    --query "Stacks[0].Outputs[?OutputKey=='ScheduleName'].OutputValue" --output text)"
  aws --region "$REGION" scheduler get-schedule --name "$name" \
    --query '[State,ScheduleExpression]' --output text
}

case "${1:-status}" in
  on | off)
    flag=true
    [[ "$1" == "off" ]] && flag=false
    (cd infra && npx -y aws-cdk@2 deploy PpbCollector --exclusively --require-approval never \
      -c "scheduleEnabled=$flag" -c "webOrigin=$WEB_ORIGIN")
    echo "schedule (state, expression): $(state)"
    ;;
  status)
    echo "schedule (state, expression): $(state)"
    ;;
  *)
    echo "usage: $0 on|off|status" >&2
    exit 2
    ;;
esac
