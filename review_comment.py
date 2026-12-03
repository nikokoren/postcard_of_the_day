#!/usr/bin/env python3
"""Load an owner-authored review comment for webhook processing or safe replay."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def load_comment(event, repository, owner, actor, event_name, fetch):
    if event_name == "workflow_dispatch":
        if actor != owner:
            raise ValueError("only the repository owner may replay reviews")
        comment_id = str((event.get("inputs") or {}).get("comment_id") or "")
        if not re.fullmatch(r"[1-9][0-9]*", comment_id):
            raise ValueError("comment_id must be the numeric ID of an existing review comment")
        comment = fetch(f"repos/{repository}/issues/comments/{comment_id}")
    elif event_name == "issue_comment":
        comment = event["comment"]
    else:
        raise ValueError("unsupported review event")
    if (comment.get("user") or {}).get("login") != owner:
        raise ValueError("review comment must be authored by the repository owner")
    issue = re.fullmatch(r"https://api\.github\.com/repos/" + re.escape(repository)
                         + r"/issues/([1-9][0-9]*)", comment.get("issue_url") or "")
    if not issue or not isinstance(comment.get("body"), str):
        raise ValueError("review comment has no valid issue or text")
    return issue[1], comment["body"]


def main():
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        issue, body = load_comment(
            event,
            os.environ["GITHUB_REPOSITORY"], os.environ["REPO_OWNER"],
            os.environ["GITHUB_ACTOR"], os.environ["GITHUB_EVENT_NAME"],
            lambda path: json.loads(subprocess.check_output(["gh", "api", path], text=True)))
        comment_id = str((event.get("inputs") or {}).get("comment_id") if
                         os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch" else event["comment"]["id"])
        if not re.fullmatch(r"[1-9][0-9]*", comment_id):
            raise ValueError("invalid source comment ID")
        (Path(os.environ["RUNNER_TEMP"]) / "review-comment.txt").write_text(body)
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            output.write(f"issue={issue}\ncomment_id={comment_id}\n")
        print(f"Loaded an owner-authored review for issue #{issue}")
        return 0
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        print(f"Cannot load review comment: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
