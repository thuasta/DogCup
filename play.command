#!/bin/zsh
set -eu
cd "${0:A:h}"
if [[ ! -x .venv/bin/python ]]; then
  print "Install first: uv venv --python 3.12 && uv pip install -e ."
  exit 1
fi
exec .venv/bin/python -m dogcup --open "$@"
