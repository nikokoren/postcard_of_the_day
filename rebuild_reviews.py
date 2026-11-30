#!/usr/bin/env python3
"""Refresh both review manifests and HTML from current repository decisions.

This is deliberately offline: reuse image measurements already cached in the
dated queue, and let the normal daily job measure new images. A Pages build
alone only republishes docs/; it does not run these generators.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REVIEW_DAYS = 7


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", help="YYYY-MM-DD, otherwise the recipe's current day")
    args = parser.parse_args()
    date_args = ["--date", args.date] if args.date else []
    for command in [
            ["daily.py", "--review", str(REVIEW_DAYS), "--no-check", *date_args],
            ["daily.py", "--curate", "--no-check", *date_args],
            ["review_page.py"]]:
        subprocess.run([sys.executable, *command], cwd=HERE, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
