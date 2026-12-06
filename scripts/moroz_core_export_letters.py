"""Prepare the FARA archive for one explicitly selected, approved Core family."""

import argparse
from base64 import b64encode
from contextlib import closing
import json
import os
from pathlib import Path

from moroz_core_export_telegram import TelegramFiles
from moroz_core_inventory import connect


def export_family(db, child_id, telegram=None):
    family = db.execute("""
        SELECT p.chat_id, p.parent_id, p.approved
        FROM parent_links p JOIN child_accounts c ON c.id = p.chat_id
        WHERE p.chat_id = ? AND p.approved > 0 AND p.parent_id > 0
            AND p.parent_id != p.chat_id
    """, (child_id,)).fetchone()
    if family is None:
        raise ValueError("No approved Core family for the selected child account")

    entries = []
    skipped = {}
    for row in db.execute("""
        SELECT message_id, stamp, direction, kind, body, file_id
        FROM messages WHERE chat_id = ? ORDER BY stamp, message_id
    """, (child_id,)):
        kind = row["kind"]
        if kind not in ("text", "system", "video_note") or (kind == "video_note" and not telegram):
            skipped[kind] = skipped.get(kind, 0) + 1
            continue
        entry = {
            "message_id": row["message_id"],
            "timestamp": row["stamp"],
            "direction": row["direction"],
            "kind": kind,
            "text": row["body"],
        }
        if kind == "video_note":
            if not row["file_id"]:
                raise ValueError("A video note has no Telegram file ID")
            content = telegram.read(row["file_id"])
            if content[4:8] != b"ftyp":
                raise ValueError("Telegram video note is not MP4")
            entry["file"] = b64encode(content).decode("ascii")
        entries.append(entry)

    return {
        "child_external_key": str(child_id),
        "parent_external_key": str(family["parent_id"]),
        "approval_reference": f"core:parent-links:{child_id}:{family['approved']}",
        "batches": [{"entries": entries[i:i + 50]} for i in range(0, len(entries), 50)],
        "skipped_by_kind": skipped,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("child_id", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--video-notes", action="store_true")
    args = parser.parse_args()
    try:
        telegram = TelegramFiles(os.environ["CORE_CHILD_TELEGRAM_BOT_TOKEN"]) if args.video_notes else None
        with closing(connect(args.snapshot)) as db:
            db.execute("BEGIN")
            archive = export_family(db, args.child_id, telegram)
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(archive, output, ensure_ascii=False)
    except (ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Prepared {sum(len(batch['entries']) for batch in archive['batches'])} archive entries.")
