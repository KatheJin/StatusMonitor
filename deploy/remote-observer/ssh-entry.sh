#!/bin/sh
# Install root-owned; the SSH key is restricted to this fixed entry point.
set -eu
test "${SSH_ORIGINAL_COMMAND:-}" = statusmonitor-observe-v1 || exit 2
umask 077
cd /opt/statusmonitor-node
exec /usr/bin/env -i PATH=/usr/bin:/bin /opt/statusmonitor-node/venv/bin/python -B -E -s -m reporting.observer_gateway --policy /etc/statusmonitor-node/policy.json --state /var/lib/statusmonitor-node/runs.db
