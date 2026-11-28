#!/usr/bin/env python3
"""
Nightly maintenance for the Pi (run from raspi/, e.g. by cron at 03:30):

  1. Delete local camera images older than maintenance.images_keep_days (S3 keeps the archive)
  2. Back up the database: pg_dump inside the farm-db container, streamed straight to
     s3://<cloud.s3_bucket>/<maintenance.backup_prefix>farm_YYYYMMDD.dump  (nothing written to the SD card)
  3. Report free space and warn below 15 %

Usage:
    python -m terrarium.maintenance              # all steps
    python -m terrarium.maintenance --dry-run    # show what would be deleted, no backup
    python -m terrarium.maintenance --no-backup  # images + disk check only

crontab -e:
    30 3 * * * cd ~/IoT-hydroponic-farm/raspi && .venv/bin/python -m terrarium.maintenance >> logs/maintenance.log 2>&1

config.yaml (all optional):
    maintenance:
      images_keep_days: 2          # 5 s @ 800x600 ~= 0.8 GB/day
      backup_prefix: "backups/"
      db_container: farm-db

IAM permission needed (same user as the image uploads): s3:PutObject on <bucket>/backups/*
Tip: add an S3 lifecycle rule on backups/ to delete backups older than e.g. 30 days.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime

from . import config as C


def log(msg):
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def prune_images(folder, keep_days, dry_run=False):
    cutoff = time.time() - keep_days * 86400
    n = freed = 0
    if not os.path.isdir(folder):
        log(f"images: {folder} does not exist, skipped")
        return
    with os.scandir(folder) as it:
        for e in it:
            if not (e.is_file() and e.name.startswith("img_") and e.name.endswith(".jpg")):
                continue                     # never touch latest.jpg or other files
            st = e.stat()
            if st.st_mtime < cutoff:
                n += 1
                freed += st.st_size
                if not dry_run:
                    os.remove(e.path)
    verb = "would delete" if dry_run else "deleted"
    log(f"images: {verb} {n} files older than {keep_days} d ({freed / 1e6:.0f} MB)")


def backup_db(cfg, container, prefix):
    c = cfg.get("cloud") or {}
    bucket = c.get("s3_bucket")
    if not bucket:
        log("backup: cloud.s3_bucket not set, skipped")
        return False
    db = cfg.get("db") or {}
    key = f"{prefix}farm_{datetime.now():%Y%m%d}.dump"
    cmd = ["docker", "exec", container, "pg_dump", "-U", db.get("user", "farm"),
           "-d", db.get("dbname", "farm"), "-Fc", "-Z", "6"]
    try:
        import boto3
        s3 = boto3.client("s3", region_name=c.get("s3_region", "ap-southeast-1"))
    except Exception as e:
        log(f"backup: boto3/credentials problem ({e}), skipped")
        return False

    t0 = time.time()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        s3.upload_fileobj(proc.stdout, bucket, key)
    except Exception as e:
        proc.kill()
        log(f"backup: upload failed ({e})")
        return False
    err = proc.stderr.read().decode(errors="ignore").strip()
    rc = proc.wait()
    if rc != 0:
        log(f"backup: pg_dump failed (exit {rc}): {err[:300]}")
        try:
            s3.delete_object(Bucket=bucket, Key=key)   # don't leave a broken backup behind
        except Exception:
            pass
        return False
    size = s3.head_object(Bucket=bucket, Key=key)["ContentLength"]
    log(f"backup: s3://{bucket}/{key} ({size / 1e6:.1f} MB, {time.time() - t0:.0f} s)")
    return True


def disk_report(path="/"):
    u = shutil.disk_usage(path)
    free_pct = u.free * 100 / u.total
    msg = f"disk: {u.free / 1e9:.1f} GB free of {u.total / 1e9:.1f} GB ({free_pct:.0f} %)"
    log(msg + ("  <-- LOW, clean up or lower images_keep_days" if free_pct < 15 else ""))
    return free_pct


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-backup", action="store_true")
    args = ap.parse_args()

    cfg = C.load(args.config)
    m = cfg.get("maintenance") or {}
    prune_images(C.path(cfg, "raw"), float(m.get("images_keep_days", 2)), args.dry_run)
    ok = True
    if not (args.dry_run or args.no_backup):
        ok = backup_db(cfg, m.get("db_container", "farm-db"), m.get("backup_prefix", "backups/"))
    disk_report()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
