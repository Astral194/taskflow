#!/usr/bin/env bash
set -euo pipefail

image="$TASKFLOW_GHCR_IMAGE:$COMMIT_SHA"
[[ "$GHCR_PULL_USER" =~ ^[a-zA-Z0-9-]+$ ]]
[[ "$image" =~ ^ghcr[.]io/[a-z0-9._-]+/[a-z0-9._-]+:[0-9a-f]{40}$ ]]

remote() {
  ssh -o BatchMode=yes -o StrictHostKeyChecking=yes \
    -o "UserKnownHostsFile=$SSH_KNOWN_HOSTS" -o IdentitiesOnly=yes \
    -i "$DEPLOY_KEY" -- "$DEPLOY_USER@$TASKFLOW_DEPLOY_HOST" "$@"
}

printf '%s\n' "$GHCR_PULL_TOKEN" |
  remote "docker login ghcr.io -u '$GHCR_PULL_USER' --password-stdin"
remote 'set -eu
  umask 077
  mkdir -p taskflow/releases
  temp=$(mktemp taskflow/.env.XXXXXXXX)
  trap '\''rm -f -- "$temp"'\'' EXIT
  cat > "$temp"
  test -s "$temp"
  mv -f -- "$temp" taskflow/.env' < "$STAGING_ENV"

bundle=$(mktemp)
trap 'rm -f -- "$bundle"' EXIT
tar -czf "$bundle" docker-compose.yml monitoring scripts
remote "set -eu
  umask 077
  release=\$(mktemp -d taskflow/releases/$COMMIT_SHA.XXXXXXXX)
  tar -xzf - -C \"\$release\"
  chmod -R a+rX \"\$release/monitoring\"
  bash \"\$release/scripts/deploy.sh\" deploy '$image'" < "$bundle"
