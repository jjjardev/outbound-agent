#!/usr/bin/env bash
# One-command web UI: ./serve.sh [--host H] [--port N]
# Runs from the caller's directory, so outbound.toml/vault resolution follows
# the normal --config rules (./outbound.toml in the current directory).
# The startup banner prints the loopback token URL, plus LAN token URLs
# on a wildcard bind; Ctrl-C stops cleanly.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$SCRIPT_DIR/outbound_agent.py" serve "$@"
