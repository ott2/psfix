# Publishing a release

This is the process used by the sibling projects (`isabelle-block`'s
`docs/publishing.md`).  Claude runs the steps in order once Andras asks
for a release, up to and including the GitHub Release.  The PyPI upload
is Andras's.  No `gh` is needed locally: a tag push makes the Release.
Replace `X.Y.Z` by hand.  Setup, once: `.venv/bin/pip install build
twine`.

Between releases the version (`__version__` in `psfix/__init__.py`)
ends in `.dev0`.

## 1. Pre-flight and the release commit

- `.venv/bin/python -I -m unittest discover` passes.
- Python 3.11 still holds (only 3.14 and 3.15 are installed here): no
  newer grammar or stdlib calls.  Check by eye, and with
  `.venv/bin/python -c "import ast,pathlib; [ast.parse(p.read_text(), str(p), feature_version=(3,11)) for p in pathlib.Path('psfix').rglob('*.py')]"`.
  The `tests` workflow runs the tests on 3.11-3.14 after the push.
- Drop `.dev0`, reinstall (`.venv/bin/pip install -e .`), and commit.
  The message becomes the GitHub Release: `X.Y.Z — summary`, then
  markdown for users on the significant changes since the last release
  (`git log vPREV..HEAD`), as for the sister projects.

## 2. Build, before tagging

```sh
tools/check_dist.sh .venv/bin/python
tar tzf dist/psfix-X.Y.Z.tar.gz
```

`check_dist.sh` builds into `dist/`, runs `twine check --strict`,
installs the wheel into a fresh venv and runs `psfix --version`, and
runs the tests from the unpacked sdist.  The sdist should hold only
`psfix/`, `tests/`, `README.md`, `LICENSE`, `pyproject.toml`,
`MANIFEST.in` and the generated files.  The README is the PyPI page, so
its links must be absolute.

## 3. Publish

```sh
git tag -a vX.Y.Z -m "psfix X.Y.Z"
git push origin main vX.Y.Z
.venv/bin/twine upload -r pypi-psfix dist/psfix-X.Y.Z-*.whl dist/psfix-X.Y.Z.tar.gz
```

- The tag push creates the GitHub Release
  (`.github/workflows/release.yml`); check it.  A pushed tag never
  moves, so fix wrong notes by editing the Release.
- The upload is **Andras's**, and is skipped for a GitHub-only release.
  `-r pypi-psfix` names a section of his `~/.pypirc`.  For the first
  upload, which creates the project on PyPI, that section needs an
  account-wide token.  Afterwards it can be replaced by a token scoped
  to `psfix`.

## 4. Afterwards

- Install as a stranger would: `pip install psfix==X.Y.Z` into
  `/opt/homebrew/bin/python3.X -m venv --clear scratch/stranger`, then
  run `psfix --version`.
- Bump to the next `.dev0` in its own commit.  A PyPI version is
  permanent.
- In alpha, a patch release is for fixes and additions.  A minor release
  is for a change to output or behaviour that should stand out.
