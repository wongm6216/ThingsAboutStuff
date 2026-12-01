#!/bin/bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if ! command -v python3.12 >/dev/null 2>&1; then
  echo "Install Python 3.12, then run this command again." >&2
  exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
  python3.12 -m venv .venv
fi
if [[ ! -f .venv/studio-ready ]]; then
  .venv/bin/python -m pip install -r requirements.txt
  touch .venv/studio-ready
fi

port="${STUDIO_PORT:-}"
if [[ -z "$port" ]]; then
  shopt -s nullglob
  ports=(/dev/cu.usbmodem*)
  if [[ "${#ports[@]}" -ne 1 ]]; then
    echo "Connect the GIGA by USB. If multiple boards are connected, run:" >&2
    echo "  STUDIO_PORT=/dev/cu.usbmodemYOURPORT bash run-mac.sh" >&2
    exit 1
  fi
  port="${ports[0]}"
fi

online=1
for option in "$@"; do
  if [[ "$option" == "--offline" ]]; then online=0; fi
done
if [[ "$online" -eq 1 && -z "${OPENAI_API_KEY:-}" ]] &&
  ! .venv/bin/python -c 'from dotenv import dotenv_values; raise SystemExit(not bool(dotenv_values(".env").get("OPENAI_API_KEY")))'; then
  OPENAI_API_KEY="$(.venv/bin/python -c 'from getpass import getpass; print(getpass("OpenAI API key: "))')"
  if [[ -z "$OPENAI_API_KEY" ]]; then
    echo "Enter an API key or run bash run-mac.sh --offline." >&2
    exit 1
  fi
  export OPENAI_API_KEY
fi
exec .venv/bin/python studio.py "$port" "$@"
