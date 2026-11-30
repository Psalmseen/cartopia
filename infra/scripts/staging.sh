#!/bin/sh
# Admin tasks for the test site (free hosting has no shell), run from this computer against its
# database and file storage. See docs/RENDER_STAGING.md.
#
#   infra/scripts/staging.sh admin you@example.com "Your Name"
#   infra/scripts/staging.sh seed
set -eu
cd "$(dirname "$0")/../.."

ENV_FILE=${ENV_FILE:-infra/.env.staging}
IMAGE=cartopia-api:staging-tools

usage() {
  echo "usage: $0 admin <email> [name] | seed" >&2
  exit 2
}

task=${1:-}
case "$task" in
  admin) [ $# -ge 2 ] || usage ;;
  seed) ;;
  *) usage ;;
esac
[ -f "$ENV_FILE" ] || {
  echo "Missing $ENV_FILE: copy infra/.env.staging.example and fill it in." >&2
  exit 1
}

echo "Preparing the tools image..."
docker build -q --target prod -t "$IMAGE" backend >/dev/null

# A terminal lets the password be typed without showing it; piped input works too.
interactive=-i
[ -t 0 ] && interactive=-it

if [ "$task" = admin ]; then
  # Asks for the password inside the container; it isn't stored or shown.
  docker run --rm "$interactive" --env-file "$ENV_FILE" "$IMAGE" \
    python -m scripts.create_admin --email "$2" --name "${3:-Cartopia Admin}"
else
  printf "Choose a password for the demo sellers (8 or more characters): "
  if [ -t 0 ]; then
    trap 'stty echo' EXIT INT TERM
    stty -echo
  fi
  read -r SEED_PASSWORD
  [ -t 0 ] && stty echo
  echo
  export SEED_PASSWORD
  docker run --rm --env-file "$ENV_FILE" -e SEED_PASSWORD "$IMAGE" python -m scripts.seed_demo
fi
