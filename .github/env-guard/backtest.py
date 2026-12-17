#!/usr/bin/env python3
"""Replay env-guard over merged pull requests and summarise the verdicts.

  gh pr list --repo egovernments/DIGIT-DevOps --base unified-dev --state merged --limit 3000 \
     --json number,title,author,mergedAt,mergeCommit > prs.json
  python3 .github/env-guard/backtest.py --branch unified-dev --prs prs.json [--csv out.csv]

Each PR is judged as its squash commit against that commit's parent (what the PR changed),
with the current policy. Needs the branch history fetched locally.
"""
import argparse
import collections
import csv
import datetime as dt
import json
import os
import subprocess
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from guard import Guard, Repo  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--policy", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy.yaml"))
    ap.add_argument("--branch", required=True)
    ap.add_argument("--prs", required=True)
    ap.add_argument("--csv")
    a = ap.parse_args()
    policy = yaml.safe_load(open(a.policy))
    repo = Repo(a.repo)
    rows, verdicts, rules = [], collections.Counter(), collections.Counter()
    for pr in sorted(json.load(open(a.prs)), key=lambda p: p["number"]):
        sha = (pr.get("mergeCommit") or {}).get("oid")
        if not sha:
            continue
        try:
            parent = repo.git("rev-parse", f"{sha}^1").strip()
            before = (dt.datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00")) - dt.timedelta(days=7)).isoformat()
            b7 = repo.git("rev-list", "-1", f"--before={before}", parent).strip() or None
            res = Guard(repo, policy, a.branch, parent, sha, b7).run()
        except subprocess.CalledProcessError:
            continue
        v = res.verdict
        verdicts[v] += 1
        top = sorted({f.rule for f in res.findings if f.level == v})
        for r in top:
            rules[(v, r)] += 1
        rows.append([pr["number"], v, ";".join(top), pr["author"]["login"], pr["title"][:90]])
    total = sum(verdicts.values())
    print(f"{a.branch}: {total} merged PRs replayed")
    for v in ("auto", "devops", "fail"):
        print(f"  {v:7} {verdicts[v]:4}  ({100 * verdicts[v] / max(total, 1):.0f}%)")
    print("  deciding rules:")
    for (v, r), n in rules.most_common(25):
        print(f"    {n:4} {v:7} {r}")
    if a.csv:
        with open(a.csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["pr", "verdict", "rules", "author", "title"])
            w.writerows(rows)


if __name__ == "__main__":
    main()
