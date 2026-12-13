# Slides

## Work in PowerPoint

In the Windows desktop version of Microsoft PowerPoint, bring the intended presentation forward. In desktop Chat, choose **Connect Microsoft PowerPoint…** in the installed Slides plugin and confirm the name. The current Chat window can have one document connection. Switching presentations leaves the original one bound. Switch back before editing or disconnect to choose a different one. Reconnect after closing the presentation, restarting the host or 30 minutes of inactivity.

The app-only `document_provider` runs locally. It needs a host with the document provider protocol, managed Node.js 20 or later, Windows PowerShell 5.1 and a running desktop PowerPoint. It never starts, saves or closes PowerPoint. No separate account is needed. The selected model may receive slide text, including unsaved changes and hidden pages.

- A live snapshot contains one JSON line per slide with a one-based slide number and its top-level text shapes. Each text shape includes its ID, text, position and aggregate font properties. Size and position use points. Mixed formatting can yield indeterminate values. Bold and italic use PowerPoint values such as −1 for true and 0 for false. Color uses the PowerPoint BGR integer. The snapshot omits tables, groups, charts, pictures, notes, master content and comments.
- A live edit takes one of the operations below with the current revision. Re-read after every edit. Edits require the confirmed presentation to be active and writable. The worker rechecks displayed content, dimensions and counts before applying changes. Its version check does not cover omitted content or every individual style change.
- Live reads support up to 300 slides, 512 top-level shapes and a 512 KiB UTF-8 snapshot. Large or busy presentations can time out. Check PowerPoint before retrying if a multi-step edit fails or its result is uncertain. PowerPoint controls saving, AutoSave and undo.

## Work on local files

The host uses managed Python 3.13 for `slides`. During installation or updates it downloads missing wheels for python-pptx and its dependencies from `files.pythonhosted.org`, checks their SHA-256 hashes against `mcp/slides.json` and prepares a private environment. The verified cache supports offline startup. No manual pip install is required. File tools never connect to desktop PowerPoint. Use only the user's chosen absolute local PPTX paths. Tools run locally and the selected model can receive extracted text.

- `slides_read` reads text shapes and table rows in presentation order, including hidden pages. It returns up to 50 blocks or 16,000 characters per call. A continuation uses `next_start` as `start` and the original `sha256` as `expected_sha256`. Slide numbers identify pages. The start value identifies a block. Tables are read-only. Notes, groups, images, charts, master content, comments and visual layout are omitted.
- `slides_create` creates a new 16:9 presentation at `output`. Start with an `addSlide` operation. `slides_edit_copy` also takes the source `path` and its current `expected_sha256`. It refuses signed, protected or macro-enabled sources detected by the writer. Both tools apply up to 100 operations in order, reopen the result in memory and return its digest. Existing files are never overwritten. Verify the result by reading it again and checking its layout in a viewer.
- File limits are 32 MiB on disk, 128 MiB expanded, 4,096 parts and 4 MiB per slide XML read. Each request is limited to 128 KiB.

## Operations

Use the operation name and input for a live edit. For files, place each input object in `operations` with the operation name in its `type` field.

| Name | Inputs and result |
| --- | --- |
| `addSlide` | Append a blank layout with a single-line `title` and optional `body`. Use line feeds between paragraphs. |
| `addTextBox` | On `slide`, insert `text` at `left` and `top` with `width` and `height` in whole points. The rectangle must fit on the slide. |
| `replaceText` | In `slide` and `shapeId`, replace a unique single-line `target` with nonempty `text`. Use a plain paragraph without fields or links. |
| `format` | Set a property on all text in `slide` and `shapeId`. Supply at least one of `font`, `size` in points, `bold`, `italic` or `color` as `#RRGGBB`. |
