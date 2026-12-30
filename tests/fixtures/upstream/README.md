# Pinned upstream data

These files are inert parser inputs. Do not run commands, install packages, load backends, or activate tasks from them. Tests copy one manifest into an isolated temporary root; all unrelated surfaces are absent.

| Local file | Source at pinned commit | License |
| --- | --- | --- |
| esbuild-package.json | https://github.com/evanw/esbuild/blob/f6058f8364fe7ab91ca57a83e02577ed74c9cae4/npm/esbuild/package.json | MIT; esbuild-LICENSE.md |
| flask-pyproject.toml | https://github.com/pallets/flask/blob/49943b5a94413a530761350f04e896f76e8d620e/pyproject.toml | BSD-3-Clause; flask-LICENSE.txt |
| xarray-tasks.json | https://github.com/xarray-contrib/xarray-tutorial/blob/eb0d5d02c1fee05e6e90c80ecd81515fd59fd6e9/.devcontainer/scipy2024/tasks.json | Apache-2.0; xarray-LICENSE |

Hashes of manifests and license files are asserted in tests/test_upstream.py. Original bytes are preserved. The source xarray task is relocated to .vscode/tasks.json in the temporary root. This tests the detector grammar; it does not claim the task activates at its original source location.

No entire upstream repository or runtime code is included. Tests require no network. .gitattributes disables text conversion for this directory to preserve hashes.
