# Sales Assistant export format

This document describes exactly what the [Sales Assistant](https://sales-assistant.app)
Android app writes when you tap *Export to Obsidian* — it is the specification the writer
inside the app follows, and the one this repository's reader implements. The point of writing it down is
simple: your history should stay readable without the app that produced it, and without
taking anyone's word for it.

Schema version described here: **1** (`schema_version` in `manifest.json`).

---

## Layout

```
<folder you chose>/
├── manifest.json
├── Clients/
│   └── client_<id>.md
├── Interactions/
│   └── <YYYY>/<MM>/interaction_<id>.md
├── Attachments/
│   └── recording_<id>.<ext>
└── Runs/
    └── <epochMillis>-<audio|noaudio>
```

Everything is UTF-8. Every `.md` file is plain Markdown with YAML front matter, which is
what makes the folder an Obsidian vault as well as a pile of text files.

### `manifest.json`

Written once, when the folder is first used. Its presence is how the app tells "my export
folder" from "some folder of yours" — if the folder is not empty and has no manifest, the
app refuses to write rather than guess.

```json
{
  "schema_version": 1,
  "source_database_id": "<opaque id of the database this vault belongs to>",
  "export_timezone": "Europe/Moscow"
}
```

`export_timezone` matters when reading: all local dates and the `<YYYY>/<MM>` folders are
computed in that zone, not in yours.

### `Runs/`

Empty marker files named `<epochMillis>-<audio|noaudio>`. The app reads the *names* to
learn when the last successful run finished and whether it copied audio; nothing is stored
inside. A reader can ignore this folder entirely — it exists so exports can be incremental.

---

## `Clients/client_<id>.md`

```markdown
---
type: client
id: client_42
name: "Иван Петров"
phones:
  - "+7 999 000-00-00"
whatsapp_number: "+79990000000"
telegram_handle: "@ivan"
telegram_number: null
next_reminder_at: 2026-08-03T10:00:00+03:00
---

# Иван Петров

## Открытые напоминания

- [ ] Написать

## История

- [2 августа — звонок](../Interactions/2026/08/interaction_7.md)
- [1 августа — заметка](../Interactions/2026/08/interaction_5.md)
```

**Front matter**

| Key | Type | Notes |
|---|---|---|
| `type` | string | always `client` |
| `id` | string | `client_<numeric id>` |
| `name` | string | always double-quoted |
| `phones` | list of strings | `[]` when there are none |
| `whatsapp_number` | string or `null` | |
| `telegram_handle` | string or `null` | the `@name`, if known |
| `telegram_number` | string or `null` | kept apart from the handle on purpose — a phone number is not a username |
| `next_reminder_at` | ISO-8601 with offset, or `null` | earliest open reminder |

Every user-supplied scalar is double-quoted **always**, never "only when it looks
dangerous". Client names really do contain `#`, `:` and things that read as YAML booleans
or dates. Escaping is the JSON-compatible subset: `\\`, `\"`, `\n`, `\r`, `\t`, and
`\uXXXX` for other control characters.

**Body** — `# <name>`, then an optional `## Открытые напоминания` checklist, then
`## История`: one line per interaction, newest first, each a relative link into
`Interactions/`.

---

## `Interactions/<YYYY>/<MM>/interaction_<id>.md`

Year and month come from `occurred_at` rendered in `export_timezone`.

**Front matter**

| Key | Type | Notes |
|---|---|---|
| `type` | string | always `interaction` |
| `id` | string | `interaction_<numeric id>` |
| `client` | string | `client_<numeric id>` — whose interaction this is. **Absent in files written before this key existed**; see below. |
| `channel` | string | `call`, `debrief`, `whatsapp`, `telegram`, `sms`, `note` |
| `direction` | string | **messages only**: `incoming` or `outgoing` |
| `occurred_at` | ISO-8601 with offset | |

The body depends on `channel`.

### `call` and `debrief`

`call` is a recorded phone conversation; `debrief` is a voice summary the user dictated
after one.

```markdown
# Звонок — 2 августа 2026, 09:17

## Итог (записан пользователем)

Договорились созвониться завтра в три.

## Расшифровка

…full transcript text…

## Запись

![[Attachments/recording_11.m4a]]
```

All three sections are optional and appear in that order. A call with no transcript and no
audio is a perfectly ordinary file — the text is what the archive is for.

### `whatsapp`, `telegram`, `sms`

```markdown
# WhatsApp — 2 августа 2026, 09:15

Добрый день, когда вам удобно созвониться?
```

A voice message instead carries the line `Голосовое сообщение.`, then optional
`## Расшифровка` and `## Запись` sections.

A *call attempt* through a messenger uses the messenger's own `channel` value and says so
in the body:

```markdown
# Звонок WhatsApp — 2 августа 2026, 09:20

Звонок через мессенджер не записывается.

## Ваш итог

Не дозвонился, написал.
```

### `note`

```markdown
# Заметка — 1 августа 2026, 12:02

Предложил скидку.
```

---

## `Attachments/`

`recording_<id>.<ext>` — the audio file, copied verbatim, extension preserved. Referenced
from interaction files with Obsidian's embed syntax `![[Attachments/recording_<id>.<ext>]]`.

Attachments are only written when the user turns audio on for the export. Without them the
Markdown is still complete; only the embed section is absent.

---

## Reading the vault: one thing to know

Interaction files carry a `client` key naming their owner, and client files carry a
`## История` list pointing the other way. Either direction answers "whose interaction is
this" — but only for files written since the `client` key was added.

**Older files do not have it.** Export is incremental: a note that has not changed is not
rewritten, so a vault that was exported before the key existed keeps files without it
until something makes them change. This is why `schema_version` did not go up — adding a
key breaks nothing, and a reader that copes with it missing reads both generations.

`sa_export.py` uses `client` when it is there and falls back to the `## История` index
when it is not. If neither names an owner, the interaction is reported as an orphan.

---

## Stability

`schema_version` is bumped when the layout or the front-matter keys change in a way that
would break a reader. Adding an optional key is not such a change: `client` arrived
without a version bump, precisely because a reader that ignores it still works and a
reader that wants it must handle its absence anyway. A reader should refuse, or at least warn, on a version it does not
know — this one warns and keeps going, because unknown-but-newer is usually still readable.
