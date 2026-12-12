# Docs

## Connect an open document

Open the document in Microsoft Word on Windows. In desktop Chat, choose **Connect Microsoft Word…** in the Docs plugin and confirm the name. Switching windows keeps the original document bound. Bring it back to the front to edit. Disconnect before switching documents. Reconnect after closing the document, restarting the host or 30 minutes of inactivity.

This connection requires a host with a Node.js runtime, the local document provider protocol and Windows PowerShell 5.1. No Python interpreter, account or network connection is required for Word automation. The plugin attaches only on connect. The host confirms the name and binds the document to a chat. Requested text and review previews may be shared with the selected model.

The app-only `document_provider` tool supports describe, connect, read, edit, apply and disconnect. Hosts supporting the optional apply action receive the plugin's operation list with the first page of each read. Older hosts can read and use plain-text edits. Word controls saving, AutoSave and undo. The plugin never saves or closes the connected document.

- Replace an exact, unique passage in one paragraph or append paragraphs. Main text is limited to 512 KiB of UTF-8. A plain-text batch supports up to 100 non-overlapping changes.
- Format a unique phrase, set a heading level, insert a PNG, add a rectangular table, edit a simple cell, or add and remove rows and columns. The image must be supplied as inline PNG data up to 131,000 base64 characters and 4096 pixels per side. Update a simple primary header or footer only when independent of neighboring sections.
- Add or delete a comment, suggest a tracked replacement, change tracking, accept or reject a single revision. Use current one-based indexes. A replacement can produce separate insertion and deletion revisions. Review each one before deciding.
- A read previews the first 20 comments and revisions (120 UTF-16 units per text field), five sections and twelve paragraph styles. Word revision types 1 and 2 denote insertion and deletion. Formatting may be mixed within a paragraph. Do not infer full review coverage from a preview.
- Read again after each advanced operation. Conflicts require a fresh snapshot. Protected and read-only documents cannot be edited. With tracking on or revisions pending, use review operations only. After an error check Word before retrying, especially for a multi-step operation.

## Separate local files

The independent `docs` server runs `server/docs.py` with Python 3.11 or newer. On Windows the host must supply the interpreter, for example `python.exe -I -B -X utf8 server/docs.py`. Ash uses its managed Python agent tool. Without a Python runtime on Windows the file tools are unavailable and the Word connection remains independent.

- `docs_read` needs only the standard library. Pass the absolute path of the selected DOCX. It reads main-body paragraphs and simple table rows. Headers, footers, comments, nested tables, drawings and layout are omitted. Continue with `next_start` and the original `sha256` as `expected_sha256`. Each page returns up to 50 blocks and 16,000 characters.
- `docs_create` and `docs_edit_copy` require a host with `python-docx==1.2.0` and its dependencies preinstalled. No packages are installed at launch. Supply a new absolute `output` ending in .docx. Only the copy tool takes a source `path` and required `expected_sha256`. Neither tool overwrites files. They apply up to 100 operations in order, reopen the result in memory and return its digest.
- Supported file operations are append, replace, style, format, comment, insertTable, setCell, header and footer. Use ordinary body paragraphs, rectangular tables and simple independent headers and footers. Use Word to handle revisions. The reader and writer limit a DOCX to 16 MiB and main document XML to 4 MiB. The writer allows up to 2,048 parts and 64 MiB expanded. Requests are limited to 128 KiB. Inspect output separately for layout and advanced features.

All tools run locally. The host owns permission, confirmation and delivery. Use only files designated by the user.
