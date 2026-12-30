# upstream-fix

A skill for Claude Code that finds a real bug in someone else's open-source project, proves it, and prepares a pull request the maintainers can merge.

It is built around three rules:

1. **Proof first.** The bug is reproduced, and the test must fail on the old code and pass on the new one.
2. **Nothing public without your yes.** You see the target and the exact text before anything is forked, pushed or posted.
3. **The project's rules win.** CLA, sign-off, changesets, base branch and AI disclosure are checked before the work starts.

## Install

You need `git`, Python 3.9+ and the [GitHub CLI](https://cli.github.com), logged in with `gh auth login`.

```bash
git clone https://github.com/Floopi10/upstream-fix ~/.claude/skills/upstream-fix
```

Start a new Claude Code session and ask, for example:

- "Find a bug in a project I use and prepare a fix"
- "Something is wrong in this module of owner/repo. Check it and get a PR ready"
- "What is new on my open pull requests?"

## Scripts

They use only the Python standard library, only read from GitHub, and also work without Claude. Run them from the skill folder, except `preflight.py`, which runs inside your clone.

| Command | What it tells you |
| --- | --- |
| `python scripts/repo_check.py owner/repo` | Is the project alive, do outsiders get merged, do old PRs get replies, what do its rules say about AI, CLA, sign-off and issues. With `--file path`: open PRs that change the same file |
| `python scripts/preflight.py --base origin/main` | What your branch would publish: names, emails, files, plus junk files, local paths, possible secrets and missing tests |
| `python scripts/pr_status.py` | Your open PRs in other projects: people's replies first, then failed checks, conflicts and bot findings |

## What it is not for

Sending dozens of guesses. Maintainers notice, and projects close such PRs or block the author. Two or three proven fixes a week in projects you know will do more for you than a hundred typo PRs.

## License

MIT
