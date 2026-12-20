# GitHub publication guide (for Abzal)

1. Extract the archive. Open a terminal in the DistributedTaskQueue folder.
2. Install Git and Python if needed. Verify `git --version` and `python --version`.
3. Set **your own** Git identity (replace the placeholder email with the email connected to your real GitHub account):
   ```bash
   git config --global user.name "Yerlanuly Abzal"
   git config --global user.email "YOUR_REAL_GITHUB_EMAIL"
   ```
   GitHub may require browser sign-in through Git Credential Manager, GitHub CLI, or a personal access token. Do not put passwords or tokens in the script or archive.
4. Stop any running project services. Run `python run_tests.py`.
5. Run `python publish.py`. Default remote: https://github.com/llsuslik5-dev/finall.git. The script creates a separate sibling folder `finall_publish`, makes six separate commits grouped by purpose, and pushes each stage. It prints the final SHA. Existing matching files are skipped. No force push or history rewriting is performed.
6. If the repo already contains a different README or other exact path, the script stops **before** replacing anything. Review the clone first. Only if you intentionally want to replace those paths, run `python publish.py --replace-existing`. Unrelated paths are preserved. If authentication or push fails, resolve the error and rerun in the clean clone. Do not use --force.
7. Inspect the repository and verify the commits. Save the SHA printed by the script for LMS. On later independent changes, work in the `finall_publish` clone, then use normal Git add/commit/push. Avoid rerunning the initial copy over your own later changes.
8. The script only creates a staged publication history for the prototype. It does not establish who independently authored the code. Make at least three genuine meaningful improvements or tests of your own, each in a separate commit, and be able to explain them.

## Commit stages

1. Architecture, network contract, common utilities.
2. Queue coordinator, lease and result handling.
3. Worker processes and CLI.
4. Integration test runner.
5. Verified test report and raw logs.
6. README, defence guide, presentation and publication script.

## Optional local dry run

`python publish.py --local-only` clones and creates local commits without pushing. To use a different destination: `python publish.py --destination PATH`. The live remote must exist and you must have write permission. The archive has no Git credentials and does not claim that GitHub already contains the files.
