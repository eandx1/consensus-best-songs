#!/usr/bin/env bash
# Run unit, Playwright E2E, accessibility (axe), and visual regression tests inside
# the pinned Linux Playwright container matching GitHub Actions CI.
#
# Usage:
#   ./scripts/test-docker.sh                    # Run full suite including visual tests
#   ./scripts/test-docker.sh -v                 # Verbose output
#   ./scripts/test-docker.sh --update-snapshots # Regenerate Linux visual baselines

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

DOCKER_OPTS="--rm"
if [ -t 0 ]; then
  DOCKER_OPTS="--rm -it"
fi

docker run $DOCKER_OPTS \
  -v "$PROJECT_ROOT:/app" \
  -w /app/python \
  -e UV_PROJECT_ENVIRONMENT=/tmp/.venv \
  -e MPLCONFIGDIR=/tmp/matplotlib \
  mcr.microsoft.com/playwright:v1.65.2-noble \
  bash -c "curl -LsSf https://astral.sh/uv/install.sh | sh && source \$HOME/.local/bin/env && uv sync --locked && uv run pytest --run-visual \"\$@\"" -- "$@"
