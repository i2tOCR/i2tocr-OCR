#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")/.."

if (( $# > 1 )); then
    printf 'Usage: %s [public-dns-hostname]\n' "$0" >&2
    exit 2
fi

domain=${1:-}
if [[ -n $domain && ( ! $domain =~ ^([a-zA-Z0-9]([a-zA-Z0-9-]*[a-zA-Z0-9])?\.)+[a-zA-Z][a-zA-Z0-9-]*$ || ${#domain} -gt 253 ) ]]; then
    printf 'Use a public DNS hostname without a scheme, port, or path. Omit it for loopback only.\n' >&2
    exit 2
fi

if [[ ! -f .env.vps ]]; then
    printf 'Copy .env.vps.example to .env.vps before deploying.\n' >&2
    exit 2
fi

if [[ -n $(git status --porcelain --untracked-files=no) ]]; then
    printf 'Commit the deployment files first so /ready can report the built Git revision.\n' >&2
    exit 2
fi

export OCR_DEPLOY_COMMIT
OCR_DEPLOY_COMMIT=$(git rev-parse --verify HEAD)
export OCR_DOMAIN="${domain:-localhost}"
compose=(docker compose --env-file .env.vps -f docker-compose.yml)

api_key=$("${compose[@]}" config --format json | python3 -c '
import json
import sys

key = json.load(sys.stdin)["services"]["ocr"]["environment"]["API_KEY"].strip()
if len(key) < 32:
    print("Set a random API_KEY of at least 32 characters in .env.vps.", file=sys.stderr)
    sys.exit(2)
print(key)
')
"${compose[@]}" up --build --wait --wait-timeout 120 ocr

address=$("${compose[@]}" port ocr 8000)
OCR_API_KEY="$api_key" python3 scripts/smoke_ocr.py "http://$address" --commit "$OCR_DEPLOY_COMMIT"

if [[ -n $domain ]]; then
    "${compose[@]}" --profile https up -d --no-deps caddy
    OCR_API_KEY="$api_key" python3 scripts/smoke_ocr.py "https://$domain" --commit "$OCR_DEPLOY_COMMIT" --wait 300
    printf 'Verified HTTPS OCR endpoint: https://%s/ocr/sync\n' "$domain"
else
    printf 'Verified loopback OCR endpoint: http://%s/ocr/sync\n' "$address"
fi
