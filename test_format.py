#!/usr/bin/env python3
"""Checks the reader against the things the app actually writes.

Run: python3 test_format.py

The interesting cases are all in the front matter. The app quotes every user-supplied
scalar always, precisely because client names contain `#`, colons, and words YAML would
otherwise read as booleans or dates — so the reader has to unquote all of them back.
"""

from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from sa_export import Vault, split_front_matter, unquote  # noqa: E402

FAILURES = []


def check(label, got, want):
    if got != want:
        FAILURES.append(f"{label}: got {got!r}, wanted {want!r}")


# --- scalars the app can produce -------------------------------------------------

check("comment-looking name", unquote('"ACME #1"'), "ACME #1")
check("boolean-looking name", unquote('"True"'), "True")
check("date-looking name", unquote('"2026-07-23"'), "2026-07-23")
check("sexagesimal-looking", unquote('"1:30"'), "1:30")
check("inner quotes", unquote(r'"ООО \"Ромашка\""'), 'ООО "Ромашка"')
check("newline escape", unquote(r'"строка\nвторая"'), "строка\nвторая")
check("tab escape", unquote(r'"таб\tтут"'), "таб\tтут")
check("backslash escape", unquote(r'"обратный\\слэш"'), "обратный\\слэш")
check("unicode escape", unquote(r'"звонок"'), "звонок" + chr(7))
check("null", unquote("null"), None)
check("empty list", unquote("[]"), [])
check("bare word", unquote("client"), "client")

# --- front matter as a whole ------------------------------------------------------

meta, body = split_front_matter(
    '---\ntype: client\nname: "ACME #1"\nphones:\n  - "+7 1"\n  - "+7 2"\n'
    "whatsapp_number: null\n---\n\n# ACME\n"
)
check("list of two", meta.get("phones"), ["+7 1", "+7 2"])
check("null key", meta.get("whatsapp_number"), None)
check("quoted name", meta.get("name"), "ACME #1")
check("body starts after front matter", body.startswith("# ACME"), True)

meta2, _ = split_front_matter("---\nphones: []\n---\n\n# x\n")
check("empty list key", meta2.get("phones"), [])

check("no front matter", split_front_matter("# just a heading\n")[0], {})

# --- the sample vault -------------------------------------------------------------

sample = pathlib.Path(__file__).parent / "sample"
if sample.is_dir():
    v = Vault(sample).load()
    check("sample warnings", v.warnings, [])
    check("sample clients", len(v.clients), 1)
    client = v.clients[0]
    check("sample name", client.name, "Иван Петров")
    check("sample interactions", len(client.interactions), 3)
    check("sample orphans", len(v.orphans), 0)
    check("sample reminders", client.open_reminders, ["Написать"])
    call = client.interactions[0]
    check("call channel", call.channel, "call")
    check("call attachment", call.attachment, "Attachments/recording_11.m4a")
    check("call has transcript section", "Расшифровка" in call.sections, True)
    note = client.interactions[2]
    check("note text", note.text, "Предложил скидку.")
else:
    FAILURES.append("sample/ folder is missing")

# --- the `client` key ------------------------------------------------------------

import tempfile  # noqa: E402


def build_vault(root: pathlib.Path, client_md: str, interactions: dict[str, str]) -> None:
    (root / "Clients").mkdir(parents=True)
    (root / "Interactions/2026/08").mkdir(parents=True)
    (root / "manifest.json").write_text(
        '{"schema_version": 1, "source_database_id": "t", "export_timezone": "UTC"}',
        encoding="utf-8",
    )
    (root / "Clients/client_1.md").write_text(client_md, encoding="utf-8")
    for name, text in interactions.items():
        (root / "Interactions/2026/08" / name).write_text(text, encoding="utf-8")


CLIENT_EMPTY_HISTORY = (
    "---\ntype: client\nid: client_1\nname: \"A\"\nphones: []\n---\n\n# A\n\n## История\n\n"
)


def interaction(num: int, client: str | None) -> str:
    owner = f"client: {client}\n" if client else ""
    return (
        f"---\ntype: interaction\nid: interaction_{num}\n{owner}channel: note\n"
        f"occurred_at: 2026-08-0{num}T10:00:00+00:00\n---\n\n# Заметка\n\nтекст\n"
    )


with tempfile.TemporaryDirectory() as tmp:
    # the key alone is enough: history is empty, yet the file finds its client
    root = pathlib.Path(tmp) / "by-key"
    build_vault(root, CLIENT_EMPTY_HISTORY, {"interaction_1.md": interaction(1, "client_1")})
    v = Vault(root).load()
    check("client key attributes without history", len(v.clients[0].interactions), 1)
    check("nothing orphaned when key present", len(v.orphans), 0)

with tempfile.TemporaryDirectory() as tmp:
    # no key: the history list is still followed, so old vaults keep working
    root = pathlib.Path(tmp) / "by-history"
    client = CLIENT_EMPTY_HISTORY + "- [1 августа — заметка](../Interactions/2026/08/interaction_1.md)\n"
    build_vault(root, client, {"interaction_1.md": interaction(1, None)})
    v = Vault(root).load()
    check("history still attributes a keyless file", len(v.clients[0].interactions), 1)
    check("keyless file is not orphaned", len(v.orphans), 0)

with tempfile.TemporaryDirectory() as tmp:
    # both name it: counted once, not twice
    root = pathlib.Path(tmp) / "both"
    client = CLIENT_EMPTY_HISTORY + "- [1 августа — заметка](../Interactions/2026/08/interaction_1.md)\n"
    build_vault(root, client, {"interaction_1.md": interaction(1, "client_1")})
    v = Vault(root).load()
    check("key and history agree: counted once", len(v.clients[0].interactions), 1)

with tempfile.TemporaryDirectory() as tmp:
    # they disagree: the file wins and the reader says so instead of double-counting
    root = pathlib.Path(tmp) / "conflict"
    client = CLIENT_EMPTY_HISTORY + "- [1 августа — заметка](../Interactions/2026/08/interaction_1.md)\n"
    build_vault(root, client, {"interaction_1.md": interaction(1, "client_9")})
    v = Vault(root).load()
    check("conflicting owner is not claimed", len(v.clients[0].interactions), 0)
    check("conflict is reported", any("says client_9" in w for w in v.warnings), True)
    check("conflicting file shows as orphan", len(v.orphans), 1)


if FAILURES:
    print("FAILED")
    for f in FAILURES:
        print("  " + f)
    sys.exit(1)
print("all checks passed")
