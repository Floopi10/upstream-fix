#!/usr/bin/env python3
"""List what a branch would publish and flag common mistakes. Run it inside the clone.

usage: python preflight.py [--base origin/BRANCH]
"""
import argparse
import re
import subprocess
import sys

for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8", errors="replace")

JUNK = re.compile(
    r"(^|/)(__pycache__|node_modules|\.venv|venv|\.idea|\.vscode|\.pytest_cache|\.claude)/"
    r"|\.(pyc|pyo|log|tmp|bak|orig|rej|swp)$|(^|/)(\.DS_Store|Thumbs\.db|\.env(\.local)?)$", re.I)
TEST = re.compile(r"(^|[/_.\-])(tests?|specs?|e2e|__tests__)([/_.\-]|$)|Tests?\.\w+$", re.I)
CODE = re.compile(r"\.(py|js|jsx|ts|tsx|mjs|cjs|go|rs|java|kt|c|cc|cpp|h|hpp|cs|rb|php|swift|scala|sol|sh|vue|svelte)$")
LOCAL = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+\w+|/home/(?!runner\b|user\b|node\b)\w+/|/Users/(?!runner\b|user\b)\w+/")
SECRET = re.compile(
    r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|sk-[A-Za-z0-9_\-]{24,}|AKIA[0-9A-Z]{16}|xox[abprs]-[\w-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----")
AI = re.compile(r"co-authored-by:.*(claude|copilot|codex|cursor|gemini|anthropic|openai)|generated (with|by) .*(claude|copilot|codex|cursor|gemini)", re.I)


def git(*args):
    run = subprocess.run(["git", "-c", "core.quotepath=false", *args], capture_output=True)
    if run.returncode:
        sys.exit(f"git {' '.join(args)}: {run.stderr.decode('utf-8', 'replace').strip()}")
    return run.stdout.decode("utf-8", "replace")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base", default="origin/HEAD", help="branch the PR targets (default: origin/HEAD)")
    base = git("merge-base", parser.parse_args().base, "HEAD").strip()
    span = f"{base}..HEAD"
    warnings = []

    commits = [c.split("\x1f") for c in git("log", "--format=%h%x1f%an <%ae>%x1f%cn <%ce>%x1f%B%x1e", span).split("\x1e") if c.strip()]
    if not commits:
        sys.exit("Nothing to publish: no commits after the base.")
    print(f"commits ({len(commits)}):")
    for sha, author, committer, message in commits:
        print(f"  {sha.strip()} {message.strip().splitlines()[0] if message.strip() else '(no message)'}")
        warnings += [f"attribution line in {sha.strip()}: {m.group(0)}" for m in AI.finditer(message)]
    people = sorted({p for c in commits for p in c[1:3]})
    print("names and emails that become public: " + ", ".join(people))

    files = []
    print("files:")
    for line in git("diff", "--numstat", "--no-renames", base, "HEAD").splitlines():
        added, removed, path = line.split("\t", 2)
        files.append(path)
        print(f"  +{added} -{removed} {path}")
        if JUNK.search(path):
            warnings.append(f"looks like a file that should not be published: {path}")
        elif added == "-":
            warnings.append(f"binary file: {path}")

    path, crlf = "?", set()
    for line in git("diff", "--no-ext-diff", "--no-renames", "-U0", base, "HEAD").split("\n"):
        if line.startswith("+++ "):
            path = line[6:]
        elif line.startswith("+"):
            if line.endswith("\r"):
                crlf.add(path)
            if LOCAL.search(line):
                warnings.append(f"path from a personal computer in {path}: {line[1:].strip()[:120]}")
            if SECRET.search(line):
                warnings.append(f"possible secret in {path} (value not shown)")

    warnings += [f"Windows line endings in added lines: {f}" for f in sorted(crlf)]
    if any(CODE.search(f) and not TEST.search(f) for f in files) and not any(TEST.search(f) for f in files):
        warnings.append("code changed, but no test did")
    dirty = git("status", "--porcelain").splitlines()
    if dirty:
        warnings.append(f"{len(dirty)} uncommitted or untracked file(s) are not part of the PR: " + ", ".join(d[3:] for d in dirty[:5]))

    print()
    for warning in warnings:
        print("CHECK: " + warning)
    print("Read the full diff as well." if warnings else "Nothing flagged. Read the full diff as well.")
    sys.exit(1 if warnings else 0)


if __name__ == "__main__":
    main()
