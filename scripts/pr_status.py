#!/usr/bin/env python3
"""Show your pull requests in other people's projects: replies, failed checks and conflicts.

usage: python pr_status.py [--days 90] [--all]
"""
import argparse
import re
from datetime import date, timedelta

from _gh import GhError, gh

QUERY = """query($q:String!,$after:String){viewer{login} search(query:$q,type:ISSUE,first:25,after:$after){
 pageInfo{hasNextPage endCursor}
 nodes{... on PullRequest{url title state isDraft mergeable reviewDecision updatedAt
  repository{owner{login}}
  comments(last:15){nodes{author{login __typename} createdAt bodyText}}
  reviews(last:15){nodes{author{login __typename} createdAt state bodyText}}
  reviewThreads(last:30){nodes{isResolved isOutdated path comments(last:1){nodes{author{login __typename} createdAt bodyText}}}}
  commits(last:1){nodes{commit{statusCheckRollup{contexts(first:60){nodes{
   ... on CheckRun{name conclusion} ... on StatusContext{context state}}}}}}}}}}}"""
BAD = {"FAILURE", "ERROR", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}


def is_bot(author):
    login = (author or {}).get("login") or ""
    return (author or {}).get("__typename") == "Bot" or bool(re.search(r"(\[bot\]|-bot|assistant)$", login, re.I))


def short(text, size=220):
    text = " ".join(text.split())
    return text if len(text) <= size else text[: size - 3] + "..."


def fetch(query):
    me, prs, after = None, [], None
    while True:
        args = ["api", "graphql", "-f", f"query={QUERY}", "-f", f"q={query}"]
        if after:
            args += ["-f", f"after={after}"]
        data = gh(*args)["data"]
        me = data["viewer"]["login"]
        prs += [n for n in data["search"]["nodes"] if n]
        page = data["search"]["pageInfo"]
        if not page["hasNextPage"]:
            return me, prs
        after = page["endCursor"]


def describe(pr, me):
    """Return (priority, lines) for one PR."""
    talk = [(c["createdAt"], c["author"], c["bodyText"]) for c in pr["comments"]["nodes"]]
    talk += [(r["createdAt"], r["author"], f"[{r['state'].lower()}] {r['bodyText']}")
             for r in pr["reviews"]["nodes"] if r["bodyText"] or r["state"] != "COMMENTED"]
    for thread in pr["reviewThreads"]["nodes"]:
        if not thread["isResolved"] and not thread["isOutdated"]:
            talk += [(c["createdAt"], c["author"], f"{thread['path']}: {c['bodyText']}") for c in thread["comments"]["nodes"]]
    talk.sort(key=lambda t: t[0])
    last_mine = max((t[0] for t in talk if (t[1] or {}).get("login") == me), default="")
    others = [t for t in talk if (t[1] or {}).get("login") != me]
    people = [t for t in others if not is_bot(t[1]) and t[0] > last_mine]
    bots = [t for t in others if is_bot(t[1])]

    lines, priority = [], 3
    if pr["mergeable"] == "CONFLICTING":
        lines.append("conflict with the base branch")
        priority = 2
    failed = []
    for commit in pr["commits"]["nodes"]:
        for item in ((commit["commit"]["statusCheckRollup"] or {}).get("contexts") or {}).get("nodes", []):
            if (item.get("conclusion") or item.get("state")) in BAD:
                failed.append(item.get("name") or item.get("context"))
    if failed:
        lines.append("failed checks: " + ", ".join(failed[:6]))
        priority = 2
    if pr["reviewDecision"] in ("APPROVED", "CHANGES_REQUESTED"):
        lines.append("review: " + pr["reviewDecision"].lower().replace("_", " "))
    for stamp, author, text in people[-3:]:
        lines.append(f"{stamp[:10]} {(author or {}).get('login', 'ghost')}: {short(text)}")
        priority = 1
    for thread in pr["reviewThreads"]["nodes"]:
        last = (thread["comments"]["nodes"] or [None])[0]
        if last and is_bot(last["author"]) and not thread["isResolved"] and not thread["isOutdated"]:
            lines.append(f"unresolved bot comment on {thread['path']}: {short(last['bodyText'])}")
            priority = min(priority, 2)
    if bots:
        lines.append("bots: " + ", ".join(sorted({t[1]["login"] for t in bots})))
    return priority, lines


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--days", type=int, default=90, help="how far back to look for merged and closed PRs")
    parser.add_argument("--all", action="store_true", help="include PRs in your own repositories")
    options = parser.parse_args()
    since = date.today() - timedelta(days=options.days)
    try:
        me, prs = fetch("is:pr is:open author:@me archived:false sort:updated-desc")
        done = fetch(f"is:pr is:closed author:@me closed:>={since} sort:updated-desc")[1]
    except GhError as error:
        raise SystemExit(f"FAILED: {error}")
    if not options.all:
        prs, done = ([p for p in group if p["repository"]["owner"]["login"] != me] for group in (prs, done))

    merged = [p for p in done if p["state"] == "MERGED"]
    print(f"{me}: {len(prs)} open, {len(merged)} merged and {len(done) - len(merged)} closed in {options.days} days")
    for pr in done:
        print(f"  {pr['state'].lower()}: {pr['title']} {pr['url']}")
    described = sorted(((describe(p, me), p) for p in prs), key=lambda d: d[0][0])
    for wanted, title in ((1, "A PERSON REPLIED"), (2, "CHECKS, CONFLICTS OR BOT FINDINGS"), (3, "WAITING")):
        group = [(lines, pr) for (priority, lines), pr in described if priority == wanted]
        if group:
            print(f"\n{title} ({len(group)})")
        for lines, pr in group:
            print(f"- {pr['title']}{' [draft]' if pr['isDraft'] else ''}\n  {pr['url']}")
            for line in lines:
                print("    " + line)


if __name__ == "__main__":
    main()
