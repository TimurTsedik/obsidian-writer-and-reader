#!/usr/bin/env python3
"""Checks the reader against the things the app actually writes.

Run: python3 test_format.py

The interesting cases are all in the front matter. The app quotes every user-supplied
scalar always, precisely because client names contain `#`, colons, and words YAML would
otherwise read as booleans or dates — so the reader has to unquote all of them back.
"""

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

if FAILURES:
    print("FAILED")
    for f in FAILURES:
        print("  " + f)
    sys.exit(1)
print("all checks passed")
