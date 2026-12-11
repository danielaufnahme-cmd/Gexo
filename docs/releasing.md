# Releasing

For the maintainer. A Gexo install is a git clone, and `gexo update` looks at git tags on GitHub.

## Beta and release

| Channel | What it is | How users get it |
|---|---|---|
| beta | the newest state of `main`; may change at any time | `gexo update --beta` |
| release | a commit with a tag `vX.Y.Z` (for example `v0.1.0`) | `gexo update` |

`gexo update` installs the highest `vX.Y.Z` tag on GitHub. Tags that do not look like that are ignored. Until the first tag exists, `gexo update` says there is no release yet. `gexo version` shows `release` only when the install is exactly on a tag.

## Making a release

1. Make sure `main` is what you want to ship and the tests pass.
2. Raise `version` in `pyproject.toml` (for example `0.1.0`).
3. Add the release to `CHANGELOG.md`.
4. Commit and push `main`:

   ```sh
   git add pyproject.toml CHANGELOG.md
   git commit -m "Release 0.1.0"
   git push origin main
   ```

5. Tag that commit and push the tag:

   ```sh
   git tag v0.1.0
   git push origin v0.1.0
   ```

6. Optional, a GitHub release page:

   ```sh
   gh release create v0.1.0 --title "Gexo 0.1.0" --notes-file CHANGELOG.md
   ```

Users now get it with `gexo update`.

## Notes

* Never move or reuse a tag after pushing it. Make a new version instead.
* `gexo update` refuses to run in a clone with uncommitted changes or unpushed commits, so your own development clone is safe, but it switches branch when it runs. Use a separate install for testing updates.
