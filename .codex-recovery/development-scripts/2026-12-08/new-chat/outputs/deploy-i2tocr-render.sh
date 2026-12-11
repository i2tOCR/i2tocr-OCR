#!/bin/bash
set -euo pipefail

bundle=$(cd -- "$(dirname -- "$0")" && pwd)
project=${OCR_PROJECT_DIR:-"$HOME/Documents/Projects/i2tocr-OCR"}
repo=i2tOCR/i2tocr-OCR
origin="https://github.com/$repo.git"
workflow=ci.yml
export GH_HOST=github.com GH_PAGER=cat

stop() { printf '%s\n' "$*" >&2; exit 1; }
for cmd in git gh; do command -v "$cmd" >/dev/null || stop "Required: $cmd"; done

push_code() {
  local patch="$bundle/i2tocr-OCR-render.patch"
  [[ -f $patch ]] || stop "Patch not found: $patch"
  [[ $(git -C "$project" symbolic-ref --quiet --short HEAD) == main ]] || stop 'Check out main first.'
  [[ $(git -C "$project" config --get remote.origin.url) == "$origin" ]] || stop "Expected origin: $origin"
  [[ -z $(git -C "$project" status --porcelain) ]] || stop 'Commit or set aside local changes first.'
  gh api user --jq .login >/dev/null
  if ! git -C "$project" apply --reverse --check "$patch" 2>/dev/null; then
    git -C "$project" apply --check --index "$patch"
    git -C "$project" apply --index "$patch"
    git -C "$project" diff --cached --check
    git -C "$project" commit -m 'Harden OCR API and deploy on Render Free'
  fi
  git -C "$project" -c credential.helper= \
    -c 'credential.https://github.com.helper=!gh auth git-credential' push origin main:main
  printf '\nOpen this Render Blueprint and confirm the Free web service:\n'
  printf '%s\n' 'https://render.com/deploy?repo=https://github.com/i2tOCR/i2tocr-OCR'
}

connect_render() {
  local site hook commit previous run attempt
  gh api user --jq .login >/dev/null
  read -r -p 'Render HTTPS service URL: ' site
  site=${site%/}
  [[ $site =~ ^https://[a-zA-Z0-9-]+\.onrender\.com$ ]] || stop 'Enter the base https://…onrender.com URL without a path.'
  read -r -s -p 'Render Deploy Hook URL (hidden): ' hook
  printf '\n'
  [[ $hook == https://api.render.com/deploy/*\?key=* ]] || stop 'Expected the deploy hook from Render service Settings.'
  printf '%s' "$hook" | gh secret set RENDER_DEPLOY_HOOK_URL --repo "$repo"
  unset hook
  gh variable set RENDER_OCR_URL --repo "$repo" --body "$site"
  commit=$(gh api "repos/$repo/git/ref/heads/main" --jq .object.sha)
  previous=$(gh run list --repo "$repo" --workflow "$workflow" --branch main --event workflow_dispatch \
    --commit "$commit" --limit 1 --json databaseId --jq '.[0].databaseId // 0')
  gh workflow run "$workflow" --repo "$repo" --ref main
  for ((attempt=0; attempt<24; attempt++)); do
    run=$(gh run list --repo "$repo" --workflow "$workflow" --branch main --event workflow_dispatch \
      --commit "$commit" --limit 10 --json databaseId --jq "map(select(.databaseId > $previous)) | .[0].databaseId // empty")
    if [[ -n $run ]]; then
      gh run watch "$run" --repo "$repo" --exit-status --compact
      printf 'Verified OCR API: %s/ocr/sync\n' "$site"
      return
    fi
    sleep 5
  done
  stop "Workflow dispatched. Check https://github.com/$repo/actions for its result."
}

case "${1:-push}" in
  push) push_code ;;
  connect) connect_render ;;
  *) stop 'Usage: deploy-i2tocr-render.sh [push|connect]' ;;
esac
