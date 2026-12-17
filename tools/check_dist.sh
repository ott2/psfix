#!/bin/sh
# Before a release: build the sdist and wheel into dist/, check them with
# twine, install the wheel into a fresh venv and run it, and run the tests
# from the unpacked sdist (which must carry everything they need).
#
#     tools/check_dist.sh [PYTHON]     (default: python3; needs build and twine)
set -e
PY=${1:-python3}
cd "$(dirname "$0")/.."
rm -rf dist
"$PY" -m build -o dist . > dist.log 2>&1 || { cat dist.log; exit 1; }
mv dist.log dist/build.log
"$PY" -m twine check --strict dist/*.whl dist/*.tar.gz
"$PY" -m venv dist/venv
dist/venv/bin/python -m pip install -q dist/*.whl
dist/venv/bin/psfix --version
mkdir dist/sdist
tar xzf dist/*.tar.gz -C dist/sdist
cd dist/sdist/psfix-*
../../venv/bin/python -I -m unittest discover 2>&1 | tail -3
