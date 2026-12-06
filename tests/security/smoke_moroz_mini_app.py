"""Exercise the Mini App order list with synthetic connector identities on 8951."""

import argparse
from base64 import b64encode
from hashlib import sha256
import hmac
import json
from pathlib import Path
from secrets import token_hex
import time
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from smoke_moroz_chat_intake import BASE, Stand, expect_error, max_bot, qr_sample, telegram
from smoke_moroz_migration import VIDEO, catalog, make_sale, upload

ROUTE = "/moroz-orders/mini-app"


def seed(stand):
    config = {}
    scope = "mini-test-" + token_hex(3)
    stories, bundle = catalog(stand, token_hex(3))
    story = stories["night-visit"]
    for entry in stories.values():
        stand.call(f"/auto/moroz_story/{entry['story']}", {"catalog_key": scope}, method="PUT")
    stand.call(f"/auto/moroz_bundle/{bundle}", {"catalog_key": scope}, method="PUT")
    story_record, = stand.search("moroz_story", ["code"], id=story["story"])
    for platform, kind, event in (("telegram", "telegram", telegram), ("max", "max_bot", max_bot)):
        channel, user, webhook, stamp = make_sale(stand, kind, event, token_hex(3), [], connector_only=True)
        stand.call(f"/auto/moroz_channel/{channel}", {"catalog_key": scope}, method="PUT")
        assert stand.post(webhook, event(1, user, stamp, "Синтетическое обращение"))["ok"]
        assert not stand.search("moroz_order", ["id"], channel_id=channel)
        connector, = stand.search("moroz_channel", ["connector_id"], id=channel)
        lead, = stand.search("leads", ["id"], connector_id=connector["connector_id"]["id"])
        sale = stand.post(f"/leads/{lead['id']}/create_sale", {})["sale_id"]
        stand.create("sale_line", {
            "sale_id": sale, "product_id": story["product"], "product_uom_id": story["unit"],
            "product_uom_qty": 1, "price_unit": 700,
        })
        clip = upload(stand, sale, "mini-app-test.mp4", "video/mp4", VIDEO.read_bytes())
        legacy_id = token_hex(5).upper()
        stand.post("/moroz-orders/migration/stage", {
            "source_id": legacy_id, "sale_id": sale, "channel_id": channel, "external_chat_key": str(user),
            "state": "delivered", "total": 700, "paid": 700, "delivery": "sent", "final_id": clip,
            "parts": [{"story_id": story["story"]}],
        })
        config[platform] = {"channel_id": channel, "user": user, "story": "bundle" if platform == "max" else story_record["code"],
                            "delivered_sale": sale, "legacy_id": legacy_id, "key_hex": token_hex(32)}
    return config


def sign(key, user, *, age=0):
    fields = {"user": json.dumps({"id": user}), "auth_date": str(int(time.time()) - age)}
    canonical = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    return urlencode({**fields, "hash": hmac.new(bytes.fromhex(key), canonical.encode(), sha256).hexdigest()})


def verify(config):
    guest = Stand.__new__(Stand)
    guest.opener = build_opener()
    guest.token = None
    for platform, slot in config.items():
        key = slot["key_hex"]
        data = {"platform": platform, "init_data": sign(key, slot["user"])}
        operator = Stand()
        options = guest.post(ROUTE, {**data, "action": "catalog"})["catalog"]
        assert {item["price"] for item in options} == {400, 700, 1000}
        assert slot["story"] in {item["code"] for item in options}
        start = {**data, "action": "start", "story": slot["story"]}
        expect_error(409, lambda: guest.post(ROUTE, {**start, "init_data": sign(key, slot["user"] + 1)}))
        expect_error(404, lambda: guest.post(ROUTE, {**start, "story": "unknown-story"}))
        assert len(operator.search("moroz_order", ["id"], channel_id=slot["channel_id"])) == 1
        opened = guest.post(ROUTE, start)["order"]
        draft_sale = int(opened["id"])
        assert opened["stage"] == "photo" and opened["accepts_materials"] and not opened["material_count"]
        assert opened["price"] == (1000 if platform == "max" else 700)
        assert bool(opened["bundle_id"]) == (platform == "max")
        assert guest.post(ROUTE, start)["order"] == opened
        assert len(operator.search("moroz_order", ["id"], channel_id=slot["channel_id"])) == 2
        orders = guest.post(ROUTE, data)["orders"]
        assert {item["id"] for item in orders} == {str(draft_sale), slot["legacy_id"]}, orders
        qr_attachment = upload(operator, draft_sale, "test-qr.png", "image/png", qr_sample())
        draft = {**data, "id": str(draft_sale)}
        encoded = b64encode(qr_sample()).decode()
        material = {**draft, "action": "input", "file": encoded}
        done = {**draft, "action": "materials_done"}
        expect_error(409, lambda: guest.post(ROUTE, done))
        expect_error(404, lambda: guest.post(ROUTE, {**material, "init_data": sign(key, slot["user"] + 1)}))
        uploaded = guest.post(ROUTE, material)["order"]
        assert not uploaded["materials_ready"] and uploaded["material_count"] == 1
        assert guest.post(ROUTE, material)["order"]["material_count"] == 1
        saved = operator.search("attachments", ["id"], res_model="sales", res_id=draft_sale, public=False)
        assert len(saved) == 2, saved
        submitted = guest.post(ROUTE, done)["order"]
        assert submitted["materials_ready"] and not submitted["accepts_materials"]
        assert guest.post(ROUTE, done)["order"] == submitted
        qr_route = f"/moroz-orders/by-sale/{draft_sale}/payment-qr"
        assert operator.post(qr_route, {"attachment_id": qr_attachment})["qr_state"] == "sent"
        assert guest.post(ROUTE, {**draft, "action": "detail"})["order"]["qr"]
        qr = {**draft, "action": "media", "kind": "qr"}
        with guest.opener.open(Request(BASE + ROUTE, data=json.dumps(qr).encode(),
                                       headers={"Content-Type": "application/json"}), timeout=15) as result:
            assert result.headers.get_content_type() == "image/png"
            assert result.read() == qr_sample()
        expect_error(404, lambda: guest.post(ROUTE, {**qr, "init_data": sign(key, slot["user"] + 1)}))
        proof = {**draft, "action": "proof", "file": encoded}
        after = guest.post(ROUTE, proof)["order"]
        assert after["proof"] and not after["paid"] and not after["qr"]
        assert guest.post(ROUTE, proof)["order"] == after
        saved = operator.search("attachments", ["id"], res_model="sales", res_id=draft_sale, public=False)
        assert len(saved) == 3, saved
        expect_error(404, lambda: guest.post(ROUTE, qr))
        detail = {**data, "action": "detail", "id": slot["legacy_id"]}
        order = guest.post(ROUTE, detail)["order"]
        assert order["paid"]
        media = {**detail, "action": "media", "kind": "video"}
        if order["hold"]:
            assert not order["ready"]
            expect_error(404, lambda: guest.post(ROUTE, media))
        expect_error(404, lambda: guest.post(ROUTE, {**detail, "init_data": sign(key, slot["user"] + 1)}))
        operator.post(f"/moroz-orders/migration/by-sale/{slot['delivered_sale']}/release",
                      {"cutover_reference": "Mini App fixture"})
        assert guest.post(ROUTE, detail)["order"]["ready"]
        with guest.opener.open(Request(BASE + ROUTE, data=json.dumps(media).encode(),
                                       headers={"Content-Type": "application/json"}), timeout=15) as result:
            assert result.headers.get_content_type() == "video/mp4"
            assert result.headers["Cache-Control"] == "no-store"
            assert result.read() == VIDEO.read_bytes()
        expect_error(404, lambda: guest.post(ROUTE, {**media, "init_data": sign(key, slot["user"] + 1)}))
        assert guest.post(ROUTE, {**data, "init_data": sign(key, slot["user"] + 1)}) == {"orders": []}
        expect_error(401, lambda: guest.post(ROUTE, {**data, "init_data": sign(key, slot["user"], age=4000)}))
        expect_error(401, lambda: guest.post(ROUTE, {**data, "init_data": data["init_data"] + "&hash=0"}))
        other = "max" if platform == "telegram" else "telegram"
        expect_error(401, lambda: guest.post(ROUTE, {**data, "platform": other}))
        expect_error(422, lambda: guest.post(ROUTE, {**data, "action": "start"}))
        print(f"{platform}: private photo, QR, receipt and video verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--seed", action="store_true")
    args = parser.parse_args()
    if args.seed:
        args.fixture.write_text(json.dumps(seed(Stand())), encoding="utf-8")
    else:
        verify(json.loads(args.fixture.read_text(encoding="utf-8")))
