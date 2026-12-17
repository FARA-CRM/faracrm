"""Verify the separate child-letter registry on isolated FARA 8951."""

from base64 import b64encode
from secrets import token_hex
from urllib.request import Request, urlopen

from smoke_moroz_chat_intake import BASE, Stand, expect_error, telegram
from smoke_moroz_migration import VIDEO, make_sale


def route(stand):
    channel, account, webhook, stamp = make_sale(
        stand, "telegram", telegram, token_hex(3), [], connector_only=True,
    )
    assert stand.post(webhook, telegram(1, account, stamp, "Синтетическое письмо"))["ok"]
    row, = stand.search("moroz_channel", ["connector_id"], id=channel)
    restored = stand.post("/moroz-orders/migration/restore-telegram-route", {
        "channel_id": channel, "external_chat_key": str(account),
    })
    return {"connector_id": row["connector_id"]["id"], "external_key": str(account)}, webhook, stamp, restored["chat_id"]


if __name__ == "__main__":
    stand = Stand()
    stand.post("/apps/moroz_letters/install", {})
    child, child_webhook, child_stamp, child_chat = route(stand)
    parent, parent_webhook, parent_stamp, parent_chat = route(stand)
    base = "/moroz-letters/families"
    data = {"child": child, "parent": parent, "approval_reference": "synthetic verified family"}
    expect_error(409, lambda: stand.post(base, {**data, "parent": {**parent, "external_key": "1"}}))
    expect_error(409, lambda: stand.post(base, {**data, "parent": child}))
    staged = stand.post(base, data)
    assert staged["state"] == "staged" and stand.post(base, data) == staged
    expect_error(409, lambda: stand.post(base, {**data, "approval_reference": "contradicting reference"}))
    expect_error(409, lambda: stand.post(base, {**data, "child": parent, "parent": child}))
    history_url = f"{base}/{staged['id']}/history"
    archive = {"entries": [
        {"message_id": 80, "timestamp": 1700000000, "direction": "incoming", "kind": "text", "text": "Архив письма"},
        {"message_id": 81, "timestamp": 1700000010, "direction": "outgoing", "kind": "video_note",
         "file": b64encode(VIDEO.read_bytes()).decode()},
    ]}
    assert stand.post(history_url, archive) == {"chat_id": child_chat, "imported": 2}
    assert stand.post(history_url, archive) == {"chat_id": child_chat, "imported": 0}
    assert not stand.search("moroz_letter_delivery", ["id"], family_id=staged["id"])
    archived = stand.call(f"/chats/{child_chat}/messages")["data"]
    page = stand.call(f"/chats/{child_chat}/messages?limit=1")["data"]
    assert len(page) == 1
    older = stand.call(f"/chats/{child_chat}/messages?limit=1&before_id={page[0]['id']}")["data"]
    assert len(older) == 1 and older[0]["id"] < page[0]["id"]
    assert sum(line["body"] == "Архив письма" for line in archived) == 1
    video, = [file for line in archived for file in line["attachments"]]
    archived_video_id = video["id"]
    private, = stand.search("attachments", ["public", "mimetype"], id=video["id"])
    assert not private["public"] and private["mimetype"] == "video/mp4"
    preview = f"{BASE}/attachments/{archived_video_id}/content/preview"
    expect_error(401, lambda: urlopen(preview, timeout=5))
    with stand.opener.open(Request(preview, headers={"Range": "bytes=0-63"}), timeout=5) as response:
        assert response.status == 206 and response.headers["Content-Type"] == "video/mp4"
        assert response.headers["Content-Range"] == f"bytes 0-63/{VIDEO.stat().st_size}"
        assert response.read() == VIDEO.read_bytes()[:64]
    approval = f"{base}/{staged['id']}/approve"
    expect_error(409, lambda: stand.post(approval, {"approval_reference": "different"}))
    stand.post(child_webhook, telegram(2, int(child["external_key"]), child_stamp, "Письмо до подтверждения"))
    assert not stand.search("moroz_letter_delivery", ["id"], family_id=staged["id"])
    assert stand.post(approval, {"approval_reference": data["approval_reference"]})["state"] == "approved"

    assert stand.post(child_webhook, telegram(80, int(child["external_key"]), child_stamp, "Архив письма"))["ok"]
    assert not stand.search("moroz_letter_delivery", ["id"], family_id=staged["id"])
    letter = telegram(3, int(child["external_key"]), child_stamp, "Тестовое письмо")
    assert stand.post(child_webhook, letter)["ok"] and stand.post(child_webhook, letter)["ok"]
    first, = stand.search("moroz_letter_delivery", ["target_message_id", "state", "direction"], family_id=staged["id"])
    assert first["state"] == "sent" and first["direction"] == "to_parent", first
    summary = stand.call(f"/chats/{parent_chat}/messages")["data"]
    assert sum("Тестовое письмо" in item["body"] for item in summary) == 1
    link, = stand.search("chat_external_message", ["external_id"], message_id=first["target_message_id"]["id"])
    assert stand.post(parent_webhook, telegram(2, int(parent["external_key"]), parent_stamp, "Обычное сообщение"))["ok"]
    assert len(stand.search("moroz_letter_delivery", ["id"], family_id=staged["id"])) == 1
    reply = telegram(3, int(parent["external_key"]), parent_stamp, "Тестовый ответ")
    reply["message"]["reply_to_message"] = {"message_id": int(link["external_id"])}
    assert stand.post(parent_webhook, reply)["ok"] and stand.post(parent_webhook, reply)["ok"]
    results = stand.search("moroz_letter_delivery", ["state", "direction"], family_id=staged["id"])
    assert {(item["state"], item["direction"]) for item in results} == {("sent", "to_parent"), ("sent", "to_child")}
    assert len(results) == 2
    assert sum("Тестовый ответ" in item["body"] for item in stand.call(f"/chats/{child_chat}/messages")["data"]) == 1
    photo = telegram(4, int(child["external_key"]), child_stamp, photo=True)
    photo["message"]["caption"] = "Тестовое фото"
    assert stand.post(child_webhook, photo)["ok"] and stand.post(child_webhook, photo)["ok"]
    target, = [message for message in stand.call(f"/chats/{parent_chat}/messages")["data"]
               if "Тестовое фото" in message["body"]]
    image, = target["attachments"]
    assert image["mimetype"] == "image/png" and not target["send_failed"]
    note = telegram(4, int(parent["external_key"]), parent_stamp)
    note["message"]["video_note"] = {"file_id": "letter-note", "length": 128, "duration": 1}
    note["message"]["reply_to_message"] = {"message_id": int(link["external_id"])}
    assert stand.post(parent_webhook, note)["ok"] and stand.post(parent_webhook, note)["ok"]
    results = stand.search("moroz_letter_delivery", ["target_message_id", "state", "direction"], family_id=staged["id"])
    assert len(results) == 4 and all(item["state"] == "sent" for item in results), results
    child_notes = [message for message in stand.call(f"/chats/{child_chat}/messages")["data"]
                   if message["author"]["type"] == "user" and any(a["mimetype"] == "video/mp4" and a["id"] != archived_video_id for a in message["attachments"])]
    assert len(child_notes) == 1 and not child_notes[0]["send_failed"]
    video, = child_notes[0]["attachments"]
    stored, = stand.search("attachments", ["public"], id=video["id"])
    assert not stored["public"]
    print("Approved family: text, photo and video note delivered once through synthetic Telegram connectors.")


    revoked = stand.post(f"{base}/{staged['id']}/revoke", {})
    assert revoked["state"] == "revoked"
    expect_error(409, lambda: stand.post(approval, {"approval_reference": data["approval_reference"]}))
    stand.post(child_webhook, telegram(5, int(child["external_key"]), child_stamp, "После отзыва"))
    assert len(stand.search("moroz_letter_delivery", ["id"], family_id=staged["id"])) == 4

    invited, invite_webhook, invite_stamp, invite_chat = route(stand)
    invite = stand.post("/moroz-letters/invites", {"child": invited, "parent": parent})
    tag = invite["start_parameter"]
    token = tag.removeprefix("child_")
    parent_count = len(stand.call(f"/chats/{parent_chat}/messages")["data"])
    wrong_user = int(invited["external_key"]) + 200000000
    assert stand.post(invite_webhook, telegram(2, wrong_user, invite_stamp, f"/family {token}"))["ok"]
    assert stand.post(invite_webhook, telegram(2, int(invited["external_key"]), invite_stamp, f"/start {tag}"))["ok"]
    assert any("После подтверждения" in line["body"] for line in stand.call(f"/chats/{invite_chat}/messages")["data"])
    assert stand.post(invite_webhook, telegram(3, int(invited["external_key"]), invite_stamp, "До согласия"))["ok"]
    assert len(stand.call(f"/chats/{parent_chat}/messages")["data"]) == parent_count
    assert stand.post(invite_webhook, telegram(4, int(invited["external_key"]), invite_stamp, f"/family {token}"))["ok"]
    assert any("Привязка подтверждена" in line["body"] for line in stand.call(f"/chats/{invite_chat}/messages")["data"])
    assert stand.post(invite_webhook, telegram(5, int(invited["external_key"]), invite_stamp, "После согласия"))["ok"]
    assert len(stand.call(f"/chats/{parent_chat}/messages")["data"]) == parent_count + 1
    assert stand.post(invite_webhook, telegram(6, int(invited["external_key"]), invite_stamp, f"/family {token}"))["ok"]
    history = stand.call(f"/chats/{invite_chat}/messages")["data"]
    assert sum("Привязка подтверждена" in line["body"] for line in history) == 1
    assert any("Приглашение недоступно" in line["body"] for line in history)
    print("Single-use invitation confirmed by the intended child only; revoked family stopped relaying letters.")
