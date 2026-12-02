#!/usr/bin/env python3
"""Append a machine-readable review result to the workflow's existing reply."""
import json
import os
from pathlib import Path
import re
import sys


def receipt(comment_id, saved, applied, result, run_url, repository):
    if not re.fullmatch(r"[1-9][0-9]*", str(comment_id)):
        raise ValueError("a source review comment ID is required")
    prefix = f"https://github.com/{repository}/actions/runs/"
    if not run_url.startswith(prefix) or not re.fullmatch(r"[1-9][0-9]*", run_url[len(prefix):]):
        raise ValueError("receipt must point to this repository's workflow run")
    state = ("applied" if result == "success" else "saved") if saved == "true" else (
        "rejected" if applied == "false" else "failed")
    return {"comment_id": int(comment_id), "state": state, "run_url": run_url}


def main():
    data = receipt(os.environ["REVIEW_COMMENT_ID"], os.environ.get("SAVED", ""),
                   os.environ.get("APPLIED", ""), os.environ.get("RESULT", ""),
                   os.environ["RUN"], os.environ["GITHUB_REPOSITORY"])
    with Path(sys.argv[1]).open("a") as reply:
        reply.write("\n<!-- daily-review-receipt " + json.dumps(data, separators=(",", ":")) + " -->\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
