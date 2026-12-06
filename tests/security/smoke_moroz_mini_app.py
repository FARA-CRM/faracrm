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
    stories, _ = catalog(stand, token_hex(3))
    story = stories["night-visit"]
    for platform, kind, event in (("telegram", "telegram", telegram), ("max", "max_bot", max_bot)):
        channel, user, webhook, stamp = make_sale(stand, kind, event, token_hex(3), [], connector_only=True)
        assert stand.post(webhook, event(1, user, stamp, "/video"))["ok"]
        order, = stand.search("moroz_order", ["sale_id"], channel_id=channel)
        story_record, = stand.search("moroz_story", ["code"], id=story["story"])
        assert stand.post(webhook, event(2, user, stamp, f"/story {story_record['code']}"))["ok"]
        draft_sale = order["sale_id"]["id"]
        qr = upload(stand, draft_sale, "test-qr.png", "image/png", qr_sample())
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
        config[platform] = {"channel_id": channel, "user": user, "sale_id": order["sale_id"]["id"],
                            "delivered_sale": sale, "legacy_id": legacy_id, "qr_id": qr, "key_hex": token_hex(32)}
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
        orders = guest.post(ROUTE, data)["orders"]
        assert {item["id"] for item in orders} == {str(slot["sale_id"]), slot["legacy_id"]}, orders
        draft = {**data, "id": str(slot["sale_id"])}
        operator = Stand()
        encoded = b64encode(qr_sample()).decode()
        material = {**draft, "action": "input", "file": encoded}
        done = {**draft, "action": "materials_done"}
        expect_error(409, lambda: guest.post(ROUTE, done))
        expect_error(404, lambda: guest.post(ROUTE, {**material, "init_data": sign(key, slot["user"] + 1)}))
        assert not guest.post(ROUTE, material)["order"]["materials_ready"]
        assert not guest.post(ROUTE, material)["order"]["materials_ready"]
        saved = operator.search("attachments", ["id"], res_model="sales", res_id=slot["sale_id"], public=False)
        assert len(saved) == 2, saved
        assert guest.post(ROUTE, done)["order"]["materials_ready"]
        assert guest.post(ROUTE, done)["order"]["materials_ready"]
        qr_route = f"/moroz-orders/by-sale/{slot['sale_id']}/payment-qr"
        assert operator.post(qr_route, {"attachment_id": slot["qr_id"]})["qr_state"] == "sent"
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
        saved = operator.search("attachments", ["id"], res_model="sales", res_id=slot["sale_id"], public=False)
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
