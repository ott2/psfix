# Releasing psfix to PyPI

The version is `__version__` in `psfix/__init__.py`.  The package's
metadata is in `pyproject.toml`; its PyPI page is `README.md`, so links
there must be absolute.

## Once: let PyPI trust the publish workflow

`.github/workflows/publish.yml` uploads to PyPI when a GitHub release is
published.  It uses trusted publishing, so no PyPI token is stored on
GitHub.

1. On pypi.org (an account with two-factor authentication): Account
   settings → Publishing → *Add a new pending publisher*:
   - PyPI project name: `psfix`
   - Owner: `ott2`, repository: `psfix`
   - Workflow name: `publish.yml`
   - Environment name: `pypi`

   The project is created on PyPI by the first upload.
2. On GitHub: the repository's Settings → Environments → *New
   environment* `pypi`.  Adding yourself as a required reviewer makes
   each upload wait for a click.

## Each release

1. Check locally: `tools/check_dist.sh .venv/bin/python` (with `build`
   and `twine` installed in the venv).  It builds into `dist/`, checks
   both files with `twine check --strict`, installs the wheel into a
   fresh venv and runs `psfix --version`, and runs the tests from the
   unpacked sdist.
2. Set the version in `psfix/__init__.py`, commit, and push.  The
   `tests` workflow runs the tests on Linux and macOS, Python 3.11-3.14.
3. When it is green: `gh release create v0.1.0 --generate-notes` (or
   make the release on GitHub).  The `publish` workflow builds and
   uploads.
4. Check https://pypi.org/project/psfix/ and `pipx install psfix` in a
   clean environment.

A version cannot be uploaded twice: a mistake needs a new version
number.

## Without the workflow

`python -m build`, then `twine upload dist/*` with an API token from
pypi.org (Account settings → API tokens).  For a trial run, upload to
TestPyPI first (`twine upload -r testpypi dist/*`, with a TestPyPI
account and token), then
`pip install -i https://test.pypi.org/simple/ psfix`.
