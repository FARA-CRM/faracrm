"""Export Core order photos and receipts via Telegram's read-only file API."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from moroz_core_inventory import connect, read_order

MAX_SIZE = 20 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class TelegramFiles:
    def __init__(self, token, *, base="https://api.telegram.org"):
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
            raise ValueError("Invalid Telegram bot token format")
        self.base = base
        self.token = token
        self.opener = build_opener(NoRedirect())

    def read(self, file_id):
        try:
            request = Request(f"{self.base}/bot{self.token}/getFile",
                              data=urlencode({"file_id": file_id}).encode())
            with self.opener.open(request, timeout=30) as reply:
                metadata = json.loads(reply.read(65536))
            result = metadata["result"]
            file_path = result["file_path"]
            if (not metadata["ok"] or result.get("file_size", 0) > MAX_SIZE
                    or any(not item or item in (".", "..") for item in file_path.split("/"))):
                raise ValueError
            with self.opener.open(f"{self.base}/file/bot{self.token}/{quote(file_path, safe='/')}",
                                  timeout=60) as reply:
                data = reply.read(MAX_SIZE + 1)
        except (URLError, OSError, ValueError, KeyError, TypeError):
            raise ValueError("Telegram file unavailable for this bot") from None
        if not data or len(data) > MAX_SIZE:
            raise ValueError("Telegram file is empty or exceeds the export size limit")
        return data


def write_file(root, label, data, *, receipt=False):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        suffix = ".png"
    elif data.startswith(b"\xff\xd8\xff"):
        suffix = ".jpg"
    elif receipt and data.startswith(b"%PDF-"):
        suffix = ".pdf"
    else:
        raise ValueError("Unsupported Telegram attachment type")
    path = root / (label + suffix)
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file() or path.stat().st_size != len(data) or path.read_bytes() != data:
            raise ValueError("Existing export file differs")
        return path.name
    with NamedTemporaryFile(dir=root, delete=False) as pending:
        temporary = Path(pending.name)
        try:
            pending.write(data)
            pending.close()
            temporary.rename(path)  # On Windows, fails if another export already wrote this path.
        finally:
            temporary.unlink(missing_ok=True)
    return path.name


def export_order(db, telegram, source_id, root):
    if not re.fullmatch(r"[A-F0-9]{10}", source_id):
        raise ValueError("Invalid Core order ID")
    root = Path(root).resolve(strict=True)
    _, _, parts, _, proof, _ = read_order(db, source_id)
    scenes = []
    for position, part in enumerate(parts, 1):
        filenames = []
        for field, role in (("photo_file_id", "photo"), ("gift_file_id", "gift")):
            if field in part.keys() and part[field]:
                label = f"{source_id}-scene-{position}-{role}"
                filenames.append(write_file(root, label, telegram.read(part[field])))
        scenes.append({"material_files": filenames})
    result = {"parts": scenes}
    if proof and proof["proof_at"] and "proof_file_id" in proof.keys() and proof["proof_file_id"]:
        result["receipt_file"] = write_file(root, f"{source_id}-receipt",
                                            telegram.read(proof["proof_file_id"]), receipt=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("asset_directory", type=Path)
    parser.add_argument("orders", nargs="+")
    args = parser.parse_args()
    token = os.environ.get("MOROZ_CORE_TELEGRAM_TOKEN")
    if not token:
        parser.error("Set MOROZ_CORE_TELEGRAM_TOKEN to the bot that originally received these files")
    telegram = TelegramFiles(token)
    report = {}
    with closing(connect(args.snapshot)) as db:
        db.execute("BEGIN")
        for source_id in args.orders:
            try:
                report[source_id] = export_order(db, telegram, source_id, args.asset_directory)
            except ValueError as exc:
                report[source_id] = {"error": str(exc)}
    print(json.dumps(report, ensure_ascii=False))
    if any("error" in result for result in report.values()):
        raise SystemExit(1)
