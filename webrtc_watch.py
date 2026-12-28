#!/usr/bin/env python3
"""Security watch for the pinned WebRTC source. Standard library only.

  webrtc_watch.py cves --since 2026-11-01   WebRTC security lines of the Chrome Releases blog (desktop stable posts)
  webrtc_watch.py merges --branch 8127      commits that exist only on webrtc branch-heads/8127 (Google's merges)
  webrtc_watch.py tip --branch 8127         tip commit of branch-heads/8127
  webrtc_watch.py check --branch 8127       every title of required-security-merges.txt is in that branch
  webrtc_watch.py check --branch 8127 --commit <sha>   the same for the history of one commit, which must be on that branch
  webrtc_watch.py lk --since 2026-11-01     LiveKit commits that touch the frame cryptor files

Everything is asked at Google, never in our fork: a commit of ours is not a security merge.
Read-only: it only fetches public pages. Sources: chromereleases.googleblog.com (Blogger JSON feed),
webrtc.googlesource.com (Gitiles JSON), api.github.com (unauthenticated, 60 requests an hour).
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BLOG = "https://chromereleases.googleblog.com/feeds/posts/default"
GITILES = "https://webrtc.googlesource.com/src"
SEVERITIES = ("Critical", "High", "Medium", "Low")
CVE_LINE = re.compile(r"(?:(Critical|High|Medium|Low)\s+)?(CVE-\d{4}-\d+)\s*:?\s*(.*)")
DESKTOP_TITLES = ("Stable Channel Update for Desktop", "Extended Stable Update for Desktop")
CRYPTOR_PATHS = ("api/crypto", "sdk/objc/api/peerconnection/RTCFrameCryptor")


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "webrtc-watch"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8")


def gitiles_json(url):
    raw = fetch(url)
    return json.loads(raw.split("\n", 1)[1] if raw.startswith(")]}'") else raw)


def blog_posts(since, until, step_days=20):
    """Posts in [since, until); the feed caps a response, so ask in short windows."""
    start = since
    while start < until:
        end = min(start + dt.timedelta(days=step_days), until)
        query = urllib.parse.urlencode({
            "alt": "json", "max-results": 500,
            "published-min": start.strftime("%Y-%m-%dT00:00:00"),
            "published-max": end.strftime("%Y-%m-%dT00:00:00"),
        })
        for entry in json.loads(fetch(f"{BLOG}?{query}"))["feed"].get("entry", []):
            yield entry
        start = end


def post_lines(entry):
    text = html.unescape(re.sub(r"<[^>]+>", "\n", entry["content"]["$t"]))
    return [line.strip() for line in text.split("\n") if line.strip()]


def webrtc_cves(entry):
    """(severity, cve, description) for each WebRTC line; the severity may sit on the line before the CVE."""
    lines = post_lines(entry)
    for i, line in enumerate(lines):
        if "WebRTC" not in line:
            continue
        match = CVE_LINE.search(line)
        if not match:
            continue
        severity = match.group(1) or next((p for p in reversed(lines[max(0, i - 2):i]) if p in SEVERITIES), "?")
        yield severity, match.group(2), match.group(3).rstrip(".")


def cmd_cves(args):
    since = dt.datetime.strptime(args.since, "%Y-%m-%d")
    seen = {}
    for entry in blog_posts(since, dt.datetime.now() + dt.timedelta(days=1)):
        title = entry["title"]["$t"]
        if not title.startswith(DESKTOP_TITLES):
            continue
        version = (re.findall(r"\d{3}\.0\.\d+\.\d+", " ".join(post_lines(entry))) or ["?"])[0]
        for severity, cve, description in webrtc_cves(entry):
            seen.setdefault(cve, (entry["published"]["$t"][:10], version, severity, description))
    for cve, (date, version, severity, description) in sorted(seen.items(), key=lambda kv: kv[1]):
        print(f"{date}  {version:<16} {severity:<8} {cve}  {description}")
    print(f"{len(seen)} WebRTC CVE(s) since {args.since}; Critical and High need a decision")
    return 0


def log_url(ref, extra=""):
    return f"{GITILES}/+log/{ref}?format=JSON&n=1000{extra}"


def cmd_tip(args):
    commit = gitiles_json(f"{GITILES}/+log/refs/branch-heads/{args.branch}?format=JSON&n=1")["log"][0]
    print(commit["commit"], commit["committer"]["time"], commit["message"].split("\n")[0])
    return 0


def cmd_merges(args):
    log = gitiles_json(log_url(f"refs/heads/main..refs/branch-heads/{args.branch}"))["log"]
    for commit in log:
        print(commit["committer"]["time"][4:16], commit["commit"][:9], commit["message"].split("\n")[0])
    print(f"{len(log)} commit(s) only on branch-heads/{args.branch}")
    return 0


def required_titles():
    with open(os.path.join(HERE, "required-security-merges.txt"), encoding="utf-8") as handle:
        return [line.strip() for line in handle if line.strip() and not line.startswith("#")]


def is_on_branch(commit, branch):
    """Gitiles knows commits of every branch, so finding a SHA there does not mean that this release has it."""
    try:
        return not gitiles_json(log_url(f"refs/branch-heads/{branch}..{commit}"))["log"]
    except urllib.error.HTTPError as error:
        if error.code == 404:  # Google does not know the commit, or the branch
            return False
        raise


def cmd_check(args):
    if args.commit and not is_on_branch(args.commit, args.branch):
        print(f"NOT ON branch-heads/{args.branch}: {args.commit}")
        return 1
    missing = set(required_titles())
    found = {}
    page_token = ""
    for _ in range(12):
        page = gitiles_json(log_url(args.commit or f"refs/branch-heads/{args.branch}", page_token))
        for commit in page["log"]:
            first_line = commit["message"].split("\n")[0]
            for title in list(missing):
                if title in first_line:
                    found[title] = commit["commit"][:9]
                    missing.discard(title)
        if not missing or "next" not in page:
            break
        page_token = f"&s={page['next']}"
    for title, commit in found.items():
        print(f"IN       {commit}  {title}")
    for title in sorted(missing):
        print(f"MISSING  {title}")
    return 1 if missing else 0


def cmd_lk(args):
    env = dict(line.strip().split("=", 1) for line in open(os.path.join(HERE, "versions.env"), encoding="utf-8")
               if re.match(r"^[A-Z_]+=", line))
    repo, branch = env["LK_REPO"], env["LK_BRANCH"]
    seen = {}
    for path in CRYPTOR_PATHS:
        query = urllib.parse.urlencode({"sha": branch, "path": path, "since": f"{args.since}T00:00:00Z"})
        for commit in json.loads(fetch(f"https://api.github.com/repos/{repo}/commits?{query}")):
            seen[commit["sha"]] = (commit["commit"]["committer"]["date"][:10], commit["commit"]["message"].split("\n")[0])
    for sha, (date, title) in sorted(seen.items(), key=lambda kv: kv[1]):
        print(f"{date}  {sha[:9]}  {title}")
    print(f"{len(seen)} commit(s) on {repo}@{branch} touching the cryptor since {args.since} (pinned: {env['LK_COMMIT'][:9]})")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, handler in (("tip", cmd_tip), ("merges", cmd_merges), ("check", cmd_check)):
        p = sub.add_parser(name)
        p.add_argument("--branch", required=True, help="branch-heads number, for example 8127")
        if name == "check":
            p.add_argument("--commit", help="check the history of this commit instead of the branch tip (shallow checkouts)")
        p.set_defaults(handler=handler)
    for name, handler in (("cves", cmd_cves), ("lk", cmd_lk)):
        p = sub.add_parser(name)
        p.add_argument("--since", required=True, help="YYYY-MM-DD")
        p.set_defaults(handler=handler)
    args = parser.parse_args()
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
