# How to cut a release

Do this every time a version ships.

## Before

- [ ] Everything for this version is merged into `main`, and `pytest` passes.
- [ ] The scheduled run is green, and the Run button works.
- [ ] `SPEC.md` matches what was actually built.
- [ ] If the scoring rules changed, bump `version` in `weights.yaml`.
- [ ] Decide whether the release needs a new demo video. New behaviour someone can see means yes; fixes and refactors mean no.

## While the schedule is on

- [ ] Look at the **Actions** page once a week. A red run needs reading; a missing run means GitHub dropped it, and the Run button catches up.
- [ ] Two scheduled runs red in a row: switch the schedule off with `gh workflow disable score-accounts.yml` until the cause is fixed.
- [ ] Once a month, check whether the pinned actions (`actions/checkout`, `actions/setup-python`) and the libraries in `requirements.lock` have newer releases or security fixes. Nothing proposes these updates automatically.

## Before making the repository public

Anyone with a GitHub account can read a public repository's code, history, pull requests and run logs.

- [ ] Delete every workflow run made while the repository was private (**Actions**, then each run's menu, **Delete workflow run**).
- [ ] Start one fresh run and read its log from top to bottom.
- [ ] Scan the whole history and the text of every pull request for local paths, user names, the org's address and ids, and credentials.
- [ ] In **Settings**, **Actions**, **General**: require approval for workflows from outside contributors, and keep the default workflow permissions on read-only.
- [ ] Check that the three secrets are still listed after the change (`gh secret list` shows names only).
- [ ] Know the 60-day rule: in a public repository GitHub switches scheduled workflows off after 60 days without activity. `gh workflow enable score-accounts.yml` switches it back on.

## Changelog

- [ ] Move the shipped items from `[Unreleased]` into a new version heading with today's date.
- [ ] The heading's date must be the day you tag. If tagging slips to a later day, change the date before tagging, and recheck any wording about the latest run.
- [ ] List only things that are built and checked.
- [ ] Add the demo video link, or "No new demo" for this release.

## Demo video (when needed)

- [ ] Record 2 to 3 minutes: the problem, the run, the dashboard and what's next.
- [ ] Use sample data only.
- [ ] Upload it, then paste the link into the README, the changelog and the GitHub Release.

## Tag and release

Merge the release pull request with **Squash and merge**, the way every pull request here has been merged. GitHub's settings still allow the other merge buttons, so pick this one on purpose. Squashing means a commit made on a release branch never reaches `main` itself, so a tag made on the release branch would point at a commit `main` never gets. Tag the commit on `main` after the release pull request merges. The commands below use v0.1.0; use this release's version.

1. Make the release edits on a branch named after the release (for example `release-v0.1.0`): the changelog, the spec, and the README's "Latest release" link, changed to the new version's release page. Commit them as `chore: release v0.1.0`. Open a pull request titled `chore: release v0.1.0`, because the squashed commit on `main` takes the pull request's title, and merge it with **Squash and merge**.
2. Switch to `main`:

   ```
   git switch main
   ```

3. Bring it up to date with GitHub:

   ```
   git pull --ff-only
   ```

4. Check that the newest commit is the release merge:

   ```
   git log --oneline -1
   ```

5. Tag that commit:

   ```
   git tag v0.1.0
   ```

6. Push only the tag:

   ```
   git push origin v0.1.0
   ```

7. Right away, on GitHub, go to **Releases** and choose **Draft a new release**. Pick the tag, paste that version's changelog section, add the demo link (or say there is no demo for this release) and publish. The README's "Latest release" link points at this page, so it doesn't work until the release is published.

## After

- [ ] Open the README's "Latest release" link and check it reaches the release page.
- [ ] If the GitHub repository description names a number that changed, such as the test count, update it.
- [ ] Add one line on what shipped to the portfolio and resume notes.
