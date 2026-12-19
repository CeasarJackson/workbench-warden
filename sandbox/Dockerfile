# =============================================================================
# Project : Workbench Warden (OpenClaw Challenge Round 2)
# Author  : Dr. Ceasar Jackson Jr.
# File    : sandbox/Dockerfile
#
# Purpose
# -------
# Sandbox image for the OpenShell gateway. OpenShell's `--from` takes a plain
# image reference (it does not expand catalog aliases), so OpenClaw's
# openshell plugin is pointed at this image by tag. It adds what warden needs
# (python3) and curl, which the demo uses to show the network denial. It runs
# as a non-root user because the Docker driver rejects root images unless the
# policy sets run_as_user.
#
# Usage
# -----
#   docker build -t workbench-warden-sandbox:latest sandbox/
# =============================================================================
FROM ubuntu:24.04
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 curl ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 1001 sandbox \
 && mkdir -p /sandbox && chown sandbox:sandbox /sandbox
USER sandbox
WORKDIR /sandbox
