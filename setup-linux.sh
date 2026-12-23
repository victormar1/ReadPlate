#!/usr/bin/env bash
# Install the same pinned engine on Linux, WSL and CI.
set -euo pipefail
cd "$(dirname "$0")"
case "$*" in
    "") args=() ;;
    --offline) args=(--verify-only) ;;
    *) echo "Usage: bash setup-linux.sh [--offline]" >&2; exit 2 ;;
esac
# PYTHON overrides the search. A repair starts with the interpreter already in use.
candidates=(.venv/bin/python python3.12 python3.10 python3)
if [[ -n "${PYTHON:-}" ]]; then candidates=("$PYTHON"); fi
python=""
for candidate in "${candidates[@]}"; do
    if version=$("$candidate" -I -B -c '
import platform, sys, venv
system = sys.platform, platform.machine(), platform.python_implementation()
if system != ("linux", "x86_64", "CPython") or sys.version_info[:2] not in ((3, 12), (3, 10)):
    sys.exit(1)
print("%d.%d" % sys.version_info[:2])
' 2>/dev/null) && [[ -n "$version" ]]; then
        python=$candidate
        break
    fi
done
if [[ -z "$python" ]]; then
    echo "The locked engine requires Linux x86-64 and CPython 3.12 or 3.10 with venv." >&2
    echo "Set PYTHON to a suitable interpreter if needed. See docs/installation.md." >&2
    exit 1
fi
"$python" -I -B tools/fetch_wheels.py --linux-only --python "$version" ${args[@]+"${args[@]}"}
"$python" -I -B -X utf8 tools/install.py --engine
echo "Engine ready. Run .venv/bin/python -m readplate --diagnose --json"
