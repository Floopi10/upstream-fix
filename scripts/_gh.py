"""Small helper around the GitHub CLI."""
import json
import subprocess
import sys
import time

for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8", errors="replace")


class GhError(Exception):
    pass


def gh(*args, tries=3):
    """Run gh and return the parsed JSON output. Retries network errors only."""
    for attempt in range(tries):
        try:
            run = subprocess.run(["gh", *args], capture_output=True, timeout=60)
        except FileNotFoundError:
            sys.exit("GitHub CLI not found: https://cli.github.com")
        except subprocess.TimeoutExpired:
            error = "timed out"
        else:
            if run.returncode == 0:
                return json.loads(run.stdout.decode("utf-8") or "null")
            error = run.stderr.decode("utf-8", "replace").strip()
            if "HTTP 4" in error or "auth login" in error:
                break
        if attempt < tries - 1:
            time.sleep(2 * (attempt + 1))
    raise GhError(error)
