#!/usr/bin/env python3
"""Check that every catalog homepage and source URL still answers.

This is the upstream liveness check behind
``.github/workflows/upstream-check.yml``: for each tool in
``catalog.json`` it issues a HEAD request to the homepage and the
source URL (falling back to GET when HEAD is refused), with a 10
second timeout, one URL at a time. It prints a per-tool report plus
a summary count and exits non-zero when any URL fails, so a dead
upstream or a renamed repository shows up as a CI failure instead
of a silent broken catalog entry. The one exception is a short
allowlist of official homepages known to bot-block automated
requests with 403 while the page itself is alive: those report a
warning instead of failing the run.

Stdlib only. It never installs or executes anything.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


TIMEOUT_SECONDS = 10
RETRY_DELAY_SECONDS = 3
USER_AGENT = "DarkFly-Tool upstream check (catalog liveness)"

# Official homepages that intermittently answer automated requests
# with 403 (bot blocking) while the page is alive in a browser.
# A 403 from one of these exact URLs is a warning, not a failure.
# Every other 403 still fails the check. Keep this list short and
# only add a URL after confirming the page loads for a human.
KNOWN_BOT_BLOCKED_URLS = frozenset({
    "https://www.aircrack-ng.org",
})


def check_url(url: str) -> str:
    """Return a one-line verdict for one URL: ok, an HTTP status, or
    an error description."""

    # One retry on a network error or timeout: a single slow answer
    # (exiftool.org, 21 Dec 2026) should not turn the weekly run red
    # when the page itself is alive. HTTP statuses are not retried.
    for attempt in (1, 2):
        verdict = _check_url_once(url)
        if not verdict.startswith("error:") or attempt == 2:
            return verdict
        time.sleep(RETRY_DELAY_SECONDS)
    return "error: no verdict"  # pragma: no cover - defensive


def _check_url_once(url: str) -> str:
    for method in ("HEAD", "GET"):
        request = urllib.request.Request(
            url, method=method, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request,
                                        timeout=TIMEOUT_SECONDS) as resp:
                return f"ok ({resp.status})"
        except urllib.error.HTTPError as exc:
            if exc.code in (405, 501, 404, 403) and method == "HEAD":
                continue  # some hosts refuse HEAD or answer it
                # with 404/403 while GET serves the page fine
                # (e.g. portswigger.net); retry with GET
            if exc.code == 403 and url in KNOWN_BOT_BLOCKED_URLS:
                return "warn (403, known bot block)"
            return f"http {exc.code}"
        except urllib.error.URLError as exc:
            return f"error: {exc.reason}"
        except (TimeoutError, OSError) as exc:
            return f"error: {exc}"
    return "error: no verdict"  # pragma: no cover - defensive


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    catalog_path = Path(args[0]) if args else Path("catalog.json")
    try:
        data = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Cannot read catalog at {catalog_path}: {exc}",
              file=sys.stderr)
        return 2

    checked = 0
    failed = 0
    warnings = 0
    for tool in data.get("tools", []):
        tool_id = tool.get("id", "?")
        urls = {}
        for label in ("homepage", "source"):
            url = tool.get(label)
            if url and url not in urls.values():
                urls[label] = url
        for label, url in urls.items():
            verdict = check_url(url)
            checked += 1
            if verdict.startswith("warn"):
                warnings += 1
            elif not verdict.startswith("ok"):
                failed += 1
            print(f"{tool_id} {label}: {verdict} ({url})")

    print(f"\nChecked {checked} URL(s): "
          f"{checked - failed - warnings} ok, "
          f"{warnings} warning(s), {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
