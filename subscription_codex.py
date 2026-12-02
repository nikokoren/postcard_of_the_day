#!/usr/bin/env python3
"""Run a caption-only Codex request with subscription auth on a hosted runner."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def subscription_auth(raw):
    try:
        auth = json.loads(raw)
    except (ValueError, TypeError):
        raise ValueError("CODEX_AUTH_JSON must be a ChatGPT CLI login file") from None
    if not isinstance(auth, dict) or auth.get("auth_mode") not in (None, "chatgpt") or auth.get("OPENAI_API_KEY"):
        raise ValueError("Only ChatGPT subscription authentication is accepted; API keys are disabled")
    tokens = auth.get("tokens")
    if not isinstance(tokens, dict) or not all(isinstance(tokens.get(k), str) and tokens[k].strip()
                                             for k in ("access_token", "refresh_token", "id_token")):
        raise ValueError("Use a successful personal codex login; subscription tokens are missing")
    return auth


def run(inputs, output):
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("CODEX_HOME"):
        raise ValueError("Run this helper only in its fresh GitHub-hosted job; keep managed/local logins untouched")
    auth = subscription_auth(os.environ.get("SUBSCRIPTION_AUTH", ""))
    directory = Path(inputs).resolve()
    output = Path(output).resolve()
    auth_path = Path.home() / ".codex/auth.json"
    auth_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Never overwrite an existing local or platform-managed login.
    fd = os.open(auth_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(auth, fh)
        environment = dict(os.environ)
        for name in ("SUBSCRIPTION_AUTH", "OPENAI_API_KEY", "CODEX_API_KEY", "AZURE_OPENAI_API_KEY"):
            environment.pop(name, None)
        output.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(prefix="caption-codex-") as working:
            result = subprocess.run([
                "codex", "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
                "--skip-git-repo-check", "--sandbox", "read-only",
                "--disable", "shell_tool", "--disable", "apps", "--disable", "plugins",
                "--disable", "multi_agent", "-c", 'web_search="disabled"',
                "-c", "project_doc_max_bytes=0",
                "--output-schema", str(directory / "schema.json"),
                "--output-last-message", str(output), "-"],
                input=(directory / "prompt.md").read_text(), cwd=working,
                env=environment, capture_output=True, text=True, timeout=900)
        if result.returncode:
            # Never echo credential-bearing CLI output or prompts into Actions logs.
            print("Codex subscription request failed. Sign in with ChatGPT and refresh CODEX_AUTH_JSON; "
                  "subscription limits or a temporary service error can also fail a request.", file=sys.stderr)
            if os.environ.get("GITHUB_STEP_SUMMARY"):
                with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fh:
                    fh.write("Codex subscription request failed; Claude fallback will be tried if configured. "
                             "For expired/revoked login, sign in again and replace CODEX_AUTH_JSON. No API billing fallback.\n")
            return 1
        if not output.is_file():
            raise ValueError("Codex returned no caption response")
        print("Codex returned a response; source/style/feed validation follows")
        return 0
    finally:
        auth_path.unlink(missing_ok=True)


def login_test():
    """Verify a real structured model response without reading the caption queue."""
    with tempfile.TemporaryDirectory(prefix="subscription-login-test-") as working:
        folder = Path(working)
        (folder / "prompt.md").write_text(
            'Do not use tools. Return only {"status":"subscription-auth-ok"}.')
        (folder / "schema.json").write_text(json.dumps({
            "type": "object", "additionalProperties": False, "required": ["status"],
            "properties": {"status": {"type": "string", "enum": ["subscription-auth-ok"]}}}))
        output = folder / "response.json"
        status = run(folder, output)
        if status:
            return status
        if json.loads(output.read_text()) != {"status": "subscription-auth-ok"}:
            raise ValueError("The login test did not return the required response")
    message = "Codex ChatGPT subscription login test passed. No captions were changed."
    print(message)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fh:
            fh.write(message + "\n")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs")
    parser.add_argument("--output")
    parser.add_argument("--test-login", action="store_true")
    args = parser.parse_args()
    try:
        if args.test_login:
            return login_test()
        if not args.inputs or not args.output:
            parser.error("--inputs and --output are required unless --test-login is set")
        return run(args.inputs, args.output)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        print("Subscription caption request could not run. Check the CLI login and runner setup. "
              "No credentials or raw CLI logs are printed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
