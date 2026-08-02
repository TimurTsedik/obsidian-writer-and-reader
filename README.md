# Sales Assistant export format

[Sales Assistant](https://sales-assistant.app) is an Android app that keeps a
salesperson's client history — calls, transcripts, notes, messages — on the phone and
nowhere else. It has no server.

An app with no server has to answer an awkward question: what happens to your history
when the app is gone? Its answer is an export to plain Markdown, into a folder you pick.
This repository is that answer, written down and made executable:

- **[FORMAT.md](FORMAT.md)** — exactly what the app writes, field by field.
- **[sa_export.py](sa_export.py)** — a reader for it. Standard library only, no install.
- **[sample/](sample/)** — a small export folder to try it on.

The point is not the code, which is small. The point is that *"your data stays yours"*
becomes something you can check instead of something you have to believe.

## Try it

```
python3 sa_export.py sample
python3 sa_export.py sample --client 42
python3 sa_export.py sample --json
```

Then point it at your own export folder.

```
vault:        sample
schema:       1   timezone: Europe/Moscow
clients:      1
interactions: 3  (with audio: 1, orphaned: 0)

  client_42      Иван Петров                +7 999 000-00-00     3 interactions
```

Requires Python 3.9 or newer. Nothing else — no pip, no virtualenv, no YAML library.

## What the format looks like

```
<folder you chose>/
├── manifest.json
├── Clients/client_<id>.md
├── Interactions/<YYYY>/<MM>/interaction_<id>.md
├── Attachments/recording_<id>.<ext>
└── Runs/<epochMillis>-<audio|noaudio>
```

Every note is Markdown with YAML front matter, so the folder opens as an Obsidian vault
and reads as plain text in anything else. [FORMAT.md](FORMAT.md) has the details, including
the one thing that surprises readers: interaction files do not name their client, so the
client-to-interaction index has to be built from the client files.

## Tests

```
python3 test_format.py
```

Most of it is front-matter escaping. The app quotes every user-supplied value always,
because real client names contain `#`, colons, and words YAML would otherwise read as
booleans or dates — `ACME #1`, `True`, `2026-07-23`, `1:30`. The reader has to unquote
all of that back, and that is what the tests hold in place.

## Scope

This repository covers the export format only. The app itself is closed source.

If you find a case the reader gets wrong, or an export the format document does not
describe, open an issue — a format that only its author can read is not much of a promise.

## Licence

MIT. See [LICENSE](LICENSE).
