# Releasing

For the maintainer. A Gexo install is a git clone, and `gexo update` looks at git tags on GitHub.

## Version numbers

`version` in `pyproject.toml` is the one place the version is set. The website, `gexo version` and the tests read it from there.

A version is `X.Y.Z`, each number 0 to 99:

| Version | Channel |
|---|---|
| `0.0.Z` | alpha |
| `0.Y.Z` with Y at least 1 | beta |
| `X.Y.Z` with X at least 1 | release |

You may skip numbers (`0.0.1` then `0.0.3`). You may not go past 99: after `0.0.99` comes `0.1.0`. The website build and `tests/test_tools.py` refuse a version that breaks these rules.

| Command | Gets |
|---|---|
| `gexo update` | the highest release tag |
| `gexo update --beta` | the highest beta or release tag |
| `gexo update --alpha` | the highest tag of any kind |
| `gexo update --newest` | `main`, tagged or not |
| `gexo get 0.0.15` | exactly tag `v0.0.15` |

Tags that do not follow the rules are ignored.

## Making a release

1. Make sure `main` is what you want to ship and the tests pass.
2. Raise `version` in `pyproject.toml` (for example `0.0.15`), following the rules above.
3. Add the release to `CHANGELOG.md`.
4. Commit and push `main`:

   ```sh
   git add pyproject.toml CHANGELOG.md
   git commit -m "Release 0.0.15"
   git push origin main
   ```

5. Tag that commit and push the tag:

   ```sh
   git tag v0.0.15
   git push origin v0.0.15
   ```

6. GitHub does the rest by itself (`.github/workflows/release.yml`): it runs all tests on Linux, macOS and Windows, builds the GVM for each computer type, and makes a GitHub Release with the files and a `SHA256SUMS` list. Alpha and beta versions are marked as pre-releases. Watch it in the **Actions** tab; if a test fails, no Release is made (fix it and publish a new version).

Users now get it with `gexo update` (release), `--beta` or `--alpha`, depending on its channel, or with `gexo get 0.0.15`.

## Notes

* Every push to `main` also runs all tests on Linux, macOS and Windows (`.github/workflows/ci.yml`). A red cross next to a commit on GitHub means a test failed there.
* `install.sh`, `install.ps1`, `gexo update` and `gexo get` download the ready-made GVM from the Release of the version they install, and check its checksum. Only when there is none (no Release yet, or an unusual computer) do they build it with Rust.
* Never move or reuse a tag after pushing it. Make a new version instead.
* Every published version must contain `gexo update` and `gexo get`. Otherwise someone who goes back to it with `gexo get` has no command to come back with. All versions from `v0.0.1` on have them.
* `gexo update` refuses to run in a clone with uncommitted changes or unpushed commits, so your own development clone is safe, but it switches branch when it runs. Use a separate install for testing updates.
