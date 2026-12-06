"""Exercise the Mini App order list with synthetic connector identities on 8951."""

import argparse
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import hmac
import json
from pathlib import Path
from secrets import token_hex
from subprocess import check_output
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
                            "delivered_sale": sale, "legacy_id": legacy_id, "key_hex": token_hex(32), "webhook": webhook}
    return config


def sign(key, user, *, age=0, chat=None):
    fields = {"user": json.dumps({"id": user}), "auth_date": str(int(time.time()) - age)}
    if chat is not None:
        fields["chat"] = json.dumps(chat)
    canonical = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    return urlencode({**fields, "hash": hmac.new(bytes.fromhex(key), canonical.encode(), sha256).hexdigest()})


def verify(config):
    guest = Stand.__new__(Stand)
    guest.opener = build_opener()
    guest.token = None
    synthetic_audio = check_output([
        "docker", "exec", "moroz-native-orders-backend-1", "ffmpeg", "-v", "error",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-f", "mp3", "pipe:1",
    ])
    for platform, slot in config.items():
        key = slot["key_hex"]
        data = {"platform": platform, "init_data": sign(key, slot["user"])}
        operator = Stand()
        options = guest.post(ROUTE, {**data, "action": "catalog"})["catalog"]
        assert {item["price"] for item in options} == {400, 700, 1000}
        assert slot["story"] in {item["code"] for item in options}
        start = {**data, "action": "start", "story": slot["story"]}
        if platform == "max":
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
        support = {**data, "action": "support", "topic": "support_order",
                   "text": "Тестовое обращение из Mini App", "request_id": token_hex(16)}
        expected_support = [{"direction": "incoming", "text": "Вопрос по заказу\n\nТестовое обращение из Mini App"}]
        assert guest.post(ROUTE, support)["messages"] == expected_support
        assert guest.post(ROUTE, support)["messages"] == expected_support
        assert guest.post(ROUTE, {**data, "action": "support_list", "init_data": sign(key, slot["user"] + 1)}) == {"messages": []}
        sale, = operator.search("sales", ["partner_id"], id=draft_sale)
        chat_id = operator.post(f"/partners/{sale['partner_id']['id']}/chat", {})["chat_id"]
        messages_url = f"/chats/{chat_id}/messages"
        inbound, = [message for message in operator.call(messages_url)["data"]
                    if message["body"] == expected_support[0]["text"]]
        connector, = operator.search("moroz_channel", ["connector_id"], id=slot["channel_id"])
        operator.post(messages_url, {"body": "Ответ оператора", "parent_id": inbound["id"],
                                     "connector_id": connector["connector_id"]["id"]})
        assert guest.post(ROUTE, {**data, "action": "support_list"})["messages"] == [
            *expected_support, {"direction": "outgoing", "text": "Ответ оператора"},
        ]
        lead, = operator.search("leads", ["id"], connector_id=connector["connector_id"]["id"])
        archive = {"lead_id": lead["id"], "channel_id": slot["channel_id"], "external_chat_key": str(slot["user"]),
                   "entries": [
                       {"source_key": token_hex(32), "direction": "incoming", "timestamp": 1700000000, "text": "Старый вопрос"},
                       {"source_key": token_hex(32), "direction": "outgoing", "timestamp": 1700000010, "text": "Старый ответ"},
                   ]}
        target = "/moroz-orders/migration/support-history"
        assert operator.post(target, archive) == {"chat_id": chat_id, "imported": 2}
        assert operator.post(target, archive) == {"chat_id": chat_id, "imported": 0}
        assert guest.post(ROUTE, {**data, "action": "support_list"})["messages"] == [
            {"direction": "incoming", "text": "Старый вопрос"}, {"direction": "outgoing", "text": "Старый ответ"},
            *expected_support, {"direction": "outgoing", "text": "Ответ оператора"},
        ]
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
        command = f"/moroz-orders/by-sale/{draft_sale}/commands"
        operator.post(command, {"type": "confirm_payment", "amount": opened["price"],
                                "reference": f"mini-app-fixture-{draft_sale}"})
        operator.post(command, {"type": "start_production"})
        scenes = operator.call(f"/moroz-orders/by-sale/{draft_sale}/scenes")["data"] if opened["bundle_id"] else []
        scene_id = next((scene["id"] for scene in scenes if scene["active"]), None)
        frame = upload(operator, draft_sale, "fixture-frame.png", "image/png", qr_sample())
        preview_ids = [
            operator.create("moroz_variant", {"order_id": operator.call(f"/moroz-orders/by-sale/{draft_sale}")["id"],
                            "scene_id": scene_id, "key": token_hex(12), "kind": "frame", "state": "ready",
                            "publication": "sent", "attachment_id": frame}) for _ in range(2)
        ]
        voice_file = upload(operator, draft_sale, "fixture-voice.mp3", "audio/mpeg", synthetic_audio)
        voice = operator.create("moroz_variant", {
            "order_id": operator.call(f"/moroz-orders/by-sale/{draft_sale}")["id"], "scene_id": scene_id,
            "key": token_hex(12), "kind": "voice", "state": "ready", "publication": "sent", "attachment_id": voice_file,
        })
        detail_view = guest.post(ROUTE, {**draft, "action": "detail"})["order"]
        assert {item["id"] for item in detail_view["variants"]} == {*preview_ids, voice}
        frame_args = {**draft, "kind": "frame", "item": preview_ids[0]}
        frame_media = {**frame_args, "action": "media"}
        with guest.opener.open(Request(BASE + ROUTE, data=json.dumps(frame_media).encode(),
                                       headers={"Content-Type": "application/json"}), timeout=15) as result:
            assert result.headers.get_content_type() == "image/png"
            assert result.read() == qr_sample()
        expect_error(404, lambda: guest.post(ROUTE, {**frame_media, "init_data": sign(key, slot["user"] + 1)}))
        selected = guest.post(ROUTE, {**frame_args, "action": "choice"})["order"]
        assert [item["id"] for item in selected["variants"] if item["selected"]] == [preview_ids[0]]
        assert guest.post(ROUTE, {**frame_args, "action": "choice"})["order"] == selected
        expect_error(409, lambda: guest.post(ROUTE, {**frame_args, "action": "choice", "item": preview_ids[1]}))
        voice_args = {**draft, "kind": "voice", "item": voice}
        with guest.opener.open(Request(BASE + ROUTE, data=json.dumps({**voice_args, "action": "media"}).encode(),
                                       headers={"Content-Type": "application/json"}), timeout=15) as result:
            assert result.headers.get_content_type() == "audio/mpeg" and result.read() == synthetic_audio
        voice_selected = guest.post(ROUTE, {**voice_args, "action": "choice"})["order"]
        assert {item["id"] for item in voice_selected["variants"] if item["selected"]} == {preview_ids[0], voice}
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
        if platform == "telegram":
            first_user = slot["user"] + 1000000000
            first_launch = {**data, "init_data": sign(key, first_user)}
            assert guest.post(ROUTE, first_launch) == {"orders": []}
            first_start = {**first_launch, "action": "start", "story": slot["story"]}
            first = guest.post(ROUTE, first_start)["order"]
            assert first["stage"] == "photo" and first["id"] != str(draft_sale)
            assert guest.post(ROUTE, first_start)["order"] == first
            expect_error(404, lambda: guest.post(ROUTE, {**first_launch, "action": "detail", "id": str(draft_sale)}))
            first_sale = int(first["id"])
            chat_id = operator.call(f"/records/sales/{first_sale}/partner_chat")["chat_id"]
            assert operator.call(f"/chats/{chat_id}/messages")["data"] == []
            before = len(operator.search("moroz_order", ["id"], channel_id=slot["channel_id"]))
            repeated = telegram(1, first_user, int(time.time()), "/video")
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: Stand().post(slot["webhook"], repeated), range(2)))
            assert all(item["ok"] for item in results)
            assert len(operator.search("moroz_order", ["id"], channel_id=slot["channel_id"])) == before
            assert len(operator.call(f"/chats/{chat_id}/messages")["data"]) == 2
            print("telegram: first signed Mini App launch created a private route without a bot message")
        else:
            newcomer = slot["user"] + 200000000
            dialog = newcomer + 1000000000
            launch = {**data, "init_data": sign(key, newcomer, chat={"id": dialog, "type": "DIALOG"})}
            request = {**launch, "action": "start", "story": slot["story"]}
            for bad in ({"id": dialog + 1, "type": "DIALOG"}, {"id": dialog, "type": "CHAT"}):
                expect_error(409, lambda: guest.post(ROUTE, {**request, "init_data": sign(key, newcomer, chat=bad)}))
            assert guest.post(ROUTE, launch) == {"orders": []}
            first = guest.post(ROUTE, request)["order"]
            assert first["stage"] == "photo" and first["id"] != str(draft_sale) and first["bundle_id"]
            assert guest.post(ROUTE, request)["order"] == first
            expect_error(404, lambda: guest.post(ROUTE, {**launch, "action": "detail", "id": str(draft_sale)}))
            first_sale = int(first["id"])
            chat_id = operator.call(f"/records/sales/{first_sale}/partner_chat")["chat_id"]
            assert operator.call(f"/chats/{chat_id}/messages")["data"] == []
            before = len(operator.search("moroz_order", ["id"], channel_id=slot["channel_id"]))
            update = max_bot(101, newcomer, int(time.time()), "/video")
            update["message"]["recipient"]["chat_id"] = dialog
            assert operator.post(slot["webhook"], update)["ok"]
            assert len(operator.search("moroz_order", ["id"], channel_id=slot["channel_id"])) == before
            assert len(operator.call(f"/chats/{chat_id}/messages")["data"]) == 2
            print("max: first signed private dialog verified against provider before order creation")
        print(f"{platform}: private inputs, QR, receipt, frame, voice and video verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--seed", action="store_true")
    args = parser.parse_args()
    if args.seed:
        args.fixture.write_text(json.dumps(seed(Stand())), encoding="utf-8")
    else:
        verify(json.loads(args.fixture.read_text(encoding="utf-8")))
