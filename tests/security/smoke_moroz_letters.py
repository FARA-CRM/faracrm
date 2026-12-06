"""Verify the separate child-letter registry on isolated FARA 8951."""

from secrets import token_hex

from smoke_moroz_chat_intake import Stand, expect_error, telegram
from smoke_moroz_migration import make_sale


def route(stand):
    channel, account, webhook, stamp = make_sale(
        stand, "telegram", telegram, token_hex(3), [], connector_only=True,
    )
    assert stand.post(webhook, telegram(1, account, stamp, "Синтетическое письмо"))["ok"]
    row, = stand.search("moroz_channel", ["connector_id"], id=channel)
    return {"connector_id": row["connector_id"]["id"], "external_key": str(account)}


if __name__ == "__main__":
    stand = Stand()
    stand.post("/apps/moroz_letters/install", {})
    child, parent = route(stand), route(stand)
    base = "/moroz-letters/families"
    data = {"child": child, "parent": parent, "approval_reference": "synthetic verified family"}
    expect_error(409, lambda: stand.post(base, {**data, "parent": {**parent, "external_key": "1"}}))
    expect_error(409, lambda: stand.post(base, {**data, "parent": child}))
    staged = stand.post(base, data)
    assert staged["state"] == "staged" and stand.post(base, data) == staged
    expect_error(409, lambda: stand.post(base, {**data, "approval_reference": "contradicting reference"}))
    expect_error(409, lambda: stand.post(base, {**data, "child": parent, "parent": child}))
    print("Family link staged once; unverified, inverted and conflicting links denied.")
