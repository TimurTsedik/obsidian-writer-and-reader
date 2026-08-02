#!/usr/bin/env python3
"""Read a Sales Assistant export folder without Sales Assistant.

The app claims your history stays yours. This is that claim, executable: point the
script at an export folder and it prints what is in there, or dumps the whole thing
as JSON for you to do something else with.

Standard library only, no install step, Python 3.7+.

    python3 sa_export.py /path/to/vault              # summary
    python3 sa_export.py /path/to/vault --client 42  # one client's timeline
    python3 sa_export.py /path/to/vault --json       # everything, as JSON

Format is documented in FORMAT.md. Schema version 1.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from dataclasses import dataclass, field, asdict
from typing import Any

KNOWN_SCHEMA = 1

# Front matter is a deliberately small subset of YAML: `key: scalar`, `key:` followed by
# an indented `- scalar` list, and nothing nested. Parsing it here rather than depending
# on PyYAML keeps this file runnable on any machine with Python and nothing else.
_KEY = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$")
_ITEM = re.compile(r"^\s+-\s+(.*)$")

_ESCAPES = {"\\": "\\", '"': '"', "n": "\n", "r": "\r", "t": "\t", "/": "/", "b": "\b", "f": "\f"}


def unquote(raw: str) -> Any:
    """Turn one front-matter scalar into a Python value."""
    raw = raw.strip()
    if raw == "" or raw == "null":
        return None
    if raw == "[]":
        return []
    if not (raw.startswith('"') and raw.endswith('"') and len(raw) >= 2):
        return raw  # unquoted: dates, numbers, bare words like `client`
    out, i, body = [], 0, raw[1:-1]
    while i < len(body):
        ch = body[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        nxt = body[i + 1] if i + 1 < len(body) else ""
        if nxt == "u" and i + 5 < len(body) + 1:
            out.append(chr(int(body[i + 2:i + 6], 16)))
            i += 6
        else:
            out.append(_ESCAPES.get(nxt, nxt))
            i += 2
    return "".join(out)


def split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """Return (front matter, body). Files without front matter yield an empty dict."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 3)
    if end == -1:
        return {}, text
    head, body = text[4:end + 1], text[end + 5:]

    meta: dict[str, Any] = {}
    pending_list_key: str | None = None
    for line in head.split("\n"):
        if not line.strip():
            continue
        item = _ITEM.match(line)
        if item and pending_list_key:
            meta[pending_list_key].append(unquote(item.group(1)))
            continue
        m = _KEY.match(line)
        if not m:
            continue
        key, rest = m.group(1), m.group(2)
        if rest.strip() == "":
            meta[key] = []
            pending_list_key = key
        else:
            meta[key] = unquote(rest)
            pending_list_key = None
    return meta, body.lstrip("\n")


def sections(body: str) -> dict[str, str]:
    """`## Heading` -> text under it. The `# Title` line is not a section."""
    out, current, buf = {}, None, []
    for line in body.split("\n"):
        if line.startswith("## "):
            if current is not None:
                out[current] = "\n".join(buf).strip()
            current, buf = line[3:].strip(), []
        elif current is not None:
            buf.append(line)
    if current is not None:
        out[current] = "\n".join(buf).strip()
    return out


def title(body: str) -> str:
    for line in body.split("\n"):
        if line.startswith("# "):
            return line[2:].strip()
    return ""


@dataclass
class Interaction:
    id: str
    client: str | None   # `client_<id>`, absent in files written before the key existed
    channel: str
    occurred_at: str | None
    direction: str | None
    title: str
    path: str
    sections: dict[str, str] = field(default_factory=dict)
    text: str = ""
    attachment: str | None = None


@dataclass
class Client:
    id: str
    name: str
    phones: list[str] = field(default_factory=list)
    whatsapp_number: str | None = None
    telegram_handle: str | None = None
    telegram_number: str | None = None
    next_reminder_at: str | None = None
    open_reminders: list[str] = field(default_factory=list)
    interactions: list[Interaction] = field(default_factory=list)


_LINK = re.compile(r"\]\(\.\./(Interactions/[^)]+)\)")
_EMBED = re.compile(r"!\[\[(Attachments/[^\]]+)\]\]")


class Vault:
    def __init__(self, root: pathlib.Path) -> None:
        self.root = root
        self.manifest: dict[str, Any] = {}
        self.clients: list[Client] = []
        self.orphans: list[Interaction] = []
        self.warnings: list[str] = []

    # -- loading ------------------------------------------------------------------

    def load(self) -> "Vault":
        self._read_manifest()
        by_path = self._read_interactions()
        self._read_clients(by_path)
        used = {i.path for c in self.clients for i in c.interactions}
        self.orphans = [i for p, i in sorted(by_path.items()) if p not in used]
        return self

    def _read_manifest(self) -> None:
        f = self.root / "manifest.json"
        if not f.is_file():
            self.warnings.append("no manifest.json — this may not be an export folder")
            return
        try:
            self.manifest = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            self.warnings.append(f"manifest.json is not valid JSON: {exc}")
            return
        version = self.manifest.get("schema_version")
        if version != KNOWN_SCHEMA:
            self.warnings.append(
                f"schema_version is {version}, this reader knows {KNOWN_SCHEMA} — "
                "reading anyway, some fields may be missing"
            )

    def _read_interactions(self) -> dict[str, Interaction]:
        out: dict[str, Interaction] = {}
        base = self.root / "Interactions"
        if not base.is_dir():
            return out
        for f in sorted(base.rglob("*.md")):
            meta, body = split_front_matter(f.read_text(encoding="utf-8"))
            rel = f.relative_to(self.root).as_posix()
            secs = sections(body)
            embed = _EMBED.search(body)
            # Text of a plain message or note is the body minus its heading; calls keep
            # their parts in sections instead.
            plain = "\n".join(l for l in body.split("\n") if not l.startswith("#")).strip()
            out[rel] = Interaction(
                id=str(meta.get("id") or f.stem),
                client=meta.get("client"),
                channel=str(meta.get("channel") or "unknown"),
                occurred_at=meta.get("occurred_at"),
                direction=meta.get("direction"),
                title=title(body),
                path=rel,
                sections=secs,
                text="" if secs else plain,
                attachment=embed.group(1) if embed else None,
            )
        return out

    def _read_clients(self, by_path: dict[str, Interaction]) -> None:
        base = self.root / "Clients"
        if not base.is_dir():
            self.warnings.append("no Clients/ folder")
            return
        for f in sorted(base.glob("*.md")):
            meta, body = split_front_matter(f.read_text(encoding="utf-8"))
            secs = sections(body)
            reminders = [
                line[6:].strip()
                for line in secs.get("Открытые напоминания", "").split("\n")
                if line.startswith("- [ ] ")
            ]
            client = Client(
                id=str(meta.get("id") or f.stem),
                name=str(meta.get("name") or ""),
                phones=[p for p in (meta.get("phones") or []) if p],
                whatsapp_number=meta.get("whatsapp_number"),
                telegram_handle=meta.get("telegram_handle"),
                telegram_number=meta.get("telegram_number"),
                next_reminder_at=meta.get("next_reminder_at"),
                open_reminders=reminders,
            )
            # Two ways to know whose interaction this is, and the file's own `client`
            # key is the one that survives being moved around inside a vault. The
            # history list is the fallback for files written before that key existed.
            owned = [i for i in by_path.values() if i.client == client.id]
            seen = {i.path for i in owned}
            for rel in _LINK.findall(secs.get("История", "")):
                found = by_path.get(rel)
                if found is None:
                    self.warnings.append(f"{client.id}: history points at missing {rel}")
                elif found.client is not None and found.client != client.id:
                    # The file says one owner, a different client's history claims it.
                    # Believe the file and say so rather than silently double-count.
                    self.warnings.append(
                        f"{rel}: says {found.client}, but {client.id} lists it in История"
                    )
                elif found.path not in seen:
                    owned.append(found)
                    seen.add(found.path)
            owned.sort(key=lambda i: (i.occurred_at or ""), reverse=True)
            client.interactions = owned
            self.clients.append(client)

    # -- output -------------------------------------------------------------------

    def as_dict(self) -> dict[str, Any]:
        return {
            "manifest": self.manifest,
            "clients": [asdict(c) for c in self.clients],
            "orphan_interactions": [asdict(i) for i in self.orphans],
            "warnings": self.warnings,
        }


def print_summary(v: Vault) -> None:
    tz = v.manifest.get("export_timezone", "?")
    total = sum(len(c.interactions) for c in v.clients)
    audio = sum(1 for c in v.clients for i in c.interactions if i.attachment)
    named = sum(1 for c in v.clients for i in c.interactions if i.client)
    print(f"vault:        {v.root}")
    print(f"schema:       {v.manifest.get('schema_version', '?')}   timezone: {tz}")
    print(f"clients:      {len(v.clients)}")
    print(f"interactions: {total}  (with audio: {audio}, orphaned: {len(v.orphans)})")
    if total:
        print(f"              {named} of them name their client in the file itself")
    print()
    for c in v.clients:
        num = c.phones[0] if c.phones else "—"
        print(f"  {c.id:<14} {c.name:<26} {num:<20} {len(c.interactions)} interactions")
    for w in v.warnings:
        print(f"\n  ! {w}", file=sys.stderr)


def print_client(v: Vault, wanted: str) -> int:
    key = wanted if wanted.startswith("client_") else f"client_{wanted}"
    match = next((c for c in v.clients if c.id == key), None)
    if match is None:
        print(f"no client {key} in this vault", file=sys.stderr)
        return 1
    print(f"# {match.name}   [{match.id}]")
    if match.phones:
        print("  phones: " + ", ".join(match.phones))
    for label, value in (("whatsapp", match.whatsapp_number),
                         ("telegram", match.telegram_handle or match.telegram_number)):
        if value:
            print(f"  {label}: {value}")
    if match.open_reminders:
        print("\n  open reminders:")
        for r in match.open_reminders:
            print(f"    - {r}")
    print("\n  history:")
    for i in match.interactions:
        when = (i.occurred_at or "")[:16].replace("T", " ")
        mark = " [audio]" if i.attachment else ""
        print(f"    {when}  {i.channel:<9}{mark}")
        for name, text in i.sections.items():
            first = text.split("\n")[0]
            print(f"        {name}: {first[:78]}")
        if i.text:
            print(f"        {i.text.split(chr(10))[0][:78]}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Read a Sales Assistant export folder.")
    ap.add_argument("vault", type=pathlib.Path, help="folder the app exported into")
    ap.add_argument("--client", help="show one client's timeline (id, with or without client_)")
    ap.add_argument("--json", action="store_true", help="dump everything as JSON")
    args = ap.parse_args()

    if not args.vault.is_dir():
        print(f"not a folder: {args.vault}", file=sys.stderr)
        return 2

    vault = Vault(args.vault).load()
    if args.json:
        json.dump(vault.as_dict(), sys.stdout, ensure_ascii=False, indent=1)
        print()
        return 0
    if args.client:
        return print_client(vault, args.client)
    print_summary(vault)
    return 0


if __name__ == "__main__":
    sys.exit(main())
