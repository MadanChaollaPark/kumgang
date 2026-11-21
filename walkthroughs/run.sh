#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
exec nice -n 10 /workspace/venv/bin/python run_walkthroughs.py
