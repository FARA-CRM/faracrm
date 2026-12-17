"""Verify manual catalog paging without sending to real messenger accounts."""

from secrets import token_hex

from smoke_moroz_chat_intake import Stand, max_bot, telegram
from smoke_moroz_migration import VIDEO, make_sale


def seed_stories(stand, scope):
    unit, = stand.post("/auto/uom/search", {"fields": ["id"], "limit": 1})["data"]
    product = stand.create("products", {"name": scope, "type": "service", "list_price": 700, "uom_id": unit["id"]})
    data = VIDEO.read_bytes()
    for position in range(2):
        name = f"synthetic-video-{position}.mp4"
        story = stand.create("moroz_story", {
            "name": f"Пример {position}", "description": "Синтетическое превью",
            "code": f"{scope}-{position}", "catalog_key": scope, "product_id": product,
        })
        example = stand.create("moroz_story_example", {"name": name, "story_id": story})
        info = {"name": name, "mimetype": "video/mp4", "size": len(data)}
        slot = stand.post("/attachments/uploads", info)["id"]
        stand.call(f"/attachments/uploads/{slot}", data, method="PATCH", extra_headers={
            "Content-Type": "application/octet-stream", "Upload-Offset": "0",
        })
        attachment = stand.create("attachments", {
            **info, "res_model": "moroz_story_example", "res_id": example,
            "upload_id": slot, "public": False, "folder": False,
        })
        stand.call(f"/auto/moroz_story_example/{example}", {"attachment_id": attachment}, method="PUT")


def verify(stand, scope, kind, event):
    channel, user, webhook, stamp = make_sale(stand, kind, event, token_hex(3), [], connector_only=True)
    row, = stand.search("moroz_channel", ["connector_id"], id=channel)
    connector = row["connector_id"]["id"]
    stand.call(f"/auto/moroz_channel/{channel}", {"catalog_key": scope}, method="PUT")
    stand.call(f"/moroz-orders/channels/{channel}/intake-mode", {"manual": True, "operator_id": 1}, method="PUT")
    source = event(1, user, stamp, "/start")
    assert stand.post(webhook, source)["ok"] and stand.post(webhook, source)["ok"]
    row, = stand.search("chat_external_chat", ["chat_id"], connector_id=connector)
    chat_id = row["chat_id"]["id"]
    assert not stand.search("leads", ["id"], connector_id=connector)
    messages = stand.call(f"/chats/{chat_id}/messages")["data"]
    sent, = [item for item in messages if "Галерея примеров" in item["body"]]
    assert not sent["send_failed"]
    link, = stand.search("chat_external_message", ["external_id"], message_id=sent["id"])
    external_id = link["external_id"]
    mid = int(external_id) if kind == "telegram" else external_id

    def callback(page, sender=user):
        key = f"moroz-gallery:{page}"
        if kind == "telegram":
            return {"callback_query": {"id": token_hex(5), "from": {"id": sender}, "data": key,
                                       "message": {"chat": {"id": user, "type": "private"}, "message_id": mid}}}
        return {"update_type": "message_callback",
                "callback": {"callback_id": token_hex(5), "user": {"user_id": sender}, "payload": key},
                "message": {"recipient": {"chat_id": user, "chat_type": "dialog"}, "body": {"mid": mid}}}

    def position():
        gallery, = stand.search("moroz_catalog_gallery", ["position"], message_id=sent["id"])
        return gallery["position"]

    assert position() == 0
    assert stand.post(webhook, callback(1, sender=user + 1))["ok"] and position() == 0
    next_page = callback(1)
    assert stand.post(webhook, next_page)["ok"] and position() == 1
    assert stand.post(webhook, next_page)["ok"] and position() == 1
    assert stand.post(webhook, callback(0))["ok"] and position() == 0
    assert len(stand.call(f"/chats/{chat_id}/messages")["data"]) == len(messages)
    order = callback("order")
    assert stand.post(webhook, order)["ok"] and stand.post(webhook, order)["ok"]
    history = stand.call(f"/chats/{chat_id}/messages")["data"]
    intent, = [item for item in history if item["body"].startswith("Хочу заказать видеопоздравление.")]
    assert intent["author"]["type"] == "partner" and f"({scope}-0)" in intent["body"]
    assert not stand.search("leads", ["id"], connector_id=connector)
    assert not stand.search("moroz_order", ["id"], channel_id=channel)
    print(f"{kind}: both page turns and one customer-authored intent, no automatic lead or order.")


if __name__ == "__main__":
    stand = Stand()
    scope = f"gallery-{token_hex(3)}"
    seed_stories(stand, scope)
    for kind, event in (("telegram", telegram), ("max_bot", max_bot)):
        verify(stand, scope, kind, event)
