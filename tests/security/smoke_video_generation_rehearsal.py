"""Use only the network-isolated video rehearsal. No provider calls are made."""

import base64
from contextlib import closing
import os
from pathlib import Path
import secrets
import time
from uuid import uuid4

import httpx

API = "http://127.0.0.1:8941/api"
FIXTURES = Path(__file__).parents[1] / "fixtures"
CORRUPT_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a0ioAAAAASUVORK5CYII="


def call(client, method, path, body=None, expected=200):
    kwargs = {"json": body} if body is not None else {}
    response = client.request(method, path, **kwargs)
    if response.status_code != expected:
        raise AssertionError(f"{method} {path}: expected {expected}, got {response.status_code} {response.text[:400]}")
    return response


def login(name, password):
    client = httpx.Client(base_url=API, timeout=20, trust_env=False)
    token = call(client, "POST", "/signin", {"login": name, "password": password}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client


def search(client, model, fields, filters, expected=200):
    response = call(client, "POST", f"/auto/{model}/search", {
        "fields": fields, "filter": filters, "limit": 20,
    }, expected)
    return response.json()["data"] if expected == 200 else None


def new_user(admin, role):
    name = f"video-test-{secrets.token_hex(4)}"
    password = secrets.token_urlsafe(15)
    source, = search(admin, "users", ["id"], [["login", "=", "admin"]])
    role_row, = search(admin, "roles", ["id"], [["code", "=", role]])
    result = call(admin, "POST", "/users/copy", {
        "source_user_id": source["id"], "name": name, "login": name,
        "copy_password": False, "copy_is_admin": False, "copy_roles": False, "copy_contacts": False,
    }).json()
    user_id = result["id"]
    call(admin, "POST", "/users/password_change", {"user_id": user_id, "password": password})
    call(admin, "PUT", f"/auto/users/{user_id}", {"role_ids": {"selected": [role_row["id"]]}})
    return login(name, password)


def main():
    png = (FIXTURES / "video-rehearsal.png").read_bytes()
    with closing(login("admin", os.environ["FARA_REHEARSAL_ADMIN_PASSWORD"])) as admin:
        before = {row["code"]: row for row in call(admin, "GET", "/apps/catalog").json()["apps"]}
        assert before["video_minimax"]["depends"] == ["video_generation"]
        assert before["video_kling"]["depends"] == ["video_generation"]
        if not before["video_minimax"]["installed"]:
            call(admin, "POST", "/apps/video_minimax/install")
            catalog = {row["code"]: row for row in call(admin, "GET", "/apps/catalog").json()["apps"]}
            assert catalog["video_generation"]["installed"]
            if not before["video_kling"]["installed"]:
                assert not catalog["video_kling"]["installed"]
                call(admin, "GET", "/video/kling/configuration", expected=404)
        if not before["video_kling"]["installed"]:
            call(admin, "POST", "/apps/video_kling/install")

        with closing(new_user(admin, "video_generation_operator")) as operator, closing(new_user(admin, "video_generation_viewer")) as viewer:
            ids = {}
            call(viewer, "GET", "/neurocreator/catalog", expected=403)
            models = {
                model["id"]
                for connector in call(operator, "GET", "/neurocreator/catalog").json()["connectors"]
                for model in connector["models"]
            }
            assert {"MiniMax-H3", "MiniMax-H3-Highspeed", "kling-3.0"} <= models
            for name, credentials in (
                ("minimax", {"api_key": "fixture-only-minimax"}),
                ("kling", {"access_key": "fixture-only-kling", "secret_key": "fixture-only-secret"}),
            ):
                prefix = f"/video/{name}"
                assert call(admin, "GET", prefix + "/configuration").json()["rehearsal"]
                call(operator, "PUT", prefix + "/configuration", credentials, expected=403)
                response = call(admin, "PUT", prefix + "/configuration", credentials)
                assert set(response.json()) == {"configured", "rehearsal"}
                assert not any(secret in response.text for secret in credentials.values())
                body = {
                    "request_id": str(uuid4()), "prompt": "A fictional paper boat",
                    "provider": name, "model": "kling-3.0" if name == "kling" else "MiniMax-H3-Highspeed",
                    "options": {"duration": 8, "audio": False},
                }
                if name == "kling":
                    body["frame_base64"] = base64.b64encode(png).decode()
                generation = "/neurocreator/generations"
                call(viewer, "POST", generation, body, expected=403)
                assert call(operator, "POST", prefix + "/check").json()["ok"]
                call(operator, "POST", generation, {**body, "options": {"resolution": "2K"}}, expected=422)
                call(operator, "POST", generation, {**body, "frame_base64": CORRUPT_PNG}, expected=422)
                receipt = call(operator, "POST", generation, body, expected=202).json()
                repeat = call(operator, "POST", generation, body, expected=202).json()
                assert receipt["id"] == repeat["id"]
                assert receipt["status"] in {"running", "done"}, receipt
                call(operator, "POST", generation, {**body, "options": {"duration": 9}}, expected=409)
                ids[name] = receipt["id"]

            columns = ["id", "status", "external_id", "model", "options"]
            filters = [["id", "in", list(ids.values())]]
            deadline = time.monotonic() + 85
            while time.monotonic() < deadline:
                jobs = search(operator, "video_generation", columns, filters)
                if len(jobs) == 2 and all(job["status"] == "done" for job in jobs):
                    break
                time.sleep(2)
            else:
                raise AssertionError(f"Jobs did not complete: {jobs}")
            assert all(job["external_id"].startswith("rehearsal-") for job in jobs)
            assert all(job["options"]["duration"] == 8 for job in jobs)
            assert search(viewer, "video_generation", columns, filters) == []
            assert len(search(admin, "video_generation", columns, filters)) == 2
            for name, job_id in ids.items():
                linked = [["res_model", "=", "video_generation"], ["res_id", "=", job_id]]
                attachments = search(operator, "attachments", ["id", "name", "public"], linked)
                assert len(attachments) == (2 if name == "kling" else 1)
                assert all(file["public"] is False for file in attachments)
                assert search(viewer, "attachments", ["id"], linked) == []
                video, = [file for file in attachments if file["name"] == "generation.mp4"]
                url = f"/attachments/{video['id']}"
                assert call(operator, "GET", url).content == (
                    FIXTURES / "video-rehearsal.mp4"
                ).read_bytes()
                call(viewer, "GET", url, expected=404)
                assert call(operator, "GET", url + "/content").content == (FIXTURES / "video-rehearsal.mp4").read_bytes()
                call(viewer, "GET", url + "/content", expected=404)
                if name == "kling":
                    frame, = [file for file in attachments if file["name"] == "first-frame.png"]
                    assert call(operator, "GET", f"/attachments/{frame['id']}").content == png
                print(f"{name}: generation {job_id}, idempotent submission, private files and RBAC verified")


if __name__ == "__main__":
    main()
