# Making a release

GitHub Actions (`.github/workflows/build.yml`) does all of it on Windows
machines, side by side: four of them share the tests (`tests/shares.py` divides
the files), another one bundles Python and the libraries, builds the setup
program, then installs, updates, breaks, rolls back and uninstalls it for real
(`tests/setup/try_setup.py`). Nothing goes online if one of those fails.

**A test version.** Push a branch named `step-<something>`. It becomes a
pre-release tagged `test-<something>-b<number>` with `Hellrider-Test-Setup.exe`.
That installs as *Hellrider Test*, beside the normal Hellrider, with a copy of
its settings, with a blue icon, a blue title bar and a TEST mark, so it is never
taken for the daily one. A later push to the same branch shows up in that test version's
Update button. Nobody else is offered it.

**A version for everybody.** Raise `VERSION` in `app/__init__.py`, put what
changed on top of `CHANGELOG.md` (the Update button shows that part), then on
GitHub: **Actions > Build Hellrider > Run workflow**, choose the branch, tick
**Publish**. An installed Hellrider offers it within a day, or when its user presses *Check for updates*
(4.2.1 and older also look by themselves, every 12 hours).
If that exact commit passed all its tests as a test version in the last 14 days,
they are not run again; the build and the install trial always are.

**Libraries.** `tools/setup/requirements-lock.txt` holds the exact versions.
When it changes, the update includes the new bundle (about 100 MB instead of
about 1 MB).

## The installed folder

```
%LOCALAPPDATA%\Programs\Hellrider\
  Hellrider.exe      starts what current.txt names
  current.txt        the version and the runtime in use
  versions\          this version and the one before it
  runtime\           Python and the libraries
  data\ samples\ logs\   yours; an update never replaces them
```

An update is unpacked beside the running version. `tools/apply_update.py` then
waits for Hellrider to quit, rewrites `current.txt` and starts the new one. If
that does not answer, `current.txt` and the settings files go back and the old
version starts. It writes down what it did in `logs\update.log`.
