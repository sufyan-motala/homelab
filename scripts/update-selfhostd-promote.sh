#!/usr/bin/env bash
# Publish the selfhostd-promote site: pull main of the (private) site repo and copy the static files to the-ark.
# Needs HOMELAB_GITHUB_TOKEN (private repo). Run from a machine with a clone of the repo and `ssh the-ark` access (no restart needed: nginx serves from disk).
set -euo pipefail
REPO="${SELFHOSTD_PROMOTE_REPO:-/opt/data/work/selfhostd-promote}"
DEST=/mnt/user/appdata/selfhostd-promote
git -C "$REPO" -c http.extraheader="Authorization: Basic $(printf 'x-access-token:%s' "$HOMELAB_GITHUB_TOKEN" | base64 -w0)" pull --ff-only origin main
git -C "$REPO" archive HEAD index.html style.css config.js site.js terms.html \
  | ssh the-ark "mkdir -p $DEST && tar -x -C $DEST --no-same-owner && chmod -R a+rX $DEST"
echo "deployed $(git -C "$REPO" rev-parse --short HEAD) to $DEST"
