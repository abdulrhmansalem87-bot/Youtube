"""Dated backups of the publishing table, and a one-command restore.

    python uploader/schedule_backup.py backup             # write today's dated copy
    python uploader/schedule_backup.py list               # what copies exist
    python uploader/schedule_backup.py restore 2026-12-07 # put that copy back

A backup is a byte copy of uploader/schedule_table.json: every channel, video,
title, state and publish_at it holds. Nothing here talks to YouTube and nothing
here deletes anything; restore only overwrites the table with an older copy.
"""
import json
import os
import shutil
import sys
from datetime import datetime, timezone

TABLE = "uploader/schedule_table.json"
BACKUPS = "uploader/backups"


def rows_of(path):
    data = json.load(open(path, encoding="utf-8"))
    return data["videos"] if isinstance(data, dict) else data


def backup():
    os.makedirs(BACKUPS, exist_ok=True)
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    dest = os.path.join(BACKUPS, "schedule_table_%s.json" % day)
    shutil.copyfile(TABLE, dest)
    print("backup: %s (%d rows)" % (dest, len(rows_of(dest))))
    return dest


def list_backups():
    if not os.path.isdir(BACKUPS):
        print("no backups yet")
        return
    names = sorted(n for n in os.listdir(BACKUPS) if n.startswith("schedule_table_"))
    for n in names:
        print("%s  %d rows" % (n, len(rows_of(os.path.join(BACKUPS, n)))))
    if not names:
        print("no backups yet")


def restore(day):
    src = os.path.join(BACKUPS, "schedule_table_%s.json" % day)
    if not os.path.exists(src):
        sys.exit("no backup for %s (run list)" % day)
    shutil.copyfile(TABLE, TABLE + ".before-restore")
    shutil.copyfile(src, TABLE)
    print("restored %s over %s (%d rows); previous table kept as %s.before-restore"
          % (src, TABLE, len(rows_of(TABLE)), TABLE))


def main():
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "backup").lower()
    if cmd == "backup":
        backup()
    elif cmd == "list":
        list_backups()
    elif cmd == "restore":
        if len(sys.argv) < 3:
            sys.exit("restore needs a date, e.g. restore 2026-12-07")
        restore(sys.argv[2])
    else:
        sys.exit("unknown command %s (use backup, list or restore)" % cmd)


if __name__ == "__main__":
    main()
