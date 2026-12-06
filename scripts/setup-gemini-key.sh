#!/usr/bin/env bash
set -euo pipefail

if ! command -v gcloud >/dev/null 2>&1; then
  echo "Error: gcloud CLI not found in PATH." >&2
  echo "Install it from https://cloud.google.com/sdk/docs/install or create a key at https://aistudio.google.com/apikey" >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$REPO_ROOT/.env"

# 1. Authenticate if no active gcloud account is set
if ! gcloud auth list --filter="status:ACTIVE" --format="value(account)" | grep -q .; then
  gcloud auth login
fi

# 2. List available projects and let you select/change the active one
CURRENT_PROJECT="$(gcloud config get-value project 2>/dev/null || true)"
echo "Available Google Cloud projects:"
gcloud projects list --format="table(projectId,name)"
echo
echo "Current project: ${CURRENT_PROJECT:-<none>}"
read -rp "Enter project ID to use (press Enter to keep current): " SELECTED_PROJECT

PROJECT_ID="${SELECTED_PROJECT:-$CURRENT_PROJECT}"
if [[ -z "$PROJECT_ID" ]]; then
  echo "Error: No project ID selected." >&2
  exit 1
fi
gcloud config set project "$PROJECT_ID"

# 3. Enable API Keys & Gemini (Generative Language) APIs
gcloud services enable apikeys.googleapis.com generativelanguage.googleapis.com

# 4. Create a key scoped to the Gemini API
gcloud services api-keys create \
  --display-name="prompt-vs-metric-eval" \
  --api-target=service=generativelanguage.googleapis.com

# 5. Fetch the newest key string and update .env (gitignored)
KEY_NAME="$(gcloud services api-keys list \
  --filter='displayName=prompt-vs-metric-eval' \
  --sort-by='~createTime' \
  --format='value(name)' \
  --limit=1)"
API_KEY="$(gcloud services api-keys get-key-string "$KEY_NAME" --format='value(keyString)')"

TMP_ENV="$(mktemp)"
trap 'rm -f "$TMP_ENV"' EXIT
if [[ -f "$ENV_FILE" ]]; then
  grep -v '^GEMINI_API_KEY=' "$ENV_FILE" > "$TMP_ENV" || true
fi
printf 'GEMINI_API_KEY=%s\n' "$API_KEY" >> "$TMP_ENV"
mv "$TMP_ENV" "$ENV_FILE"
chmod 600 "$ENV_FILE"

echo "Saved GEMINI_API_KEY to $ENV_FILE for project $PROJECT_ID."
