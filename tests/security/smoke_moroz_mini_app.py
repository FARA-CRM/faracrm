"""Exercise the Mini App order list with synthetic connector identities on 8951."""

import argparse
from hashlib import sha256
import hmac
import json
from pathlib import Path
from secrets import token_hex
import time
from urllib.parse import urlencode

from smoke_moroz_chat_intake import Stand, expect_error, max_bot, telegram
from smoke_moroz_migration import make_sale

ROUTE = "/moroz-orders/mini-app"


def seed(stand):
    config = {}
    for platform, kind, event in (("telegram", "telegram", telegram), ("max", "max_bot", max_bot)):
        channel, user, webhook, stamp = make_sale(stand, kind, event, token_hex(3), [], connector_only=True)
        assert stand.post(webhook, event(1, user, stamp, "/video"))["ok"]
        order, = stand.search("moroz_order", ["sale_id"], channel_id=channel)
        config[platform] = {"channel_id": channel, "user": user, "sale_id": order["sale_id"]["id"],
                            "key_hex": token_hex(32)}
    return config


def sign(key, user, *, age=0):
    fields = {"user": json.dumps({"id": user}), "auth_date": str(int(time.time()) - age)}
    canonical = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    return urlencode({**fields, "hash": hmac.new(bytes.fromhex(key), canonical.encode(), sha256).hexdigest()})


def verify(config):
    guest = Stand.__new__(Stand)
    from urllib.request import build_opener
    guest.opener = build_opener()
    guest.token = None
    for platform, slot in config.items():
        key = slot["key_hex"]
        data = {"platform": platform, "init_data": sign(key, slot["user"])}
        orders = guest.post(ROUTE, data)["orders"]
        assert orders == [{"id": str(slot["sale_id"]), "story": "Новый заказ",
                           "status": "Выберите сюжет", "action": None}], orders
        assert guest.post(ROUTE, {**data, "init_data": sign(key, slot["user"] + 1)}) == {"orders": []}
        expect_error(401, lambda: guest.post(ROUTE, {**data, "init_data": sign(key, slot["user"], age=4000)}))
        expect_error(401, lambda: guest.post(ROUTE, {**data, "init_data": data["init_data"] + "&hash=0"}))
        other = "max" if platform == "telegram" else "telegram"
        expect_error(401, lambda: guest.post(ROUTE, {**data, "platform": other}))
        expect_error(422, lambda: guest.post(ROUTE, {**data, "action": "start"}))
        print(f"{platform}: own order visible, no cross-user or cross-platform access")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--seed", action="store_true")
    args = parser.parse_args()
    if args.seed:
        args.fixture.write_text(json.dumps(seed(Stand())), encoding="utf-8")
    else:
        verify(json.loads(args.fixture.read_text(encoding="utf-8")))
