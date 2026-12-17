"""Check one invoice, independent scene state and one final film on 8951."""

import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from smoke_moroz_chat_intake import Stand, expect_error, max_bot, payment, staff, telegram


def wait_video(operator, base, generation_id):
    deadline = time.monotonic() + 90
    while True:
        candidates = operator.call(base + "/generations")["data"]
        video = next(item for item in candidates if item["id"] == generation_id)
        if video["status"] == "done":
            return
        assert video["status"] in ("running", "submitting") and time.monotonic() < deadline, video
        time.sleep(2)


def scenario(kind, event):
    stand = Stand()
    suffix = uuid4().hex[:6]
    cash = staff(stand, suffix, "moroz_order_cashier")
    operator = staff(stand, suffix, "moroz_order_operator")
    agent = staff(stand, suffix + "-agent", "moroz_order_operator", generation=True)
    titles = ["Подарок под ёлкой", "Ночной визит"]
    stories = []
    units = stand.post("/auto/uom/search", {"fields": ["id"], "limit": 1})["data"]
    for index, title in enumerate(titles, 1):
        product = stand.create("products", {"name": f"{title} · тест {suffix}", "type": "service",
                               "list_price": 400 if index == 1 else 700, "uom_id": units[0]["id"]})
        stories.append(stand.create("moroz_story", {
            "code": f"stage-{index}-{suffix}", "name": title, "description": "Синтетическая сцена",
            "product_id": product, "require_creative_choice": index == 2,
            "narration": "Тестовая реплика.", "voice_model": "s3-pro", "voice_reference": "rehearsal",
        }))
    code = "package-" + suffix
    stand.create("moroz_bundle", {
        "code": code, "name": "Две сцены", "first_story_id": stories[0], "second_story_id": stories[1],
        "first_price": 400, "second_price": 600,
    })
    contact, = stand.search("contact_type", ["id"], name=kind)
    webhook = uuid4().hex
    connector = stand.create("chat_connector", {
        "name": f"{kind} package fixture {suffix}", "type": kind, "category": "messenger",
        "active": True, "notify": False, "lead_generation": True, "lead_type": "lead",
        "contact_type_id": contact["id"], "connector_url": "http://moroz-native-provider-fixture:8760",
        "access_token": "fixture", "webhook_hash": webhook,
        "external_account_id": "90001" if kind == "telegram" else "90002",
    })
    channel = stand.create("moroz_channel", {
        "name": f"{kind} package fixture {suffix}", "connector_id": connector, "active": True,
    })
    path = f"/chat/webhook/{webhook}/{connector}"
    account = 15000000 + 2 * int(suffix, 16) + (kind == "max_bot")
    stamp = int(time.time())

    def send(number, text=None, photo=False):
        assert stand.post(path, event(number, account, stamp, text, photo))["ok"]

    send(1, "/video")
    send(2, f"/bundle {code}")
    send(2, f"/bundle {code}")
    send(3, photo=True)
    send(4, "/done")
    order, = stand.search("moroz_order", ["sale_id", "chat_id", "state"], channel_id=channel)
    sale_id, chat_id = order["sale_id"]["id"], order["chat_id"]["id"]
    sale, = stand.search("sales", ["amount_total"], id=sale_id)
    assert float(sale["amount_total"]) == 1000
    lines = stand.search("sale_line", ["price_unit"], sale_id=sale_id)
    assert sorted(float(line["price_unit"]) for line in lines) == [400, 600]
    base = f"/moroz-orders/by-sale/{sale_id}"
    a, b = operator.call(base + "/scenes")["data"]
    assert a["active"] and a["materials_ready"] and not b["active"] and not b["material_ids"]
    assert len(a["material_ids"]) == 1
    payment(stand, sale_id=sale_id, cash=cash, operator=operator, event_path=path, event=event,
            account=account, stamp=stamp, suffix=suffix, kind=kind, chat_id=chat_id, amount=1000)
    operator.post(base + "/commands", {"type": "start_production"})
    expect_error(409, lambda: operator.post(base + "/assemble", {}))
    expect_error(409, lambda: agent.post(base + "/generations", {
        "provider": "minimax", "model": "image-01", "generation_type": "image",
        "request_id": str(uuid4()), "prompt": "Premature second scene", "scene_id": b["id"],
    }))
    first = agent.post(base + "/generations", {
        "provider": "minimax", "model": "MiniMax-H3", "request_id": str(uuid4()),
        "prompt": "First scene fixture", "scene_id": a["id"], "material_id": a["material_ids"][0],
    })
    wait_video(operator, base, first["id"])
    scene = operator.post(f"{base}/generations/{first['id']}/accept", {})
    assert scene["state"] == "production" and scene["scene_id"] == a["id"]
    expect_error(409, lambda: stand.post(base + "/deliver", {}))
    send(9, "/video")
    send(10, photo=True)
    send(11, "/done")
    a, b = operator.call(base + "/scenes")["data"]
    assert a["result_id"] == scene["result_id"] and b["active"] and b["materials_ready"]
    assert len(b["material_ids"]) == 1 and a["material_ids"] != b["material_ids"]
    expect_error(404, lambda: agent.post(base + "/generations", {
        "provider": "kling", "model": "kling-v3", "generation_type": "image",
        "request_id": str(uuid4()), "prompt": "Wrong scene photo", "scene_id": b["id"],
        "material_id": a["material_ids"][0],
    }))
    image = agent.post(base + "/generations", {
        "provider": "minimax", "model": "image-01", "generation_type": "image",
        "request_id": str(uuid4()), "prompt": "Frame for second scene", "scene_id": b["id"],
    })
    frame = operator.post(f"{base}/frames/{image['id']}", {})
    voice = agent.post(base + "/voice-takes", {"request_id": str(uuid4()), "scene_id": b["id"]})
    for item in (frame, voice):
        assert item["scene_id"] == b["id"]
        assert stand.post(f"{base}/variants/{item['id']}/publish", {})["publication"] == "sent"
    send(12, f"/frame {frame['id']}")
    send(13, f"/voice {voice['id']}")
    second = agent.post(base + "/generations", {
        "provider": "minimax", "model": "MiniMax-H3", "request_id": str(uuid4()),
        "prompt": "Fixture with approved frame and voice", "scene_id": b["id"], "options": {"audio": True},
    })
    wait_video(operator, base, second["id"])
    scene = operator.post(f"{base}/generations/{second['id']}/accept", {})
    assert scene["state"] == "production" and scene["scene_id"] == b["id"]
    film = operator.post(base + "/assemble", {})
    assert film["state"] == "ready" and film["result_id"] not in (a["result_id"], scene["result_id"])
    assert operator.post(base + "/assemble", {}) == film
    delivered = stand.post(base + "/deliver", {})
    assert delivered["state"] == "delivered" and stand.post(base + "/deliver", {}) == delivered
    messages = stand.call(f"/chats/{chat_id}/messages")["data"]
    assert sum("Ваше видео готово." in message["body"] for message in messages) == 1
    sale, = stand.search("sales", ["amount_total", "amount_paid"], id=sale_id)
    assert float(sale["amount_total"]) == float(sale["amount_paid"]) == 1000
    print(f"{kind}: one sale {sale_id}, one 1000 payment, two scenes, one delivered film {film['result_id']}")


def main():
    stand = Stand()
    assert stand.call("/video/minimax/configuration")["rehearsal"], "Use only the isolated mock stand"
    with ThreadPoolExecutor(max_workers=2) as pool:
        for future in (pool.submit(scenario, "telegram", telegram), pool.submit(scenario, "max_bot", max_bot)):
            future.result()


if __name__ == "__main__":
    main()
