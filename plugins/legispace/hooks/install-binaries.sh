#!/usr/bin/env bash
# Puts legispace-cli on PATH. The skill also works without this step, straight from the plugin folder.
set -euo pipefail

PLUGIN_DIR="${PLUGIN_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
TARGET_BIN_DIR="${TARGET_BIN_DIR:-${HOME}/.local/bin}"
target="${TARGET_BIN_DIR}/legispace-cli"
staged="${TARGET_BIN_DIR}/.legispace-cli.tmp.$$"
trap 'rm -f "${staged}"' EXIT

mkdir -p "${TARGET_BIN_DIR}"
install -m 0755 "${PLUGIN_DIR}/bin/legispace-cli" "${staged}"
mv -f "${staged}" "${target}"
echo "Installed legispace-cli -> ${target}"
