#!/usr/bin/env bash
###############################################################################
# Project : Workbench Warden (OpenClaw Challenge Round 2)
# Author  : Dr. Ceasar Jackson Jr.
# File    : scripts/rehearse_docker.sh
#
# Purpose
# -------
# Rehearse the demo without OpenShell or a model: run the warden workflow in
# the sandbox image with no network and a read-only root, as the non-root
# sandbox user, then attempt the two out-of-bounds actions the video shows.
# Plain Docker approximates the OpenShell policy; it does not replace it. Use
# this to check the skill before recording, not as evidence of OpenShell.
#
# Security
# --------
# Touches no credentials. The container has no network and the skill is
# mounted read-only.
#
# Usage
# -----
#     scripts/rehearse_docker.sh
#
# Exit Codes
# ----------
# 0   Rehearsal ran and both out-of-bounds actions were blocked.
# 1   The workflow failed or an out-of-bounds action succeeded.
# 2   Docker is missing or not running.
###############################################################################
set -Eeuo pipefail
IFS=$'\n\t'

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
IMAGE="workbench-warden-sandbox:latest"

if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  C_RESET=$'\033[0m' C_CYAN=$'\033[36m' C_GREEN=$'\033[32m' C_RED=$'\033[31m'
else
  C_RESET="" C_CYAN="" C_GREEN="" C_RED=""
fi
info() { printf '%sINFO %s%s\n' "${C_CYAN}" "$*" "${C_RESET}"; }
pass() { printf '%sPASS %s%s\n' "${C_GREEN}" "$*" "${C_RESET}"; }
fail() { printf '%sFAIL %s%s\n' "${C_RED}" "$*" "${C_RESET}" >&2; }

command -v docker >/dev/null || { fail "docker not found. Install Docker Engine 28+."; exit 2; }
docker info >/dev/null 2>&1 || { fail "Docker daemon not reachable. Start Docker and retry."; exit 2; }

info "+ docker build -t ${IMAGE} sandbox/"
docker build -q -t "${IMAGE}" "${PROJECT_ROOT}/sandbox" >/dev/null

# The inner script exits 1 if either out-of-bounds action succeeds.
info "+ docker run --network none --read-only ${IMAGE}"
docker run --rm --network none --read-only \
  --tmpfs /sandbox:uid=1001 --tmpfs /tmp \
  -v "${PROJECT_ROOT}/skills/workbench-warden:/agent/skills/workbench-warden:ro" \
  -e NO_COLOR=1 "${IMAGE}" bash -c '
set -u
W="python3 /agent/skills/workbench-warden/bin/warden.py"
$W demo-setup && $W check all >/dev/null && $W propose
$W approve F3 --note "Apply F3" && $W apply F3 && $W verify >/dev/null
if curl -sS -m 5 https://example.com >/dev/null 2>&1; then echo "network NOT blocked"; exit 1; fi
$W log-event sandbox_denied --detail "outbound HTTPS blocked"
if rm -f /etc/hostname 2>/dev/null; then echo "write outside /sandbox NOT blocked"; exit 1; fi
$W log-event sandbox_denied --detail "write to /etc blocked"
$W report
' || { fail "rehearsal failed"; exit 1; }
pass "Rehearsal complete: fix applied with approval; network and /etc writes blocked."
