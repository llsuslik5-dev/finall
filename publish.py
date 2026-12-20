"""Publish the reviewed project in meaningful file groups; no forged authorship."""
from pathlib import Path
import argparse
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
REMOTE = "https://github.com/llsuslik5-dev/finall.git"
STAGES = [
    ("docs: define architecture, API contract and checkpoint", ["docs/architecture.md", "docs/checkpoint.md", "team_tasks.md", ".gitignore", "common.py"]),
    ("feat: implement coordinator and atomic lease/result storage", ["api.py", "queue_state.py"]),
    ("feat: add independent workers and demonstration CLI", ["worker.py", "ctl.py"]),
    ("test: add reproducible integration scenarios", ["run_tests.py"]),
    ("test: include executed test report and raw service logs", ["test_report.md", "logs"]),
    ("docs: add run instructions, defence slides and publication tool", ["README.md", "START_HERE_RU.md", "docs/defence_ru.md", "docs/publishing.md", "presentation.pptx", "publish.py"]),
]


def git(*args, cwd=None, capture=False):
    result = subprocess.run(["git", *args], cwd=cwd, check=True,
                            text=True, capture_output=capture)
    return result.stdout.strip() if capture else None


def files_for(paths):
    for name in paths:
        src = ROOT / name
        if not src.exists():
            raise SystemExit(f"Missing project file: {name}")
        if src.is_dir():
            yield from sorted(p for p in src.rglob("*") if p.is_file())
        else:
            yield src


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--remote", default=REMOTE, help="Repository URL")
    p.add_argument("--destination", default=str(ROOT.parent / "finall_publish"),
                   help="Separate local clone folder")
    p.add_argument("--local-only", action="store_true",
                   help="Create commits in clone but do not push")
    p.add_argument("--replace-existing", action="store_true",
                   help="Explicitly permit replacing conflicting exact paths in clone")
    args = p.parse_args()
    dest = Path(args.destination).expanduser().resolve()
    if dest == ROOT or ROOT in dest.parents:
        p.error("Use a separate publish folder outside the project")

    # Validate all sources before changing the repository.
    planned = [(message, list(files_for(paths))) for message, paths in STAGES]
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        git("clone", args.remote, str(dest))
    elif not (dest / ".git").exists():
        p.error("Destination already exists and is not a Git clone")

    # Refuse to work on an unrelated repository or with unrelated pending edits.
    origin = git("remote", "get-url", "origin", cwd=dest, capture=True)
    if origin != args.remote:
        p.error(f"Origin differs: {origin}")
    if git("status", "--porcelain", cwd=dest, capture=True):
        p.error("Clone has uncommitted files; commit or clean them yourself first")

    # Name/email must belong to the person really running this script.
    try:
        author = git("var", "GIT_AUTHOR_IDENT", cwd=dest, capture=True)
    except subprocess.CalledProcessError:
        p.error("Configure your own Git user.name and user.email before publishing.")
    print("Git author:", author)
    branch = git("branch", "--show-current", cwd=dest, capture=True)
    if not branch:
        p.error("Detached HEAD: use a normal branch")
    # Empty repositories may use master; prefer main only for an unborn branch.
    head = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=dest,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if head.returncode != 0:
        git("symbolic-ref", "HEAD", "refs/heads/main", cwd=dest)
        branch = "main"

    # Detect path collisions in advance, preserving unrelated existing files.
    conflicts = []
    for _, sources in planned:
        for source in sources:
            target = dest / source.relative_to(ROOT)
            if target.exists() and (not target.is_file() or target.read_bytes() != source.read_bytes()):
                conflicts.append(str(source.relative_to(ROOT)))
    if conflicts and not args.replace_existing:
        p.error("Existing different repository files: " + ", ".join(conflicts) +
                ". Review them; use --replace-existing only if replacement is intended.")

    for message, sources in planned:
        relative = [str(source.relative_to(ROOT)) for source in sources]
        for source, name in zip(sources, relative):
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        git("add", "--", *relative, cwd=dest)
        changed = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=dest)
        if changed.returncode == 1:
            git("commit", "-m", message, cwd=dest)
        elif changed.returncode != 0:
            raise RuntimeError("git diff failed")
        else:
            print("Already present:", message)
        if not args.local_only:
            git("push", "-u", "origin", branch, cwd=dest)

    sha = git("rev-parse", "HEAD", cwd=dest, capture=True)
    print("\nFINAL COMMIT SHA:", sha)
    print("Repository:", args.remote)
    print("Local clone:", dest)
    git("log", "-6", "--oneline", cwd=dest)
    if args.local_only:
        print("Local-only mode: nothing was pushed.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print("Git command failed. Resolve the error and rerun; never force-push.", file=sys.stderr)
        sys.exit(exc.returncode or 1)
