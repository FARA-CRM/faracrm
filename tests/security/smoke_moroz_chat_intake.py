"""Exercise both incoming webhook formats against the isolated 8951 FARA."""

import json
import struct
import sys
import zlib
import os
import time
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4

BASE = "http://127.0.0.1:8951/api"
PROVIDER = "http://moroz-native-provider-fixture:8760"


class Stand:
    def __init__(self, login="admin", password=None):
        self.opener = build_opener(HTTPCookieProcessor())
        self.token = None
        self.token = self.post("/signin", {
            "login": login, "password": password or os.getenv("MOROZ_FIXTURE_ADMIN_PASSWORD", "admin"),
        })["token"]

    def post(self, path, body):
        return self.call(path, body)

    def call(self, path, body=None, *, method=None, extra_headers=None):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        headers.update(extra_headers or {})
        data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
        req = Request(BASE + path, data=data, headers=headers, method=method)
        with self.opener.open(req, timeout=15) as result:
            return json.load(result)

    def create(self, model, body):
        return self.post(f"/auto/{model}", body)["id"]

    def search(self, model, fields, **filters):
        return self.post(f"/auto/{model}/search", {
            "fields": fields, "filter": [[key, "=", value] for key, value in filters.items()], "limit": 20,
        })["data"]


def expect_error(status, call):
    try:
        call()
    except HTTPError as exc:
        assert exc.code == status, (exc.code, exc.read())
    else:
        raise AssertionError(f"Expected HTTP {status}")


def qr_sample():
    # A stand-in image, never a payable QR.
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    header = struct.pack(">IIBBBBB", 320, 320, 8, 0, 0, 0, 0)
    pixels = (bytes([0]) + bytes([224]) * 320) * 320
    return bytes.fromhex("89504e470d0a1a0a") + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")



def payment(stand, cash, operator, sale_id, event_path, event, account, stamp, suffix, kind, chat_id, amount=700):
    qr = qr_sample()
    file = {"name": "fixture-payment-qr.png", "mimetype": "image/png", "size": len(qr)}
    upload = stand.post("/attachments/uploads", file)
    payload = stand.call(f"/attachments/uploads/{upload['id']}", qr, method="PATCH", extra_headers={
        "Content-Type": "application/octet-stream", "Upload-Offset": "0",
    })
    assert payload["offset"] == len(qr)
    attachment = stand.create("attachments", {
        **file, "res_model": "sales", "res_id": sale_id, "upload_id": upload["id"],
        "public": False, "folder": False,
    })
    base = f"/moroz-orders/by-sale/{sale_id}"
    sent = stand.post(base + "/payment-qr", {"attachment_id": attachment})
    assert sent["state"] == "payment" and sent["qr_state"] == "sent", sent
    assert stand.post(base + "/payment-qr", {"attachment_id": attachment}) == sent
    chat = stand.call(f"/chats/{chat_id}/messages")["data"]
    assert sum("по QR" in row.get("body", "") and bool(row.get("attachments")) for row in chat) == 1
    proof = {"type": "confirm_payment", "amount": amount, "reference": f"fixture-{kind}-{suffix}"}
    expect_error(403, lambda: operator.post(base + "/commands", proof))
    expect_error(409, lambda: cash.post(base + "/commands", proof))
    stand.post(event_path, event(6, account, stamp, photo=True))
    assert stand.call(base)["receipt_id"] is None
    if kind == "telegram":
        order, = stand.search("moroz_order", ["id"], sale_id=sale_id)
        qr_message, = [row for row in chat if "по QR" in row["body"] and row["attachments"]]
        external, = stand.search("chat_external_message", ["external_id"], message_id=qr_message["id"])
        source = event(7, account, stamp)["message"]
        callback = {
            "update_id": 70,
            "callback_query": {"id": f"receipt-{suffix}", "from": source["from"],
                               "message": {"chat": source["chat"], "date": stamp, "message_id": int(external["external_id"])},
                               "data": f"moroz:receipt:{order['id']}"},
        }
        stale = {**callback, "callback_query": {**callback["callback_query"],
                 "id": f"stale-receipt-{suffix}", "data": f"moroz:receipt:{order['id'] + 1}"}}
        assert stand.post(event_path, stale)["ok"]
        assert not stand.search("moroz_order", ["receipt_pending"], id=order["id"])[0]["receipt_pending"]
        assert stand.post(event_path, callback)["ok"]
        assert stand.search("moroz_order", ["receipt_pending"], id=order["id"])[0]["receipt_pending"]
    else:
        stand.post(event_path, event(7, account, stamp, "/receipt"))
    stand.post(event_path, event(8, account, stamp, photo=True))
    stand.post(event_path, event(8, account, stamp, photo=True))
    received = stand.call(base)
    assert received["receipt_id"] and received["state"] == "payment"
    receipt, = stand.search("attachments", ["id", "public", "res_model", "res_id"], id=received["receipt_id"])
    assert receipt["public"] is False and receipt["res_model"] == "sales" and receipt["res_id"] == sale_id
    expect_error(409, lambda: cash.post(base + "/commands", {**proof, "amount": amount - 1}))
    paid = cash.post(base + "/commands", proof)
    assert paid["state"] == "paid"
    assert cash.post(base + "/commands", proof) == paid
    sale, = stand.search("sales", ["id", "amount_paid"], id=sale_id)
    assert float(sale["amount_paid"]) == amount
    print(f"{kind}: sale {sale_id}, QR sent once, private receipt {received['receipt_id']}, confirmed {amount}")



def telegram(number, account, stamp, text=None, photo=False):
    message = {
        "message_id": number, "date": stamp, "from": {"id": account, "is_bot": False, "first_name": f"Fixture TG {account}"},
        "chat": {"id": account, "type": "private"},
    }
    if text:
        message["text"] = text
    if photo:
        message["photo"] = [{"file_id": "sample", "file_unique_id": "sample", "width": 320, "height": 320}]
    return {"update_id": number, "message": message}


def max_bot(number, account, stamp, text=None, photo=False):
    body = {"mid": f"mid.{account}.{number}", "seq": number, "text": text}
    if photo:
        body["attachments"] = [{"type": "image", "payload": {"url": PROVIDER + "/material.png", "token": "fixture"}}]
    return {"update_type": "message_created", "timestamp": stamp * 1000, "message": {
        "sender": {"user_id": account, "name": f"Fixture MAX {account}", "is_bot": False},
        "recipient": {"chat_id": account, "chat_type": "dialog", "user_id": account},
        "timestamp": stamp * 1000, "body": body,
    }}


def verify(stand, cash, operator, kind, event, story_code, suffix, agent=None, creative=False):
    contact, = stand.search("contact_type", ["id"], name=kind)
    webhook = uuid4().hex
    connector = stand.create("chat_connector", {
        "name": f"{kind} fixture {suffix}", "type": kind, "category": "messenger",
        "active": True, "notify": False, "lead_generation": True, "lead_type": "lead",
        "contact_type_id": contact["id"], "connector_url": PROVIDER,
        "access_token": "fixture", "webhook_hash": webhook,
        "external_account_id": "90001" if kind == "telegram" else "90002",
    })
    channel = stand.create("moroz_channel", {
        "name": f"{kind} fixture {suffix}", "connector_id": connector, "active": True,
        "start_video": kind == "telegram", "catalog_key": suffix,
    })
    stamp = int(time.time())
    account = 10000000 + 2 * int(suffix, 16) + (kind == "max_bot")
    path = f"/chat/webhook/{webhook}/{connector}"
    first_command = "/start" if kind == "telegram" else "/video"
    first = event(1, account, stamp, first_command)
    assert stand.post(path, first)["ok"] and stand.post(path, first)["ok"]
    select = event(3, account, stamp, f"/story {story_code}")
    if kind == "telegram":
        draft, = stand.search("moroz_order", ["id", "chat_id"], channel_id=channel)
        messages = stand.call(f"/chats/{draft['chat_id']['id']}/messages")["data"]
        card, = [row for row in messages if " · 700 ₽" in row["body"]]
        assert card["attachments"] and not card["send_failed"], card
        source = first["message"]
        select = {
            "update_id": first["update_id"] + 20,
            "callback_query": {"id": f"fixture-{suffix}", "from": source["from"],
                               "message": {"chat": source["chat"], "date": stamp, "message_id": 1000},
                               "data": f"moroz:story:{draft['id']}:{story_code}"},
        }
    for payload in [
        event(2, account, stamp, "/video"), select,
        event(4, account, stamp, photo=True), event(4, account, stamp, photo=True),
        event(5, account, stamp, "/done"),
    ]:
        assert stand.post(path, payload)["ok"]
    if kind == "telegram":
        assert stand.post(path, select)["ok"]
    order, = stand.search("moroz_order", ["id", "sale_id", "chat_id", "state", "materials_ready"], channel_id=channel)
    assert order["state"] == "materials" and order["materials_ready"]
    sale_id = order["sale_id"]["id"]
    sale, = stand.search("sales", ["id", "amount_total"], id=sale_id)
    assert float(sale["amount_total"]) == 700
    file, = stand.search("attachments", ["id", "public", "mimetype"], res_model="sales", res_id=sale_id)
    assert file["public"] is False and file["mimetype"] == "image/png"
    messages = stand.call(f"/chats/{order['chat_id']['id']}/messages")["data"]
    replies = [row for row in messages if (row.get("author") or {}).get("type") == "user"]
    assert len(replies) == (7 if kind == "telegram" else 5) and not any(row["send_failed"] for row in replies)
    assert any("https://example.com/moroz.mp4" in row["body"] for row in replies)
    example_event = event(20, account, stamp, "/examples")
    assert stand.post(path, example_event)["ok"]
    assert stand.post(path, example_event)["ok"]
    outgoing = stand.call(f"/chats/{order['chat_id']['id']}/messages")["data"]
    files = [line for line in outgoing if line.get("body") == "Пример файла"]
    assert len(files) == 1 and files[0]["attachments"] and not files[0]["send_failed"], files
    print(f"{kind}: one sale {sale_id}, one private photo, materials ready")
    payment(stand, cash, operator, sale_id, path, event, account, stamp, suffix, kind, order["chat_id"]["id"])
    if agent:
        production(stand, agent, operator, sale_id, order["chat_id"]["id"], kind, path, event, account, stamp, creative)


def production(stand, agent, operator, sale_id, chat_id, kind, event_path, event, account, stamp, creative):
    base = f"/moroz-orders/by-sale/{sale_id}"
    operator.post(base + "/commands", {"type": "start_production"})
    material, = stand.search("attachments", ["id"], res_model="sales", res_id=sale_id, name="photo-1.png")
    body = {
        "provider": "minimax", "model": "MiniMax-H3", "request_id": str(uuid4()),
        "prompt": "Synthetic video fixture", "material_id": material["id"],
    }
    if creative:
        body.pop("material_id")
        body.update(prompt="Fixture with approved frame and voice", options={"audio": True})
        expect_error(409, lambda: agent.post(base + "/generations", body))
        image = agent.post(base + "/generations", {
            "provider": "minimax", "model": "image-01", "generation_type": "image",
            "request_id": str(uuid4()), "prompt": "Synthetic frame",
        })
        assert image["status"] == "done", image
        frame = operator.post(f"{base}/frames/{image['id']}", {})
        voice_req = {"request_id": str(uuid4())}
        voice = agent.post(base + "/voice-takes", voice_req)
        assert agent.post(base + "/voice-takes", voice_req) == voice and voice["state"] == "ready"
        for variant in (frame, voice):
            published = stand.post(f"{base}/variants/{variant['id']}/publish", {})
            assert published["publication"] == "sent", published
            assert stand.post(f"{base}/variants/{variant['id']}/publish", {}) == published
        stand.post(event_path, event(9, account, stamp, f"/frame {frame['id']}"))
        expect_error(409, lambda: agent.post(base + "/generations", body))
        stand.post(event_path, event(10, account, stamp, f"/voice {voice['id']}"))
        picked = operator.call(base + "/variants")["data"]
        assert {item["id"] for item in picked if item["selected"]} == {frame["id"], voice["id"]}
        print(f"{kind}: client selected frame {frame['id']} and voice {voice['id']}")
    started = agent.post(base + "/generations", body)
    assert agent.post(base + "/generations", body)["id"] == started["id"]
    expires = time.monotonic() + 90
    while True:
        job, = [item for item in operator.call(base + "/generations")["data"] if item["generation_type"] == "video"]
        if job["status"] == "done":
            break
        assert job["status"] in ("running", "submitting") and time.monotonic() < expires, job
        time.sleep(2)
    assert job["id"] == started["id"]
    path = f"{base}/generations/{job['id']}/accept"
    ready = operator.post(path, {})
    assert ready["state"] == "ready" and ready["result_id"]
    assert operator.post(path, {}) == ready
    private, = stand.search("attachments", ["public", "res_model", "res_id", "mimetype"], id=ready["result_id"])
    assert not private["public"] and private["res_model"] == "sales" and private["res_id"] == sale_id
    expect_error(409, lambda: stand.post(base + "/deliver-circle", {}))
    delivered = stand.post(base + "/deliver", {})
    assert delivered["state"] == "delivered" and delivered["delivery_state"] == "sent", delivered
    assert stand.post(base + "/deliver", {}) == delivered
    messages = stand.call(f"/chats/{chat_id}/messages")["data"]
    outputs = [m for m in messages if "Ваше видео готово" in m.get("body", "")]
    assert len(outputs) == 1 and outputs[0]["attachments"] and not outputs[0]["send_failed"]
    circle = stand.post(base + "/deliver-circle", {})
    assert circle["state"] == "delivered" and circle["circle_state"] == "sent", circle
    assert stand.post(base + "/deliver-circle", {}) == circle
    assert circle["circle_id"] != ready["result_id"]
    square, = stand.search("attachments", ["name", "public", "res_model", "res_id", "mimetype"], id=circle["circle_id"])
    assert square["name"] == "video-square.mp4" and square["res_id"] == sale_id and not square["public"]
    circles = [m for m in stand.call(f"/chats/{chat_id}/messages")["data"]
               if m.get("body") in ("Ваш видеокружок готов.", "Квадратная версия видео.")]
    assert len(circles) == 1 and circles[0]["attachments"] and not circles[0]["send_failed"]
    print(f"{kind}: one generation {job['id']}, private result, confirmed video and square delivery for sale {sale_id}")



def staff(stand, suffix, role_code, *, generation=False):
    sales, = stand.search("roles", ["id"], code="sale_manager")
    role, = stand.search("roles", ["id"], code=role_code)
    roles = [sales["id"], role["id"]]
    if generation:
        video, = stand.search("roles", ["id"], code="video_generation_operator")
        roles.append(video["id"])
    login = f"fixture-{role_code}-{suffix}"
    password = "SyntheticOnly!23-" + uuid4().hex
    admin, = stand.search("users", ["lang_id"], login="admin")
    user = stand.create("users", {
        "name": login, "login": login, "lang_id": admin["lang_id"]["id"], "active": True, "is_admin": False,
        "role_ids": {"set": roles},
    })
    assert stand.post("/users/password_change", {"user_id": user, "password": password})["success"]
    return Stand(login, password)



def main():
    stand = Stand()
    suffix = uuid4().hex[:6]
    cash = staff(stand, suffix, "moroz_order_cashier")
    operator = staff(stand, suffix, "moroz_order_operator")
    agent = None
    creative = "--creative" in sys.argv
    if "--production" in sys.argv or creative:
        stand.post("/apps/video_minimax/install", {})
        config = stand.call("/video/minimax/configuration")
        assert config["rehearsal"], "Production smoke must use the rehearsal transport"
        stand.call("/video/minimax/configuration", {"api_key": "rehearsal-only"}, method="PUT")
        agent = staff(stand, suffix + "-agent", "moroz_order_operator", generation=True)
    code = f"night-{suffix}"
    units = stand.post("/auto/uom/search", {"fields": ["id"], "limit": 1})["data"]
    product = stand.create("products", {"name": f"Fixture {suffix}", "type": "service",
                          "list_price": 700, "uom_id": units[0]["id"]})
    story = stand.create("moroz_story", {"code": code, "name": "Снежная ночь", "catalog_key": suffix,
                         "description": "Синтетическое описание сюжета.", "product_id": product,
                         "require_creative_choice": creative, "narration": "Тестовая реплика.",
                         "voice_reference": "rehearsal-voice", "voice_model": "s3-pro"})
    stand.create("moroz_story_example", {"story_id": story, "name": "Пример",
                 "public_url": "https://example.com/moroz.mp4"})
    example = stand.create("moroz_story_example", {"story_id": story, "name": "Пример файла"})
    sample = qr_sample()
    file = {"name": "example.png", "mimetype": "image/png", "size": len(sample)}
    slot = stand.post("/attachments/uploads", file)
    stand.call(f"/attachments/uploads/{slot['id']}", sample, method="PATCH", extra_headers={
        "Content-Type": "application/octet-stream", "Upload-Offset": "0",
    })
    attachment = stand.create("attachments", {
        **file, "res_model": "moroz_story_example", "res_id": example, "upload_id": slot["id"],
        "public": False, "folder": False,
    })
    stand.call(f"/auto/moroz_story_example/{example}", {"attachment_id": attachment}, method="PUT")
    for kind, event in (("telegram", telegram), ("max_bot", max_bot)):
        verify(stand, cash, operator, kind, event, code, suffix, agent, creative)


if __name__ == "__main__":
    main()
