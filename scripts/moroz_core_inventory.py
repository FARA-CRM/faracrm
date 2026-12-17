"""Read-only inventory and explicit mapping of Moroz Core orders for FARA.

No file blobs, message bodies, names, or provider credentials are extracted.
The default CLI reports aggregate readiness; compile() is used by rehearsal
and by a separately authorized importer with a pre-matched sale and assets.
"""

import argparse
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path

STORY_PRICES = {"gift-under-tree": 400, "night-visit": 700}
BUNDLE_TOTAL = 1000
RUNNING = {"queued", "submitting", "running", "preparing", "processing", "generating", "building", "uncertain"}
CREATIVE = {"frame_choice", "replica", "name", "review", "voice_choice", "voice_edit"}
WAITING = {"story", "photo", "gift_photo", "payment"}


def connect(source):
    connection = sqlite3.connect(Path(source).resolve(strict=True).as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def tables(connection):
    return {entry[0] for entry in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def side(connection, available, table, column, value):
    if table not in available:
        return None
    return connection.execute(f"SELECT * FROM {table} WHERE {column}=?", (value,)).fetchone()


def read_order(connection, source_id):
    available = tables(connection)
    order = connection.execute("SELECT * FROM video_orders WHERE id=?", (source_id,)).fetchone()
    if not order or order["stage"] == "cancelled" or order["bundle_root"] not in (None, source_id):
        raise ValueError("Source must be a non-cancelled order or its bundle root")
    bundle = order["bundle_root"] == source_id
    children = connection.execute(
        "SELECT * FROM video_orders WHERE bundle_root=? AND id<>? ORDER BY created, id",
        (source_id, source_id),
    ).fetchall() if bundle else []
    if len(children) > 1 or any(part["parent_id"] != order["parent_id"] for part in children):
        raise ValueError("Ambiguous bundle source")
    parts = [order, *children]
    render = [side(connection, available, "video_order_renders", "order_id", part["id"]) for part in parts]
    proof = side(connection, available, "video_order_payments", "order_id", source_id)
    film = side(connection, available, "video_bundle_films", "bundle_id", source_id) if bundle else None
    return order, bundle, parts, render, proof, film


def summarize(connection, source_id):
    order, bundle, parts, renders, proof, film = read_order(connection, source_id)
    current = parts[-1]
    result = film if bundle else renders[0]
    accepted = bool(result and result["state"] == "ready")
    sent = bool(accepted and result["delivery"] == "sent")
    uncertain = bool(result and result["delivery"] in ("sending", "failed", "uncertain"))
    circle = renders[0]["circle_delivery"] if not bundle and renders[0] else None
    if circle not in ("sent", "sending", "failed", "uncertain"):
        circle = "idle"
    elif circle != "sent":
        circle = "uncertain"
    blockers = []
    statuses = [item["state"] for item in [*renders, film] if item]
    if set(statuses) & RUNNING or current["stage"] in ("frame_wait", "voice_wait"):
        blockers.append("provider_inflight")
    if current["stage"] in CREATIVE:
        blockers.append("legacy_creative_pending")
    due = BUNDLE_TOTAL if bundle else STORY_PRICES.get(order["story_id"], 0)
    if order["story_id"] and not due:
        raise ValueError("Unknown legacy price")
    paid = order["paid_amount"] if order["paid_at"] is not None else 0
    if order["paid_at"] is not None and paid != due:
        blockers.append("payment_unreconciled")
    state = (
        "delivered" if sent else "ready" if accepted else
        "production" if order["paid_at"] is not None else
        "payment" if current["stage"] == "payment" else
        "story" if current["stage"] == "story" and not bundle else "materials"
    )
    return {
        "source_id": source_id, "state": state, "total": due, "paid": paid,
        "qr_sent": bool(proof and proof["instructions_at"]),
        "receipt_expected": bool(proof and proof["proof_at"] and state == "payment"),
        "delivery": "sent" if sent else "uncertain" if uncertain else "idle",
        "circle_delivery": circle,
        "bundle": bundle, "blockers": blockers,
        "parts": [{
            "story": part["story_id"], "materials_ready": part["stage"] not in ("story", "photo", "gift_photo"),
            "has_result": bool(render and render["state"] == "ready"),
        } for part, render in zip(parts, renders)],
    }


def compile_snapshot(connection, source_id, mapping):
    """IDs in mapping name existing FARA records, never paths or file bodies."""
    info = summarize(connection, source_id)
    reconciliation = mapping.get("payment_reconciliation")
    if mapping.get("archive_unreconciled") is True:
        if (reconciliation is not None or info["state"] != "delivered" or info["paid"] is not None
                or "payment_unreconciled" not in info["blockers"]):
            raise ValueError("Unreconciled archive requires a delivered order with an unknown paid amount")
        info["paid"] = 0
    elif "payment_unreconciled" in info["blockers"]:
        if not isinstance(reconciliation, dict):
            raise ValueError("Resolve legacy payment evidence before staging this snapshot")
        reference = reconciliation.get("reference")
        if not isinstance(reference, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}", reference):
            raise ValueError("Use a stable payment evidence identifier")
        try:
            verified_amount = Decimal(str(reconciliation.get("amount")))
        except InvalidOperation as exc:
            raise ValueError("Payment evidence must include a numeric amount") from exc
        if not verified_amount.is_finite() or verified_amount != info["total"] or info["total"] <= 0:
            raise ValueError("Payment evidence amount must match the order total")
        info["paid"] = info["total"]
        info["payment_evidence"] = reference
        info["blockers"].remove("payment_unreconciled")
    elif reconciliation is not None:
        raise ValueError("Payment reconciliation requires a conflicting legacy payment")
    old_parts = info.pop("parts")
    bundle = info.pop("bundle")
    parts = mapping.get("parts", [])
    if info["state"] == "story":
        old_parts = []
    expected = 2 if bundle else len(old_parts)
    if len(parts) != expected or bundle != bool(mapping.get("bundle_id")):
        raise ValueError("FARA scene mapping does not match the legacy snapshot")
    if not bundle and len(old_parts) > 1:
        raise ValueError("Unexpected legacy scene count")
    result = []
    for position, part in enumerate(parts):
        old = old_parts[position] if position < len(old_parts) else {}
        if old.get("story") and old["story"] != part["legacy_story"]:
            raise ValueError("FARA story mapping does not match the legacy scene")
        if part.get("result_id") and (not bundle or not old.get("has_result")):
            raise ValueError("Target scene result has no confirmed source")
        result.append({
            "story_id": part["story_id"], "material_ids": part.get("material_ids", []),
            "materials_ready": bool(old.get("materials_ready")),
            "result_id": part.get("result_id"),
        })
    return {
        **info, "sale_id": mapping["sale_id"], "channel_id": mapping["channel_id"],
        "external_chat_key": mapping["external_chat_key"], "bundle_id": mapping.get("bundle_id"),
        "parts": result, "receipt_id": mapping.get("receipt_id"),
        "final_id": mapping.get("final_id"), "circle_id": mapping.get("circle_id"),
    }


def local_video(folder, source_id, suffix):
    if not re.fullmatch(r"[A-F0-9]{10}", source_id):
        raise ValueError("Invalid Core order ID for local media")
    path = (folder / (source_id + suffix)).resolve()
    if not path.is_relative_to(folder) or not path.is_file() or path.stat().st_size == 0:
        return None
    return path


def asset_readiness(connection, source_id, folder):
    """Report where to acquire each attachment without disclosing paths or file IDs."""
    _, bundle, parts, renders, proof, film = read_order(connection, source_id)
    for part, render in zip(parts, renders):
        for field in ("photo_file_id", "gift_file_id"):
            if field in part.keys() and part[field]:
                yield "material_from_messenger"
        if render and render["state"] == "ready":
            if folder is not None:
                yield "render_local" if local_video(folder, part["id"], ".mp4") else "render_missing"
        if not bundle and render and render["circle_delivery"] == "sent" and folder is not None:
            yield "circle_local" if local_video(folder, part["id"], ".circle.mp4") else "circle_missing"
    if bundle and film and film["state"] == "ready" and folder is not None:
        yield "bundle_local" if local_video(folder, source_id, ".bundle.mp4") else "bundle_missing"
    if proof and proof["proof_at"]:
        if "proof_file_id" in proof.keys() and proof["proof_file_id"]:
            yield "receipt_from_messenger"
        else:
            yield "receipt_manual_review"


def order_roots(db):
    return db.execute("""
        SELECT id FROM video_orders
        WHERE (bundle_root IS NULL OR bundle_root=id) AND stage<>'cancelled'
    """)


def sale_coverage(db, origins):
    legacy_keys = Counter()
    for origin in origins:
        if match := re.fullmatch(r"moroz:[^:]+:order:([A-F0-9]{10})", origin.strip()):
            legacy_keys[match[1]] += 1
    counts = dict(exact=0, ambiguous=0, missing=0)
    for (source_id,) in order_roots(db):
        matches = legacy_keys[source_id]
        status = "missing" if matches == 0 else "exact" if matches == 1 else "ambiguous"
        counts[status] += 1
    return counts


def inventory(source, render_dir=None, sale_origins=None):
    states = Counter()
    reasons = Counter()
    assets = Counter()
    folder = Path(render_dir).resolve(strict=True) if render_dir is not None else None
    if folder is not None and not folder.is_dir():
        raise ValueError('Render directory must be a directory')
    with closing(connect(source)) as db:
        db.execute("BEGIN")
        for (root,) in order_roots(db):
            try:
                entry = summarize(db, root)
                found = list(asset_readiness(db, root, folder))
            except ValueError:
                reasons["unclassified_source"] += 1
                continue
            states[entry["state"]] += 1
            assets.update(found)
            reasons.update(entry["blockers"])
            if entry["receipt_expected"]:
                reasons["receipt_transfer_required"] += 1
            if entry["state"] in ("ready", "delivered"):
                reasons["result_transfer_required"] += 1
        coverage = sale_coverage(db, sale_origins) if sale_origins is not None else None
    report = {"states": dict(sorted(states.items())), "checks": dict(sorted(reasons.items())),
              "assets": dict(sorted(assets.items()))}
    if coverage is not None:
        report["sale_origin_coverage"] = coverage
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--render-dir", type=Path)
    parser.add_argument("--sale-origins", type=argparse.FileType("r", encoding="utf-8"),
                        help="Read one FARA sale origin per line, or use - for stdin")
    args = parser.parse_args()
    print(json.dumps(inventory(args.source, args.render_dir, args.sale_origins), ensure_ascii=False))
