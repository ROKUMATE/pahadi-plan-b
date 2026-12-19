# shellcheck shell=bash
# Sourced by scheduler.sh and service.sh. Puts the repo's .venv first on PATH (so `cdk` can run
# `python3 app.py` with aws_cdk installed) and stops early with the fix if the libraries are missing.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -x "$ROOT/.venv/bin/python3" ]]; then
  export PATH="$ROOT/.venv/bin:$PATH"
fi
if ! python3 -c "import aws_cdk, boto3, httpx" >/dev/null 2>&1; then
  cat >&2 <<MSG
The Python in use ($(command -v python3)) is missing aws_cdk, boto3 or httpx.
Create the project environment once (Python 3.12), then run this again:

  cd "$ROOT"
  python3.12 -m venv .venv && source .venv/bin/activate
  pip install -r agent/requirements.txt -r collector/requirements.txt \\
              -r api/requirements.txt -r infra/requirements.txt

The scripts use ./.venv automatically, so you do not need to keep it activated.
MSG
  exit 2
fi
