# Word

The bundled `$word` skill covers both connected Word documents and separate DOCX files.

## Installation

Install the Word plugin once in a host that supports managed MCP runtimes. The host supplies Node.js 20+ and CPython 3.13. It creates a separate Python virtual environment and verifies the pinned wheels for python-docx, lxml and typing-extensions. No system Python, pip, npm or PATH changes are needed. A missing managed interpreter or failed verification blocks installation or update.

The standard distribution downloads missing archives from `files.pythonhosted.org` at installation and reuses the local cache at launch. Offline distributions declare `"dependencySource": "bundled"` in `mcp/word-files.json`. They read the wheels directly from the signed plugin at installation and after restart, with no access to PyPI.

## Connect an open document

Open the document in Microsoft Word on Windows. In desktop Chat, choose **Connect Microsoft Word…** in the Word plugin and confirm the name. Switching windows keeps the original document bound. Bring it back to the front to edit. Disconnect before switching documents. Reconnect after closing the document, restarting the host or 30 minutes of inactivity.

This connection requires a host with a Node.js runtime, the local document provider protocol and Windows PowerShell 5.1. No Python interpreter, account or network connection is required for Word automation. The plugin attaches only on connect. The host confirms the name and binds the document to a chat. Requested text and review previews may be shared with the selected model.

The host uses `document_provider` only to describe, connect, bind and disconnect. The confirmed chat can call 33 Word tools, including `mcp_ash_word_read_document`, `mcp_ash_word_add_comment` and `mcp_ash_word_accept_revision`. Separate DOCX files use `mcp_ash_word_read_file`, `mcp_ash_word_create_document` and `mcp_ash_word_edit_copy`. Word controls saving, AutoSave and undo. The plugin never saves or closes the connected document.

- Replace an exact, unique passage in one paragraph or append paragraphs. Main text is limited to 512 KiB of UTF-8. A plain-text batch supports up to 100 non-overlapping changes.
- Format a unique phrase, set a heading level, insert a PNG, add a rectangular table, edit a simple cell, or add and remove rows and columns. The image must be supplied as inline PNG data up to 131,000 base64 characters and 4096 pixels per side. Update a simple primary header or footer only when independent of neighboring sections.
- Add or delete a comment, suggest a tracked replacement, change tracking, accept or reject a single revision. Use current one-based indexes. A replacement can produce separate insertion and deletion revisions. Review each one before deciding.
- A read previews the first 20 comments and revisions (120 UTF-16 units per text field), five sections and twelve paragraph styles. Word revision types 1 and 2 denote insertion and deletion. Formatting may be mixed within a paragraph. Do not infer full review coverage from a preview.
- Read again after each edit. Conflicts require a fresh snapshot. Protected and read-only documents cannot be edited. With tracking on or revisions pending, use review operations only. After an error check Word before retrying, especially for a multi-step operation.

## Separate local files

The independent `word-files` server runs `server/docs.py` in the environment declared in `mcp/word-files.json`. If the Python runtime is disabled after installation, the Word provider can still run in its own Node.js environment.

- `read_file` needs only the standard library. Pass the absolute path of the selected DOCX. It reads main-body paragraphs and simple table rows. Headers, footers, comments, nested tables, drawings and layout are omitted. Continue with `next_start` and the original `sha256` as `expected_sha256`. Each page returns up to 50 blocks and 16,000 characters.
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
