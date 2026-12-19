#!/usr/bin/env bash
# Build web/ against the deployed API and publish it on Amplify Hosting with a manual deployment
# (no repo connection, so the repo can stay private). Creates the app "pahadi-plan-b-web" and its
# branch "main" on first run; later runs only upload a new build.
#
#   AWS_PROFILE=ppb scripts/deploy_web.sh
#
# VITE_DEMO_CHAT_ID / VITE_DEMO_HOTEL_EMAIL are only baked into the (public) bundle if you export
# them yourself. After the first run, tighten the API's CORS to the printed origin:
#   cd infra && npx -y aws-cdk@2 deploy PpbApi --exclusively -c webOrigin=<url> ...
set -euo pipefail

cd "$(dirname "$0")/.."
REGION="${PPB_REGION:-us-east-1}"
APP_NAME="pahadi-plan-b-web"
BRANCH="main"
aws_() { aws --region "$REGION" "$@"; }

API_URL="$(aws_ cloudformation describe-stacks --stack-name PpbApi \
  --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text)"
[[ "$API_URL" == https://* ]] || { echo "PpbApi ApiUrl not found (is the stack deployed?)" >&2; exit 1; }
echo "API: $API_URL"

echo "Building web/ ..."
# The dashboard's "next check in mm:ss": the collector schedule fires every 30 minutes from the
# time it was created or last changed, so bake that anchor (and whether it is on) into the build.
SCHEDULE="$(aws_ cloudformation describe-stacks --stack-name PpbCollector \
  --query "Stacks[0].Outputs[?OutputKey=='ScheduleName'].OutputValue" --output text 2>/dev/null || true)"
TICK_ANCHOR=""
TICK_ENABLED="true"
if [[ -n "$SCHEDULE" && "$SCHEDULE" != "None" ]]; then
  TICK_ANCHOR="$(aws_ scheduler get-schedule --name "$SCHEDULE" --query LastModificationDate --output text)"
  [[ "$(aws_ scheduler get-schedule --name "$SCHEDULE" --query State --output text)" == "ENABLED" ]] || TICK_ENABLED="false"
fi
echo "Tick anchor: ${TICK_ANCHOR:-none (counts to :00/:30)}, schedule enabled: $TICK_ENABLED"

(cd web && npm ci --no-audit --no-fund &&
  VITE_API_URL="$API_URL" VITE_TICK_ANCHOR="$TICK_ANCHOR" VITE_TICK_ENABLED="$TICK_ENABLED" npm run build)

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
(cd web/dist && zip -qr "$WORK/dist.zip" .)

# SPA rewrite: any path without a file extension (and not a known asset type) serves index.html,
# so reloading /trip/<id> works.
cat > "$WORK/rules.json" <<'RULES'
[{"source": "</^[^.]+$|\\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json)$)([^.]+$)/>",
  "target": "/index.html", "status": "200"}]
RULES

APP_ID="$(aws_ amplify list-apps --query "apps[?name=='$APP_NAME'].appId | [0]" --output text)"
if [[ -z "$APP_ID" || "$APP_ID" == "None" ]]; then
  echo "Creating Amplify app $APP_NAME ..."
  APP_ID="$(aws_ amplify create-app --name "$APP_NAME" --platform WEB \
    --custom-rules "file://$WORK/rules.json" --query app.appId --output text)"
else
  aws_ amplify update-app --app-id "$APP_ID" --custom-rules "file://$WORK/rules.json" >/dev/null
fi
if ! aws_ amplify get-branch --app-id "$APP_ID" --branch-name "$BRANCH" >/dev/null 2>&1; then
  aws_ amplify create-branch --app-id "$APP_ID" --branch-name "$BRANCH" --stage PRODUCTION >/dev/null
fi

read -r JOB_ID UPLOAD_URL < <(aws_ amplify create-deployment --app-id "$APP_ID" \
  --branch-name "$BRANCH" --query '[jobId, zipUploadUrl]' --output text)
curl -sf -X PUT -H "Content-Type: application/zip" --upload-file "$WORK/dist.zip" "$UPLOAD_URL"
aws_ amplify start-deployment --app-id "$APP_ID" --branch-name "$BRANCH" --job-id "$JOB_ID" >/dev/null

echo "Deploying (job $JOB_ID) ..."
for _ in $(seq 1 60); do
  STATUS="$(aws_ amplify get-job --app-id "$APP_ID" --branch-name "$BRANCH" --job-id "$JOB_ID" \
    --query job.summary.status --output text)"
  case "$STATUS" in
    SUCCEED) echo "Live: https://$BRANCH.$APP_ID.amplifyapp.com"; exit 0 ;;
    FAILED | CANCELLED) echo "Deployment $STATUS" >&2; exit 1 ;;
  esac
  sleep 5
done
echo "Timed out waiting for the deployment (last status: $STATUS)" >&2
exit 1
