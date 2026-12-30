#!/usr/bin/env python3
"""Report whether a GitHub project is a good target for an outside pull request.

usage: python repo_check.py owner/repo [owner/repo ...]
       python repo_check.py owner/repo --file path/to/file   open PRs that change this file
"""
import base64
import re
import sys
from collections import Counter
from datetime import datetime, timezone

from _gh import GhError, gh

INSIDERS = {"OWNER", "MEMBER", "COLLABORATOR"}
RULE_FILE = re.compile(
    r"(^|/)(contributing|agents|claude|pull_request_template|(ai|llm)[-_ ]?(policy|usage|contributions?)|"
    r"governance|security|cla)(\.(md|mdx|rst|txt|adoc))?$",
    re.I,
)
RULES = {
    "AI": r"\b(AI|LLMs?|Claude|Copilot|ChatGPT|Codex)\b|\b(machine|auto)-generated",
    "CLA": r"\bCLA\b|contributor licen[sc]e agreement",
    "sign-off": r"\bDCO\b|signed-off-by|sign-off|developer certificate",
    "signed commits": r"(signed|verified|sign (your|all)) commits",
    "issue first": r"(open|create|file|discuss|start).{0,40}\b(issue|discussion)\b.{0,60}\b(before|first|prior)\b"
    r"|\b(before|first|prior)\b.{0,80}\b(issue|discussion)\b",
    "changelog": r"\bchangesets?\b|\bchangelog\b",
}


OPEN_PRS = """query($q:String!,$after:String){search(query:$q,type:ISSUE,first:25,after:$after){
 pageInfo{hasNextPage endCursor}
 nodes{... on PullRequest{number title url createdAt author{login __typename}
  comments(first:20){nodes{author{login __typename}}} reviews(first:20){nodes{author{login __typename}}}
  files(first:100){nodes{path}}}}}}"""


def open_prs(repo, pages):
    prs, after = [], None
    for _ in range(pages):
        args = ["api", "graphql", "-f", f"query={OPEN_PRS}", "-f", f"q=repo:{repo} is:pr is:open sort:created-desc"]
        found = gh(*args, *(["-f", f"after={after}"] if after else []))["data"]["search"]
        prs += [n for n in found["nodes"] if n]
        after = found["pageInfo"]["endCursor"]
        if not found["pageInfo"]["hasNextPage"]:
            return prs, True
    return prs, False


def who(node):
    return (node.get("author") or {}).get("login")


def days_ago(stamp):
    return (datetime.now(timezone.utc) - datetime.fromisoformat(stamp.replace("Z", "+00:00"))).days


def rule_files(repo, branch):
    """Rule files of the project (nearest to the root first) and of its organisation."""
    tree = gh("api", f"repos/{repo}/git/trees/{branch}?recursive=1")
    paths = [t["path"] for t in tree["tree"] if t["type"] == "blob" and RULE_FILE.search(t["path"])]
    paths = [p for p in paths if "node_modules/" not in p and "vendor/" not in p]
    paths = [p for p in paths if "contributing" in p.lower() or p.rpartition("/")[0].lower() in ("", ".github", "docs")]
    found = [(repo, p) for p in sorted(paths, key=lambda p: (p.count("/"), p))[:8]]
    if not any("contributing" in p.lower() for _, p in found):
        shared = f"{repo.split('/')[0]}/.github"
        try:
            for item in gh("api", f"repos/{shared}/contents"):
                if item["type"] == "file" and RULE_FILE.search(item["name"]):
                    found.append((shared, item["name"]))
        except GhError:
            pass
    return found


def check(repo):
    info = gh("api", f"repos/{repo}")
    repo = info["full_name"]
    print(f"\n=== {repo} ===")
    print(f"{info['stargazers_count']} stars, last push {days_ago(info['pushed_at'])} days ago, "
          f"license {(info.get('license') or {}).get('spdx_id') or 'none'}, default branch {info['default_branch']}")

    stop = []
    if info["archived"]:
        stop.append("the repository is archived")
    if info.get("pull_request_creation_policy") == "collaborators_only":
        stop.append("only collaborators can open pull requests")
    if not info.get("allow_forking", True):
        stop.append("forking is disabled")

    recent = [p for p in gh("api", f"repos/{repo}/pulls?state=closed&sort=updated&direction=desc&per_page=100")
              if (p.get("user") or {}).get("type") != "Bot"]
    # GitHub hides private members, so a branch inside the repository also counts as push access.
    team = {p["user"]["login"] for p in recent if p.get("user") and (
        p["author_association"] in INSIDERS or ((p["head"].get("repo") or {}).get("full_name") == repo))}
    outside = [p for p in recent if p.get("user") and p["user"]["login"] not in team]
    merged = [p for p in outside if p["merged_at"]]
    print(f"outsiders in the last {len(recent)} closed PRs: {len(merged)} merged, {len(outside) - len(merged)} closed without a merge"
          + (f", last merge {min(days_ago(p['merged_at']) for p in merged)} days ago" if merged else ""))
    if merged:
        names = Counter(p["user"]["login"] for p in merged).most_common(5)
        print("  merged outsiders: " + ", ".join(f"{n} {c}" for n, c in names) + "  (a high count may be a team member)")
    elif outside:
        print("  no merge from an outsider. Some projects merge by hand, so look at a few closed PRs.")
    bases = Counter(p["base"]["ref"] for p in recent if p["merged_at"]).most_common(3)
    if len(bases) > 1:
        print("  merged into: " + ", ".join(f"{b} {c}" for b, c in bases) + "  (check which branch takes fixes)")

    waiting = [p for p in open_prs(repo, 1)[0]
               if who(p) and p["author"]["__typename"] != "Bot" and who(p) not in team and days_ago(p["createdAt"]) >= 7]
    answered = [p for p in waiting if any(
        who(n) and who(n) != who(p) and n["author"]["__typename"] != "Bot" for n in p["comments"]["nodes"] + p["reviews"]["nodes"])]
    if waiting:
        print(f"open PRs from outsiders, a week or older: {len(waiting)}, of them {len(answered)} have a reply from a person")

    mine = gh("search", "prs", "--repo", repo, "--author", "@me", "--json", "number,title,state")
    for pr in mine:
        print(f"yours already: #{pr['number']} {pr['state']} {pr['title']}")

    rules = rule_files(repo, info["default_branch"])
    if not rules:
        print("rules: no rule files found. Look at the README, the CI config and recent PRs.")
    for source, path in rules:
        blob = gh("api", f"repos/{source}/contents/{path}")
        text = base64.b64decode(blob.get("content") or "").decode("utf-8", "replace")
        print(f"rules: https://github.com/{source}/blob/HEAD/{path}")
        shown = {}
        for number, line in enumerate(text.splitlines(), 1):
            tags = [t for t, p in RULES.items() if re.search(p, line, 0 if t in ("AI", "CLA") else re.I)]
            tags = [t for t in tags if shown.get(t, 0) < 3]
            if tags:
                for tag in tags:
                    shown[tag] = shown.get(tag, 0) + 1
                print(f"  {number}: [{', '.join(tags)}] {line.strip()[:200]}")

    print("STOP: " + "; ".join(stop) if stop else "No hard blocker found by this script. Read the rule files in full.")


def touching(repo, path):
    prs, complete = open_prs(repo, 8)
    hits = [p for p in prs if any(f["path"].endswith(path) for f in (p["files"] or {"nodes": []})["nodes"])]
    print(f"{len(prs)} open PRs checked" + ("" if complete else " (newest only)") + f", {len(hits)} change {path}")
    for p in hits:
        print(f"  #{p['number']} {p['title']} {p['url']}")


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    args, path = sys.argv[1:], None
    if "--file" in args:
        at = args.index("--file")
        path = args[at + 1] if at + 1 < len(args) else sys.exit(__doc__)
        del args[at:at + 2]
    failed = False
    for arg in args:
        repo = re.sub(r"^https?://github\.com/", "", arg).strip("/").removesuffix(".git")
        try:
            touching(repo, path) if path else check(repo)
        except GhError as error:
            failed = True
            print(f"\n=== {repo} ===\nFAILED: {error}")
    sys.exit(failed)


if __name__ == "__main__":
    main()
