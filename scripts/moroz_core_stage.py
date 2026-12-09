"""Stage one explicitly matched Core order with local files on FARA 8951."""

import argparse
from contextlib import closing
from copy import deepcopy
from hashlib import sha1
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from moroz_core_inventory import compile_snapshot, connect, read_order

BASE = "http://127.0.0.1:8951/api"
CHUNK_SIZE = 1024 * 1024
MEDIA = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".pdf": "application/pdf", ".mp4": "video/mp4",
}


class Fara:
    def __init__(self, token):
        self.token = token

    def post(self, path, body):
        return self.call(path, body)

    def call(self, path, body, *, method=None, extra_headers=None):
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        headers.update(extra_headers or {})
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        with urlopen(Request(BASE + path, data=data, headers=headers, method=method), timeout=30) as reply:
            return json.load(reply)


def file_info(root, relative, role):
    path = (root / relative).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"{role}: expected a file within the asset directory")
    mime = MEDIA.get(path.suffix.lower())
    allowed = ("video/mp4",) if role.endswith("result") or role == "circle" else (
        ("application/pdf", "image/png", "image/jpeg") if role == "receipt"
        else ("image/png", "image/jpeg")
    )
    if mime not in allowed:
        raise ValueError(f"{role}: unsupported file type")
    with path.open("rb") as stream:
        checksum = sha1()
        while chunk := stream.read(CHUNK_SIZE):
            checksum.update(chunk)
        size = stream.tell()
    if not size:
        raise ValueError(f"{role}: empty file")
    return path, mime, size, checksum.hexdigest()


def asset(api, sale_id, name, info, *, upload):
    path, mime, size, checksum = info
    payload = {"name": name, "mimetype": mime, "size": size}
    scope = {"res_model": "sales", "res_id": sale_id, "public": False, "folder": False}
    found = api.post("/auto/attachments/search", {
        "fields": ["id", "checksum", "size", "mimetype"],
        "filter": [[key, "=", value] for key, value in {**scope, "name": name}.items()], "limit": 2,
    })["data"]
    if found:
        if len(found) != 1 or any(found[0][key] != value for key, value in (
            ("checksum", checksum), ("size", size), ("mimetype", mime),
        )):
            raise ValueError("Existing import attachment does not match local file")
        return found[0]["id"]
    if not upload:
        return None

    with path.open("rb") as stream:
        slot = api.post("/attachments/uploads", payload)["id"]
        offset = 0
        actual = sha1()
        while data := stream.read(CHUNK_SIZE):
            actual.update(data)
            reply = api.call(f"/attachments/uploads/{slot}", data, method="PATCH", extra_headers={
                "Content-Type": "application/octet-stream", "Upload-Offset": str(offset),
            })
            offset += len(data)
            if reply["offset"] != offset:
                raise ValueError("FARA upload offset did not match")
        if offset != size or actual.hexdigest() != checksum:
            raise ValueError("File changed during upload")
    return api.post("/auto/attachments", {**payload, **scope, "upload_id": slot})["id"]


def destination_sale(api, db, source_id, mapping):
    lead_id = mapping.get("lead_id")
    sale_id = mapping.get("sale_id")
    restore_route = mapping.get("restore_telegram_route") is True
    restore_max = mapping.get("restore_max_route") is True
    if sum((bool(lead_id), bool(sale_id), restore_route, restore_max)) != 1:
        raise ValueError("Specify one of lead_id, sale_id, restore_telegram_route and restore_max_route")
    snapshot = compile_snapshot(db, source_id, {**mapping, "sale_id": sale_id})
    if sale_id:
        return sale_id
    parts = mapping.get("parts", [])
    if any("price" not in part for part in parts):
        raise ValueError("Supply the Core line price for each scene when preparing a sale")
    if restore_route or restore_max:
        order, *_ = read_order(db, source_id)
        parents = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='max_accounts'").fetchone()
        max_account = db.execute("SELECT external_id FROM max_accounts WHERE parent_id=?",
                                 (order["parent_id"],)).fetchone() if parents else None
        route_body = {"channel_id": snapshot["channel_id"], "external_chat_key": snapshot["external_chat_key"]}
        if restore_max:
            if not max_account or str(max_account[0]) != mapping.get("external_user_key"):
                raise ValueError("MAX user key must match the Core account")
            route_body["external_user_key"] = str(max_account[0])
            route_path = "restore-max-route"
        else:
            if max_account or str(order["parent_id"]) != snapshot["external_chat_key"]:
                raise ValueError("Telegram chat key must match the Core Telegram account")
            route_path = "restore-telegram-route"
        lead_id = api.post(f"/moroz-orders/migration/{route_path}", route_body)["lead_id"]
    result = api.post("/moroz-orders/migration/prepare-sale", {
        "source_id": source_id, "lead_id": lead_id, "channel_id": snapshot["channel_id"],
        "external_chat_key": snapshot["external_chat_key"], "total": snapshot["total"],
        "parts": [{"story_id": part["story_id"], "price": part["price"]} for part in parts],
    })
    return result["sale_id"]


def stage(api, db, source_id, mapping, root):
    root = Path(root).resolve(strict=True)
    mapping = deepcopy(mapping)
    jobs = []
    for field, role in (("receipt", "receipt"), ("final", "final-result"), ("circle", "circle")):
        if relative := mapping.pop(field + "_file", None):
            if mapping.get(field + "_id"):
                raise ValueError(f"Specify either a file or an attachment ID for {field}")
            jobs.append((mapping, field + "_id", role, file_info(root, relative, role)))
    for index, part in enumerate(mapping.get("parts", []), 1):
        for number, relative in enumerate(part.pop("material_files", []), 1):
            role = f"scene-{index}-material-{number}"
            jobs.append((part, "material_ids", role, file_info(root, relative, role)))
        if relative := part.pop("result_file", None):
            if part.get("result_id"):
                raise ValueError("Specify either a scene result file or an attachment ID")
            role = f"scene-{index}-result"
            jobs.append((part, "result_id", role, file_info(root, relative, role)))

    mapping["sale_id"] = destination_sale(api, db, source_id, mapping)
    remaining = []
    for target, field, role, info in jobs:
        path, _, _, checksum = info
        name = f"core-{source_id}-{role}-{checksum}{path.suffix.lower()}"
        attachment = asset(api, mapping["sale_id"], name, info, upload=False)
        if attachment is None:
            remaining.append((target, field, name, info))
        elif field == "material_ids":
            target.setdefault(field, []).append(attachment)
        else:
            target[field] = attachment

    for part in mapping.get("parts", []):
        if "material_ids" in part:
            part["material_ids"].sort()
    payload = compile_snapshot(db, source_id, mapping)
    preview = api.post("/moroz-orders/migration/preview", payload)
    if preview["order_id"] is not None:
        if remaining:
            raise ValueError("Staged order is missing a requested attachment")
        return preview
    for target, field, name, info in remaining:
        attachment = asset(api, mapping["sale_id"], name, info, upload=True)
        if field == "material_ids":
            target.setdefault(field, []).append(attachment)
        else:
            target[field] = attachment
    for part in mapping.get("parts", []):
        if "material_ids" in part:
            part["material_ids"].sort()
    payload = compile_snapshot(db, source_id, mapping)
    return api.post("/moroz-orders/migration/stage", payload)


def stage_batch(api, db, mappings, root):
    if not isinstance(mappings, dict) or not mappings:
        raise ValueError("Expected a mapping keyed by Core order ID")

    results = {}
    for source_id, mapping in mappings.items():
        try:
            if not isinstance(mapping, dict):
                raise ValueError("Expected an order mapping")
            results[source_id] = {"result": stage(api, db, source_id, mapping, root)}
        except HTTPError as exc:
            if exc.code not in (404, 409, 422):
                raise
            with exc:
                try:
                    detail = json.load(exc).get("detail")
                except ValueError:
                    detail = None
            if isinstance(detail, dict) and detail.get("code") == "MOROZ_MIGRATION_ASSETS_REQUIRED":
                results[source_id] = {"error": detail["code"], "missing": detail["missing"]}
            else:
                results[source_id] = {"error": detail if isinstance(detail, str) else f"HTTP {exc.code}"}
        except FileNotFoundError:
            results[source_id] = {"error": "Source file is missing"}
        except (ValueError, KeyError) as exc:
            results[source_id] = {"error": str(exc)}
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("source_id", help="Core order ID, or batch for mappings keyed by order ID")
    parser.add_argument("mapping", type=Path)
    parser.add_argument("asset_directory", type=Path)
    args = parser.parse_args()
    token = os.environ.get("MOROZ_MIGRATION_TOKEN")
    if not token:
        parser.error("Set MOROZ_MIGRATION_TOKEN to the FARA 8951 administrator token")
    with closing(connect(args.snapshot)) as db:
        db.execute("BEGIN")
        api = Fara(token)
        mapping = json.loads(args.mapping.read_text(encoding="utf-8"))
        if args.source_id == "batch":
            result = stage_batch(api, db, mapping, args.asset_directory)
        else:
            result = stage(api, db, args.source_id, mapping, args.asset_directory)
    print(json.dumps(result, ensure_ascii=False))
    if args.source_id == "batch" and any("error" in entry for entry in result.values()):
        raise SystemExit(1)
