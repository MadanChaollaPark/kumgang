#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
python3 prototype/tests/check_evidence.py
python3 -m unittest discover -s prototype/tests -p 'test_*.py' -v
