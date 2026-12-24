# Word

The bundled `$word` skill covers both connected Word documents and separate DOCX files.

## Installation

Word Live requires a Windows host that supports the desktop access declaration in mcp.json.
The Node adapter runs on a private desktop without network access. It can be updated
independently of the host. The plugin ships no desktop scripts or native workers.
Enable access in Settings under Computer Use, Document access, or connect from
the plugin page. Access applies only to local chats in the current window. Turning
it off disconnects those chats from Word. Other apps keep their own permissions.
After consent, the host verifies the running Office image and passes a reference to
the selected Word view to an isolated AppContainer bridge. The host supplies the
approved operation and its arguments. Missing registration, multiple processes or
an unverifiable window prevent live access.
Without this permission, live editing is unavailable. Word Files uses a separate Python service.

Install the Word plugin once in a host that supports managed MCP runtimes. The host supplies Node.js 20+ and CPython 3.13. It creates a separate Python virtual environment and verifies the pinned wheels for python-docx, Pillow, lxml and typing-extensions. No system Python, pip, npm or PATH changes are needed. A missing managed interpreter or failed verification blocks installation or update.

The standard distribution downloads missing archives from `files.pythonhosted.org` at installation and reuses the local cache at launch. Offline distributions declare `"dependencySource": "bundled"` in `plugin.json`. They read the wheels directly from the signed plugin at installation and after restart, with no access to PyPI.

## Word Live sessions

`server/provider.cjs` routes MCP calls to a separate `WordLiveSession` per chat.
`server/word-live.cjs` owns document selection, snapshot revisions and disconnect.
`server/word-desktop.cjs` manages host channels. Only a snapshot stamp is needed
for writes through this adapter. The plugin does not install an Office add-in.

## Connect Microsoft Word

Connecting checks Word availability without choosing a document. In ordinary chat, `document_status` checks only the requested names or paths. Use a full local path to distinguish files. The separate file_status tool checks disk paths only. A closed DOCX can be edited without Word. Ambiguous or uncertain state stops that write.

The host binds an application handle to each chat. Live tools take a required `document` name or full path and pin the matched COM object on first read. No tool follows the active window. A revision is valid only for that snapshot and document. Workers retire after 30 minutes of inactivity. Word controls saving and undo. Requested text and review previews may be shared with the selected model.

The 35 live tools include `edit_documents` for one unique replacement per open document, applied in order with separate results. A partial failure does not roll back other documents. Read each result and verify the affected documents before retrying.

- Replace an exact, unique passage in one paragraph or append paragraphs. Main text is limited to 512 KiB of UTF-8. A plain-text batch supports up to 100 non-overlapping changes.
- Format a unique phrase, set a heading level, insert a PNG, add a rectangular table, edit a simple cell, or add and remove rows and columns. The image must be supplied as inline PNG data up to 131,000 base64 characters and 4096 pixels per side. Update a simple primary header or footer only when independent of neighboring sections.
- Add or delete a comment, suggest a tracked replacement, change tracking, accept or reject a single revision. Use current one-based indexes. A replacement can produce separate insertion and deletion revisions. Review each one before deciding.
- A read previews the first 20 comments and revisions (120 UTF-16 units per text field), five sections and twelve paragraph styles. Word revision types 1 and 2 denote insertion and deletion. Formatting may be mixed within a paragraph. Do not infer full review coverage from a preview.
- Read again after each edit. Conflicts require a fresh snapshot. Protected and read-only documents cannot be edited. With tracking on or revisions pending, use review operations only. After an error check Word before retrying, especially for a multi-step operation.

## Separate local files

The independent `word-files` server runs `server/docs.py` in the environment declared in `plugin.json`. If the Python runtime is disabled after installation, the Word provider can still run in its own Node.js environment.

- `read_file` needs only the standard library. Pass the absolute path of the selected DOCX. It reads main-body paragraphs and simple table rows. Headers, footers, comments, nested tables, drawings and layout are omitted. Continue with `next_start` and the original `sha256` as `expected_sha256`. Each page returns up to 50 blocks and 16,000 characters.
- `edit_file` updates the specified closed DOCX after rechecking its digest and, on Windows, requiring exclusive file access. Use live status to check for open changes first. File access alone cannot establish the state of a desktop session. It stages and validates a replacement beside the original.
- `create_document` and `edit_copy` use the locked `python-docx==1.2.0`. Supply a new absolute `output` ending in .docx. Only the copy tool takes a source `path` and required `expected_sha256`. Neither tool overwrites files. They apply up to 100 operations in order, reopen the result in memory and return its digest.
- In addition to the layout tools below, file operations include append, replace, style, format, comment, insertTable, setCell, header and footer. Use ordinary body paragraphs, rectangular tables and simple independent headers and footers. Use Word to handle revisions. The reader and writer limit a DOCX to 16 MiB and main document XML to 4 MiB. The writer allows up to 2,048 parts and 64 MiB expanded. Requests are limited to 128 KiB. Inspect output separately for layout and advanced features.

All tools run locally. The host owns permission, confirmation and delivery. Use only files designated by the user.

## Find and format passages

Use `find_text` with `query` for exact matches, `list_paragraphs` for line previews or `document_statistics` for document counts. Offsets count UTF-16 units. Table markers can split lines. Verify a target is unique before editing. For a saved DOCX, use `find_in_file` with `query`, `list_file_headings` for Heading1–Heading9 or `read_file_table` with a one-based `table`.

Live and file edits share these fields. Use the first name for connected Word and the second as `type` in a file operation.

| Live tool | File operation | Fields |
| --- | --- | --- |
| `insert_paragraph` | `insertParagraph` | Unique `target`, `position` of `before` or `after`, and single-line `text` |
| `format_paragraph` | `formatParagraph` | `target` and at least one of `align` (left, center, right, justify), `spaceBefore`, `spaceAfter`, `leftIndent` or `firstLineIndent` in points |
| `set_pagination` | `setPagination` | `target` with `pageBreakBefore`, `keepTogether` or `keepWithNext` as booleans |
| `highlight_text` | `highlightText` | `target` and `color` (yellow, green, cyan, pink or none) |
| `set_table_header` | `setTableHeader` | `table` and `enabled` to repeat the first row across pages |
| `shade_cell` | `shadeCell` | One-based `table`, `row`, `column` and `color` as #RRGGBB |

Live queries use the `revision` from the last live read. They return up to 50 items per page. Continue with `next_start` as `start` and the same revision. For paged file queries, keep the filters and send the original `sha256` as `expected_sha256`.

## File inspection

Pass a paragraph number from list_file_headings to read_file_section. Use list_file_tables for first rows and row counts.

## Saved file operations

Saved DOCX operations support PNG images with captions and alternative text, page setup, native lists, line spacing, page breaks and widow control.

## Saved page preview

`mcp_ash_word_render_page` returns a PNG and physical page count for a saved DOCX revision. It requires a trusted Ash file-tool installation, the managed Node Office converter and shared PDFium. The host removes the temporary conversion after the call. Preview works independently of desktop Office and the PDF plugin. Use `ash:office` with a new PDF destination for a persistent export.
