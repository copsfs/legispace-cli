#!/usr/bin/env bash
set -euo pipefail

# The stored settings in ~/.cdx/apps/legispace/ are left in place, so that a reinstall does not
# need a new token. `legispace-cli settings delete` removes them.
rm -f "${TARGET_BIN_DIR:-${HOME}/.local/bin}/legispace-cli"
echo "Removed legispace-cli"
