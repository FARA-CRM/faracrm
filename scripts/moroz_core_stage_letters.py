"""Load an explicitly selected Core family archive into its verified chats on FARA 8951."""

import argparse
import json
import os
from pathlib import Path
from urllib.error import HTTPError

from moroz_core_stage import Fara


def stage_archive(api, archive, child_connector, parent_connector):
    base = "/moroz-letters/families"
    family = api.post(base, {
        "child": {"connector_id": child_connector, "external_key": archive["child_external_key"]},
        "parent": {"connector_id": parent_connector, "external_key": archive["parent_external_key"]},
        "approval_reference": archive["approval_reference"],
    })
    if family["state"] != "staged":
        raise ValueError("The destination family must be staged")
    endpoint = f"{base}/{family['id']}/history"
    imported = 0
    for batch in archive["batches"]:
        text_entries = [entry for entry in batch["entries"] if entry["kind"] != "video_note"]
        if text_entries:
            imported += api.post(endpoint, {"entries": text_entries})["imported"]
        for entry in batch["entries"]:
            if entry["kind"] == "video_note":
                imported += api.post(endpoint, {"entries": [entry]})["imported"]
    return family["id"], imported


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--child-connector", type=int, required=True)
    parser.add_argument("--parent-connector", type=int, required=True)
    args = parser.parse_args()
    token = os.environ.get("FARA_API_TOKEN")
    if not token:
        parser.exit(1, "Set FARA_API_TOKEN for a FARA system administrator.\n")
    try:
        archive = json.loads(args.archive.read_text(encoding="utf-8"))
        family_id, imported = stage_archive(Fara(token), archive, args.child_connector, args.parent_connector)
    except HTTPError as error:
        parser.exit(1, f"FARA returned HTTP {error.code}. The import can be retried after correction.\n")
    except (ValueError, KeyError, TypeError, OSError):
        parser.exit(1, "Could not load or import the archive. Check the input and destination.\n")
    print(f"FARA family {family_id}: imported {imported} entries.")
