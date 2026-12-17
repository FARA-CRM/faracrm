"""Run a synthetic Core cutover rehearsal only against loopback FARA 8951."""

import sqlite3
import sys
import time
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from moroz_core_export_telegram import TelegramFiles, export_order
from moroz_core_inventory import compile_snapshot, connect, inventory
from moroz_core_stage import stage, stage_batch
from smoke_moroz_chat_intake import Stand, expect_error, max_bot, qr_sample, telegram

VIDEO = Path(__file__).resolve().parents[1] / "fixtures" / "video-rehearsal.mp4"


def fixture(path, legacy_ids):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(f"""
        CREATE TABLE video_orders (
            id TEXT PRIMARY KEY, parent_id INTEGER, stage TEXT, story_id TEXT,
            paid_at INTEGER, paid_amount INTEGER, bundle_root TEXT, created INTEGER
        );
        CREATE TABLE video_order_renders (
            order_id TEXT PRIMARY KEY, state TEXT, delivery TEXT, circle_delivery TEXT
        );
        CREATE TABLE video_order_payments (order_id TEXT PRIMARY KEY, instructions_at INTEGER, proof_at INTEGER);
        CREATE TABLE video_bundle_films (bundle_id TEXT PRIMARY KEY, state TEXT, delivery TEXT);
        INSERT INTO video_orders VALUES
          ('{legacy_ids[0]}',101,'payment','night-visit',NULL,NULL,NULL,1000),
          ('{legacy_ids[1]}',102,'render','night-visit',1001,700,NULL,1000),
          ('{legacy_ids[2]}',103,'confirmed','gift-under-tree',1001,1000,'{legacy_ids[2]}',1000),
          ('{legacy_ids[3]}',104,'confirmed','night-visit',1001,NULL,NULL,1000),
          ('{legacy_ids[4]}',104,'story',NULL,NULL,NULL,NULL,1002);
        INSERT INTO video_order_renders VALUES
          ('{legacy_ids[1]}','running','pending','none'),
          ('{legacy_ids[2]}','ready','bundle','none'),
          ('{legacy_ids[3]}','ready','sent','sent');
        ALTER TABLE video_orders ADD COLUMN photo_file_id TEXT;
        UPDATE video_orders SET photo_file_id='fixture-photo' WHERE id='{legacy_ids[0]}';
        ALTER TABLE video_order_payments ADD COLUMN proof_file_id TEXT;
        INSERT INTO video_order_payments VALUES ('{legacy_ids[0]}',1001,1002,'fixture-proof');
        """)


@contextmanager
def file_api():
    seen = []

    class Files(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/bot123:fixture/getFile"
            form = self.rfile.read(int(self.headers["Content-Length"])).decode()
            seen.append(form)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true,"result":{"file_path":"photos/sample.png"}}')

        def do_GET(self):
            assert self.path == "/file/bot123:fixture/photos/sample.png"
            self.send_response(200)
            self.end_headers()
            self.wfile.write(qr_sample())

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Files) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            yield TelegramFiles("123:fixture", base=f"http://127.0.0.1:{server.server_port}"), seen
        finally:
            server.shutdown()
            worker.join()


def upload(stand, sale_id, name, mime, content):
    payload = {"name": name, "mimetype": mime, "size": len(content)}
    slot = stand.post("/attachments/uploads", payload)
    result = stand.call(f"/attachments/uploads/{slot['id']}", content, method="PATCH", extra_headers={
        "Content-Type": "application/octet-stream", "Upload-Offset": "0",
    })
    assert result["offset"] == len(content)
    return stand.create("attachments", {
        **payload, "res_model": "sales", "res_id": sale_id, "upload_id": slot["id"], "public": False, "folder": False,
    })


def catalog(stand, suffix):
    unit, = stand.post("/auto/uom/search", {"fields": ["id"], "limit": 1})["data"]
    result = {}
    for key, price in (("gift-under-tree", 400), ("night-visit", 700)):
        product = stand.create("products", {"name": f"Fixture {key} {suffix}", "type": "service",
                               "list_price": price, "uom_id": unit["id"]})
        story = stand.create("moroz_story", {"name": key, "code": f"{key}-{suffix}",
                             "product_id": product, "description": "Синтетический сюжет переноса."})
        result[key] = {"product": product, "story": story, "unit": unit["id"], "price": price}
    bundle = stand.create("moroz_bundle", {
        "name": f"Fixture package {suffix}", "code": f"package-{suffix}", "first_story_id": result["gift-under-tree"]["story"],
        "second_story_id": result["night-visit"]["story"], "first_price": 400, "second_price": 600,
    })
    return result, bundle


def make_sale(stand, kind, event, suffix, catalog_rows, *, source_id=None, lead_only=False, connector_only=False):
    contact, = stand.search("contact_type", ["id"], name=kind)
    hook = uuid4().hex
    account = 15000000 + 2 * int(suffix, 16) + (kind == "max_bot")
    connector = stand.create("chat_connector", {
        "name": f"Migration fixture {kind} {suffix}", "type": kind, "category": "messenger",
        "active": True, "notify": False, "lead_generation": True, "lead_type": "lead",
        "contact_type_id": contact["id"], "connector_url": "http://moroz-native-provider-fixture:8760",
        "access_token": "fixture", "webhook_hash": hook, "external_account_id": "90001" if kind == "telegram" else "90002",
    })
    channel = stand.create("moroz_channel", {"name": f"Migration fixture {suffix}", "connector_id": connector, "active": True})
    stamp = int(time.time())
    webhook = f"/chat/webhook/{hook}/{connector}"
    if connector_only:
        return channel, account, webhook, stamp
    assert stand.post(webhook, event(1, account, stamp, "Синтетическое обращение"))["ok"]
    lead, = stand.search("leads", ["id"], connector_id=connector)
    if lead_only:
        return lead["id"], channel, account
    if source_id:
        url = "/moroz-orders/migration/prepare-sale"
        body = {"source_id": source_id, "lead_id": lead["id"], "channel_id": channel,
                "external_chat_key": str(account), "total": sum(row["price"] for row in catalog_rows),
                "parts": [{"story_id": row["story"], "price": row["price"]} for row in catalog_rows]}
        expect_error(409, lambda: stand.post(url, {**body, "external_chat_key": str(account + 1000000000)}))
        sale = stand.post(url, body)["sale_id"]
        assert stand.post(url, body)["sale_id"] == sale
        assert stand.search("sales", ["id"], lead_id=lead["id"]) == [{"id": sale}]
        chat = stand.call(f"/records/sales/{sale}/partner_chat")["chat_id"]
        return sale, channel, account, chat, webhook, stamp
    sale = stand.post(f"/leads/{lead['id']}/create_sale", {})["sale_id"]
    for row in catalog_rows:
        stand.create("sale_line", {
            "sale_id": sale, "product_id": row["product"], "product_uom_id": row["unit"],
            "product_uom_qty": 1, "price_unit": row["price"],
        })
    chat = stand.call(f"/records/sales/{sale}/partner_chat")["chat_id"]
    return sale, channel, account, chat, webhook, stamp


def verified_stage(stand, payload, expected_blockers):
    sale = payload["sale_id"]
    preview = stand.post("/moroz-orders/migration/preview", payload)
    assert preview["order_id"] is None and preview["blockers"] == sorted(expected_blockers), preview
    expect_error(404, lambda: stand.call(f"/moroz-orders/by-sale/{sale}"))
    staged = stand.post("/moroz-orders/migration/stage", payload)
    assert staged["order_id"] and staged["hold"] and staged["blockers"] == sorted(expected_blockers), staged
    assert stand.post("/moroz-orders/migration/stage", payload) == staged
    expect_error(409, lambda: stand.post("/moroz-orders/migration/stage", {**payload, "receipt_expected": True}
                                      if not payload["receipt_expected"] else {**payload, "receipt_expected": False}))
    return staged


def main():
    stand = Stand()
    suffix = uuid4().hex[:6]
    legacy_ids = [uuid4().hex[:10].upper() for _ in range(5)]
    catalog_rows, bundle_id = catalog(stand, suffix)
    night, gift = catalog_rows["night-visit"], catalog_rows["gift-under-tree"]
    channel, account, webhook, stamp = make_sale(
        stand, "telegram", telegram, uuid4().hex[:6], [], connector_only=True,
    )
    route_body = {"channel_id": channel, "external_chat_key": str(account)}
    url = "/moroz-orders/migration/restore-telegram-route"
    route = stand.post(url, route_body)
    assert stand.post(url, route_body) == route
    assert stand.call(f"/chats/{route['chat_id']}/messages")["data"] == []
    assert stand.post(webhook, telegram(1, account, stamp, "Первое синтетическое обращение"))["ok"]
    assert stand.post(url, route_body) == route
    assert len(stand.call(f"/chats/{route['chat_id']}/messages")["data"]) == 1
    print("Restored Telegram route without a message, then received the first webhook in the same chat")
    channel, account, webhook, stamp = make_sale(
        stand, "max_bot", max_bot, uuid4().hex[:6], [], connector_only=True,
    )
    dialog = account + 1000000000
    body = {"channel_id": channel, "external_chat_key": str(dialog), "external_user_key": str(account)}
    url = "/moroz-orders/migration/restore-max-route"
    route = stand.post(url, body)
    assert stand.post(url, body) == route
    assert stand.call(f"/chats/{route['chat_id']}/messages")["data"] == []
    update = max_bot(1, account, stamp, "Синтетическое обращение MAX")
    update["message"]["recipient"]["chat_id"] = dialog
    assert stand.post(webhook, update)["ok"]
    assert stand.post(url, body) == route
    assert len(stand.call(f"/chats/{route['chat_id']}/messages")["data"]) == 1
    print("Restored MAX route with distinct chat and user keys")
    with TemporaryDirectory(prefix="moroz-migration-") as directory:
        path = Path(directory) / "core-fixture.sqlite3"
        fixture(path, legacy_ids)
        assert inventory(path)["states"] == {"delivered": 1, "payment": 1, "production": 2, "story": 1}
        render_dir = path.parent / "renders"
        render_dir.mkdir()
        (render_dir / f"{legacy_ids[3]}.mp4").write_bytes(VIDEO.read_bytes())
        (render_dir / f"{legacy_ids[3]}.circle.mp4").touch()
        assert inventory(path, render_dir)["assets"] == {
            "circle_missing": 1, "material_from_messenger": 1, "receipt_from_messenger": 1,
            "render_local": 1, "render_missing": 1,
        }
        origins = [f"moroz:{namespace}:order:{legacy_ids[index]}"
                   for namespace, index in (("pilot", 0), ("pilot", 1), ("handoff", 1))]
        assert inventory(path, sale_origins=origins)["sale_origin_coverage"] == {
            "exact": 1, "ambiguous": 1, "missing": 3,
        }
        with closing(connect(path)) as db:
            sale, channel, account, chat, _, _ = make_sale(stand, "telegram", telegram, suffix, [night], source_id=legacy_ids[0])
            with file_api() as (telegram_files, seen):
                exported = export_order(db, telegram_files, legacy_ids[0], render_dir)
                assert export_order(db, telegram_files, legacy_ids[0], render_dir) == exported
                assert seen == ["file_id=fixture-photo", "file_id=fixture-proof"] * 2
            photo_path = render_dir / exported["parts"][0]["material_files"][0]
            proof_path = render_dir / exported["receipt_file"]
            photo = upload(stand, sale, photo_path.name, "image/png", photo_path.read_bytes())
            proof = upload(stand, sale, proof_path.name, "image/png", proof_path.read_bytes())
            payload = compile_snapshot(db, legacy_ids[0], {
                "sale_id": sale, "channel_id": channel, "external_chat_key": str(account), "receipt_id": proof,
                "parts": [{"legacy_story": "night-visit", "story_id": night["story"], "material_ids": [photo]}],
            })
            expect_error(409, lambda: stand.post("/moroz-orders/migration/preview", {**payload, "total": 701}))
            expect_error(409, lambda: stand.post("/moroz-orders/migration/preview", {**payload, "external_chat_key": "missing"}))
            before = len(stand.call(f"/chats/{chat}/messages")["data"])
            without_receipt = {**payload, "receipt_id": None}
            preview = stand.post("/moroz-orders/migration/preview", without_receipt)
            assert preview["order_id"] is None and preview["blockers"] == ["receipt_missing"]
            expect_error(409, lambda: stand.post("/moroz-orders/migration/stage", without_receipt))
            expect_error(404, lambda: stand.call(f"/moroz-orders/by-sale/{sale}"))
            stale = {**payload, "receipt_id": None, "receipt_expected": False, "qr_sent": False}
            verified_stage(stand, stale, [])
            refresh = f"/moroz-orders/migration/by-sale/{sale}/refresh-payment"
            evidence = {"source_id": legacy_ids[0], "amount": 700, "receipt_id": proof}
            expect_error(409, lambda: stand.post(refresh, {**evidence, "amount": 701}))
            fresh = stand.post(refresh, evidence)
            assert fresh["state"] == "payment" and fresh["qr_state"] == "sent" and fresh["receipt_id"] == proof
            assert stand.post(refresh, evidence) == fresh
            command = f"/moroz-orders/by-sale/{sale}/commands"
            proof_confirmation = {"type": "confirm_payment", "amount": 700, "reference": "fixture-cutover-" + suffix}
            expect_error(409, lambda: stand.post(command, proof_confirmation))
            release = f"/moroz-orders/migration/by-sale/{sale}/release"
            assert stand.post(release, {"cutover_reference": "isolated rehearsal"})["hold"] is False
            assert stand.post(command, proof_confirmation)["state"] == "paid"
            assert len(stand.call(f"/chats/{chat}/messages")["data"]) == before
            print(f"Unpaid with existing receipt: sale {sale}, resumed and confirmed once with no resend")

            sale, channel, account, _, _, _ = make_sale(stand, "max_bot", max_bot, suffix, [night])
            photo = upload(stand, sale, "legacy-photo.png", "image/png", qr_sample())
            payload = compile_snapshot(db, legacy_ids[1], {
                "sale_id": sale, "channel_id": channel, "external_chat_key": str(account),
                "parts": [{"legacy_story": "night-visit", "story_id": night["story"], "material_ids": [photo]}],
            })
            verified_stage(stand, payload, ["provider_inflight"])
            assert stand.call(f"/moroz-orders/by-sale/{sale}")["migration_blockers"] == ["provider_inflight"]
            paid, = stand.search("sales", ["amount_paid"], id=sale)
            assert float(paid["amount_paid"]) == 700
            expect_error(409, lambda: stand.post(f"/moroz-orders/migration/by-sale/{sale}/release", {
                "cutover_reference": "isolated rehearsal",
            }))
            release = f"/moroz-orders/migration/by-sale/{sale}/release"
            resolution = {"cutover_reference": "isolated rehearsal", "stopped_provider_reference": "fixture/terminated"}
            result = stand.post(release, resolution)
            assert result["hold"] is False
            assert stand.call(f"/moroz-orders/by-sale/{sale}")["migration_blockers"] == []
            assert stand.post(release, resolution) == result
            expect_error(409, lambda: stand.post(release, {**resolution, "stopped_provider_reference": "fixture/other"}))
            assert not stand.call(f"/moroz-orders/by-sale/{sale}/generations")["data"]
            print(f"In-flight legacy render: sale {sale}, released only after recorded provider termination")

            bundle_rows = [gift, {**night, "price": 600}]
            sale, channel, account, _, webhook, stamp = make_sale(stand, "telegram", telegram, uuid4().hex[:6], bundle_rows)
            photo = upload(stand, sale, "legacy-first.png", "image/png", qr_sample())
            clip = upload(stand, sale, "legacy-first.mp4", "video/mp4", VIDEO.read_bytes())
            payload = compile_snapshot(db, legacy_ids[2], {
                "sale_id": sale, "channel_id": channel, "external_chat_key": str(account), "bundle_id": bundle_id,
                "parts": [
                    {"legacy_story": "gift-under-tree", "story_id": gift["story"], "material_ids": [photo], "result_id": clip},
                    {"legacy_story": "night-visit", "story_id": night["story"]},
                ],
            })
            verified_stage(stand, payload, [])
            assert stand.post(f"/moroz-orders/migration/by-sale/{sale}/release", {"cutover_reference": "isolated rehearsal"})["hold"] is False
            base = f"/moroz-orders/by-sale/{sale}"
            first, second = stand.call(base + "/scenes")["data"]
            assert first["result_id"] == clip and second["active"] and not second["materials_ready"]
            stand.post(webhook, telegram(2, account, stamp, "/video"))
            stand.post(webhook, telegram(3, account, stamp, photo=True))
            stand.post(webhook, telegram(4, account, stamp, "/done"))
            assert stand.call(base + "/scenes")["data"][1]["materials_ready"]
            paid, = stand.search("sales", ["amount_paid"], id=sale)
            assert float(paid["amount_paid"]) == 1000
            print(f"Paid bundle: sale {sale}, first scene retained and second resumed without recharge")

            lead, channel, account = make_sale(
                stand, "max_bot", max_bot, uuid4().hex[:6], [], lead_only=True,
            )
            (render_dir / "photo.png").write_bytes(qr_sample())
            (render_dir / "second-photo.png").write_bytes(qr_sample())
            (render_dir / "result.mp4").write_bytes(VIDEO.read_bytes())
            (render_dir / "square.mp4").write_bytes(VIDEO.read_bytes())
            mapping = {
                "lead_id": lead, "channel_id": channel, "external_chat_key": str(account),
                "final_file": "result.mp4", "circle_file": "square.mp4",
                "parts": [{"legacy_story": "night-visit", "story_id": night["story"],
                           "price": 700, "material_files": ["photo.png", "second-photo.png"]}],
            }
            for evidence in (None, {"amount": 699, "reference": "fixture/underpaid"}):
                try:
                    stage(stand, db, legacy_ids[3], {**mapping, "payment_reconciliation": evidence}, render_dir)
                except ValueError as exc:
                    assert "payment evidence" in str(exc).lower(), exc
                else:
                    raise AssertionError("Expected unverified payment to block sale creation")
            reference = f"fixture-bank/{legacy_ids[3]}"
            mapping["archive_unreconciled"] = True
            assert not stand.search("sales", ["id"], lead_id=lead)
            try:
                stage(stand, db, legacy_ids[3], {**mapping, "final_file": "missing.mp4"}, render_dir)
            except FileNotFoundError:
                pass
            else:
                raise AssertionError("Expected missing file check before creating a sale")
            assert not stand.search("sales", ["id"], lead_id=lead)
            open_mapping = {
                "lead_id": lead, "channel_id": channel, "external_chat_key": str(account),
            }
            batch_mapping = {legacy_ids[4]: open_mapping, legacy_ids[3]: mapping}
            batch = stage_batch(stand, db, batch_mapping, render_dir)
            assert all("result" in entry for entry in batch.values()), batch
            assert stage_batch(stand, db, batch_mapping, render_dir) == batch
            partial = stage_batch(stand, db, {
                legacy_ids[3]: {**mapping, "final_file": "missing.mp4"},
                legacy_ids[4]: open_mapping,
            }, render_dir)
            assert partial[legacy_ids[3]] == {"error": "Source file is missing"}
            assert partial[legacy_ids[4]] == batch[legacy_ids[4]]
            active = batch[legacy_ids[4]]["result"]
            assert active["state"] == "story" and active["hold"]
            staged = batch[legacy_ids[3]]["result"]
            sale = staged["sale_id"]
            chat = stand.call(f"/records/sales/{sale}/partner_chat")["chat_id"]
            before = len(stand.call(f"/chats/{chat}/messages")["data"])
            assert staged["hold"] and staged["blockers"] == ["payment_unreconciled"]
            paid, = stand.search("sales", ["amount_paid"], id=sale)
            assert not float(paid["amount_paid"])
            release = f"/moroz-orders/migration/by-sale/{sale}/release"
            expect_error(409, lambda: stand.post(release, {"cutover_reference": "isolated rehearsal"}))
            assert stage(stand, db, legacy_ids[3], mapping, render_dir) == staged
            assert {row["id"] for row in stand.search("sales", ["id"], lead_id=lead)} == {sale, active["sale_id"]}
            files = stand.search("attachments", ["id"], res_model="sales", res_id=sale, public=False)
            assert len(files) == 4, files
            reconcile = f"/moroz-orders/migration/by-sale/{sale}/reconcile-archived-payment"
            evidence = {"source_id": legacy_ids[3], "amount": 700, "reference": reference}
            expect_error(409, lambda: stand.post(reconcile, {**evidence, "amount": 699}))
            marked = stand.post(reconcile, evidence)
            assert marked["reconciled"] and stand.post(reconcile, evidence) == marked
            order, = stand.search("moroz_order", ["payment_reference"], sale_id=sale)
            assert order["payment_reference"] == f"legacy-evidence:{reference}"
            paid, = stand.search("sales", ["amount_paid"], id=sale)
            assert float(paid["amount_paid"]) == 700
            assert stand.post(f"/moroz-orders/migration/by-sale/{sale}/release", {"cutover_reference": "isolated rehearsal"})["hold"] is False
            assert stand.post(f"/moroz-orders/by-sale/{sale}/deliver", {})["delivery_state"] == "sent"
            assert stand.post(f"/moroz-orders/by-sale/{sale}/deliver-circle", {})["circle_state"] == "sent"
            assert len(stand.call(f"/chats/{chat}/messages")["data"]) == before
            print(f"Delivered historical order: sale {sale}, original and square preserved without resend, active sale {active['sale_id']} shares the chat")


if __name__ == "__main__":
    main()
