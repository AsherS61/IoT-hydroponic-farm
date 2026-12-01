"""Send a test alert to Discord to check the webhook (DISCORD_WEBHOOK_URL). Nothing is logged.

    python -m tools.notify_test
    python -m tools.notify_test --level warning --message "Tank 1 water LOW - refill needed"
    python -m tools.notify_test --hole 3 --image data/latest.jpg
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime, timezone

from terrarium import config as C
from terrarium.notify import DiscordNotifier


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="path to config.yaml")
    ap.add_argument("--level", default="info", choices=["info", "warning", "critical"])
    ap.add_argument("--message", default="Test alert from the hydroponic farm - Discord alerts work")
    ap.add_argument("--hole", type=int, help="hole number shown in the post")
    ap.add_argument("--image", help="image file to attach (e.g. data/latest.jpg)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    cfg = C.load(args.config)
    d = cfg.setdefault("notify", {}).setdefault("discord", {})
    d["enabled"] = True            # test even if config.yaml has it switched off
    d["min_level"] = "info"
    d["dedupe_s"] = 0
    env = d.get("webhook_env", "DISCORD_WEBHOOK_URL")
    if not os.environ.get(env):
        sys.exit(f"{env} is not set. Run:  export {env}='https://discord.com/api/webhooks/...'")

    n = DiscordNotifier.from_config(cfg)
    if n is None:
        sys.exit(f"{env} does not look like a URL")
    # send right here (not via the background queue) so the result can be printed
    payload, files = n._build(args.level, args.message, args.hole, args.image, datetime.now(timezone.utc))
    status, _ = n._post(payload, files)
    if status is not None and 200 <= status < 300:
        print(f"OK (HTTP {status}) - check the Discord channel")
    elif status is None:
        sys.exit("FAILED: cannot reach Discord (no internet / DNS?)")
    else:
        sys.exit(f"FAILED: HTTP {status} - wrong or deleted webhook URL?")


if __name__ == "__main__":
    main()
