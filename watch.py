#!/usr/bin/env python3
"""Usage Limit Watch: reads your Claude plan usage through Claude Code and acts once at a threshold.

Two subcommands, called by action.yml:
  read     asks Claude Code one tiny question (Haiku, no tools, one-line system prompt) and reads the
           `rate_limit_event` it emits. Rechecks a few times when close to the threshold.
           Writes outputs: percent, resets-at, crossed, status.
  deliver  acts on a crossing (or a test): opens an issue, calls a webhook, or does nothing.

Only the unmodified Claude Code binary ever sees your token. Nothing here prints it.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone


def env(name, default=""):
    return os.environ.get(name, default).strip()


def output(key, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            f.write(f"{key}={value}\n")


HIDE = env("INPUT_HIDE_NUMBERS", "true").lower() == "true"


def say(msg_with_numbers, msg_without_numbers):
    print(msg_without_numbers if HIDE else msg_with_numbers)


# ---------------- read ----------------

def ask_claude(token, model):
    cmd = ["claude", "-p", "ok", "--model", model,
           "--output-format", "stream-json", "--verbose", "--max-turns", "1",
           "--tools", "", "--strict-mcp-config", "--no-session-persistence",
           "--system-prompt", "Reply only: ok"]
    child_env = {k: v for k, v in os.environ.items()
                 if not k.startswith("INPUT_") and k not in ("GITHUB_TOKEN", "GH_TOKEN")}
    child_env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    try:
        return subprocess.run(cmd, env=child_env, capture_output=True, text=True,
                              timeout=180, stdin=subprocess.DEVNULL).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        print(f"::warning::Claude Code did not run ({type(e).__name__})")
        return ""


def parse(stream, window):
    """Return (utilization 0..1, resets_at, status) for the window, plus token usage."""
    found, usage, error = None, None, None
    for line in stream.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "result":
            usage = d.get("usage")
            if d.get("is_error"):
                error = str(d.get("result"))[:200]
        if d.get("type") != "rate_limit_event":
            continue
        info = d.get("rate_limit_info") or {}
        w = (info.get("unifiedWindows") or {}).get(window)
        if w and w.get("utilization") is not None:
            found = (float(w["utilization"]), w.get("resetsAt"), w.get("status") or info.get("status"))
        elif info.get("rateLimitType") == window and info.get("utilization") is not None:
            found = (float(info["utilization"]), info.get("resetsAt"), info.get("status"))
    return found, usage, error


def read_once(token, window, model):
    found, usage, error = parse(ask_claude(token, model), window)
    if usage:
        print(f"Probe cost: {usage.get('input_tokens')} input + {usage.get('output_tokens')} output tokens "
              f"({model}).")
    if error and not found:
        print(f"::warning::Claude Code answered with an error: {error}")
    return found


def cmd_read():
    token = env("INPUT_CLAUDE_CODE_OAUTH_TOKEN")
    if not token:
        print("::error::Missing input claude-code-oauth-token (create it with `claude setup-token`).")
        return 1
    window = env("INPUT_WINDOW", "seven_day")
    model = env("INPUT_PROBE_MODEL", "haiku")
    threshold = float(env("INPUT_THRESHOLD", "90"))
    hot_zone = float(env("INPUT_HOT_ZONE", "5"))
    rechecks = int(env("INPUT_RECHECKS", "5"))
    interval = int(env("INPUT_RECHECK_INTERVAL_SECONDS", "300"))

    for attempt in range(rechecks + 1):
        found = read_once(token, window, model)
        if not found:
            time.sleep(20)
            found = read_once(token, window, model)
        if not found:
            print(f"::error::Could not read the '{window}' window from Claude Code. "
                  "Check the token (it may have expired) and the window name.")
            return 1
        util, resets_at, status = found
        percent = round(util * 100 if util <= 1.5 else util, 1)
        resets_at = int(float(resets_at)) if resets_at else 0
        crossed = percent >= threshold
        reset_txt = datetime.fromtimestamp(resets_at, timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if resets_at else "?"
        say(f"{window}: {percent}% used (threshold {threshold}%), resets {reset_txt}.",
            f"{window}: {'at or above' if crossed else 'below'} the threshold "
            f"(numbers hidden; set hide-numbers: false to show them).")
        if crossed or percent < threshold - hot_zone or attempt == rechecks:
            break
        say(f"Within {hot_zone} points of the threshold: checking again in {interval // 60} min.",
            f"Close to the threshold: checking again in {interval // 60} min.")
        time.sleep(interval)

    output("percent", percent)
    output("resets-at", resets_at)
    output("crossed", "true" if crossed else "false")
    output("status", status or "")
    return 0


# ---------------- deliver ----------------

def fill(text, values):
    for k, v in values.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def post(url, body, headers):
    req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except urllib.error.URLError as e:
        return None, str(e.reason).encode()


def cmd_deliver():
    test = env("INPUT_TEST_DELIVERY", "false").lower() == "true"
    resets = env("RESETS_AT", "0") or "0"
    values = {
        "percent": env("PERCENT", "0"),
        "threshold": env("INPUT_THRESHOLD", "90"),
        "window": env("INPUT_WINDOW", "seven_day"),
        "resets_at": datetime.fromtimestamp(int(resets), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        if resets != "0" else "?",
    }
    title = fill(env("INPUT_TEST_TITLE") if test else env("INPUT_ISSUE_TITLE"), values)
    body = fill(env("INPUT_ISSUE_BODY"), values)
    values["title"] = title
    mode = env("INPUT_ON_THRESHOLD", "issue")

    if mode == "none":
        print("on-threshold is 'none': nothing to deliver. Use the 'crossed' output in your own steps.")
        output("delivered", "true")
        return 0

    if mode == "webhook":
        url = env("INPUT_WEBHOOK_URL")
        if not url:
            print("::error::on-threshold is 'webhook' but webhook-url is empty.")
            return 1
        payload = fill(env("INPUT_WEBHOOK_BODY", '{"text": "{title}"}'), {k: json.dumps(str(v))[1:-1]
                                                                          for k, v in values.items()})
        headers = {"Content-Type": "application/json", "anthropic-version": "2023-06-01"}
        if env("INPUT_WEBHOOK_TOKEN"):
            headers["Authorization"] = f"Bearer {env('INPUT_WEBHOOK_TOKEN')}"
        status, _ = post(url, payload.encode(), headers)
        print(f"Webhook answered HTTP {status}.")
        ok = status is not None and 200 <= status < 300
        output("delivered", "true" if ok else "false")
        return 0 if ok else 1

    if mode == "issue":
        repo, token = env("GITHUB_REPOSITORY"), env("INPUT_GITHUB_TOKEN")
        api = env("GITHUB_API_URL", "https://api.github.com")
        data = {"title": title, "body": body}
        labels = [x.strip() for x in env("INPUT_ISSUE_LABELS").split(",") if x.strip()]
        if labels:
            data["labels"] = labels
        status, resp = post(f"{api}/repos/{repo}/issues", json.dumps(data).encode(),
                            {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                             "Content-Type": "application/json"})
        if status == 201:
            print(f"Opened issue: {json.loads(resp).get('html_url')}")
            output("delivered", "true")
            return 0
        print(f"::error::Could not open the issue (HTTP {status}). The workflow needs `permissions: issues: write`.")
        output("delivered", "false")
        return 1

    print(f"::error::Unknown on-threshold value '{mode}'. Use issue, webhook or none.")
    return 1


if __name__ == "__main__":
    sys.exit({"read": cmd_read, "deliver": cmd_deliver}[sys.argv[1]]())
