# PowerPoint

## Work in PowerPoint

In the Windows desktop version of Microsoft PowerPoint, bring the intended presentation forward. In desktop Chat, choose **Connect Microsoft PowerPoint…** in the installed PowerPoint plugin and confirm the name. The current Chat window can have one document connection. Switching presentations leaves the original one bound. Switch back before editing or disconnect to choose a different one. Reconnect after closing the presentation, restarting the host or 30 minutes of inactivity.

The host uses `document_provider` only to describe, connect, bind and disconnect. The confirmed chat can use `mcp_ash_powerpoint_read_presentation` and the live tools below. Separate PPTX files use `mcp_ash_powerpoint_read_file`, `create_presentation` and `edit_copy` under the same prefix. It needs a host with the document provider protocol, managed Node.js 20 or later, Windows PowerShell 5.1 and a running desktop PowerPoint. It never starts, saves or closes PowerPoint. No separate account is needed. The selected model may receive slide text, including unsaved changes and hidden pages.

- A live snapshot contains one JSON line per slide with a one-based slide number and its top-level text shapes. Each text shape includes its ID, text, position and aggregate font properties. Size and position use points. Mixed formatting can yield indeterminate values. Bold and italic use PowerPoint values such as −1 for true and 0 for false. Color uses the PowerPoint BGR integer. Other top-level objects include bounds and table rows for tables up to 30 × 12. The snapshot omits grouped content, chart data, image contents, notes, master content and comments.
- A live edit takes one of the operations below with the current revision. Re-read after every edit. Edits require the confirmed presentation to be active and writable. The worker rechecks displayed content, dimensions and counts before applying changes. Its version check does not cover omitted content or every individual style change.
- Live reads support up to 300 slides, 512 top-level shapes and a 512 KiB UTF-8 snapshot. Large or busy presentations can time out. Check PowerPoint before retrying if a multi-step edit fails or its result is uncertain. PowerPoint controls saving, AutoSave and undo.

## Work on local files

The host uses managed Python 3.13 for `pptx`. During installation or updates it downloads missing wheels for python-pptx and its dependencies from `files.pythonhosted.org`, checks their SHA-256 hashes against `mcp/powerpoint-files.json` and prepares a private environment. The verified cache supports offline startup. No manual pip install is required. File tools never connect to desktop PowerPoint. Use only the user's chosen absolute local PPTX paths. Tools run locally and the selected model can receive extracted text.

- `read_file` reads text shapes and table rows in presentation order, including hidden pages. It returns up to 50 blocks or 16,000 characters per call. A continuation uses `next_start` as `start` and the original `sha256` as `expected_sha256`. Slide numbers identify pages. The start value identifies a block. Explicit bounds use points. Speaker notes require `include_notes: true` on each page. Grouped content, image contents, chart data, masters, comments and inherited layout are omitted.
- `create_presentation` creates a new 16:9 presentation at `output`. Start with `addSlide` or `addBlankSlide` (960 × 540 points). `edit_copy` also takes the source `path` and its current `expected_sha256`. It refuses signed, protected or macro-enabled sources detected by the writer. Both tools apply up to 100 operations in order, reopen the result in memory and return its digest. Existing files are never overwritten. Verify the result by reading it again and checking its layout in a viewer.
- File limits are 32 MiB on disk, 128 MiB expanded, 4,096 parts and 4 MiB per slide XML read. Each request is limited to 128 KiB.

## Operations

For live edits, pass the fields and current `revision` directly to the corresponding tool. For files, place each input object in `operations` with the operation name in its `type` field.

| File operation | Live tool | Inputs and result |
| --- | --- | --- |
| `addSlide` | `mcp_ash_powerpoint_add_slide` | Append a blank layout with a single-line `title` and optional `body`. Use line feeds between paragraphs. |
| `addTextBox` | `mcp_ash_powerpoint_add_text_box` | On `slide`, insert `text` at `left` and `top` with `width` and `height` in whole points. The rectangle must fit on the slide. |
| `replaceText` | `mcp_ash_powerpoint_replace_text` | In `slide` and `shapeId`, replace a unique single-line `target` with nonempty `text`. Use a plain paragraph without fields or links. |
| `format` | `mcp_ash_powerpoint_format_text` | Set a property on all text in `slide` and `shapeId`. Supply at least one of `align` (left, center, right), `font`, `size` in points, `bold`, `italic` or `color` as `#RRGGBB`. |
| `addBlankSlide` | `mcp_ash_powerpoint_add_blank_slide` | Append a blank page. |
| `moveSlide` | `mcp_ash_powerpoint_move_slide` | Move `slide` to final one-based `position`. |
| `setSlideHidden` | `mcp_ash_powerpoint_set_slide_hidden` | Set playback visibility with `hidden`. |
| `setBackground` | `mcp_ash_powerpoint_set_background` | Set a solid slide `color`. |
| `addShape` | `mcp_ash_powerpoint_add_shape` | Supply a rectangle in points, `shape` (rectangle, roundedRectangle, ellipse, triangle, rightArrow), `fill` and optional `line`. |
| `addImage` | `mcp_ash_powerpoint_add_image` | Fit a base64 `png` in a rectangle. Maximum 90 KiB and 4096 pixels per side. |
| `moveShape` | `mcp_ash_powerpoint_move_shape` | Set the rectangle of an unlocked text box or AutoShape using `shapeId`. |
| `addTable` | `mcp_ash_powerpoint_add_table` | Supply a rectangle, string `rows` up to 30 × 12 and optional `headerFill`. |
| `setTableCell` | `mcp_ash_powerpoint_set_table_cell` | Set `text` in an unmerged cell at one-based `row` and `column` of `shapeId`. |
| `setNotes` | File only | Replace the slide's speaker notes with `text`. |
| `addChart` | File only | Supply a rectangle, `chartType` (column, bar, line, pie), `categories`, `series` with label and values, and optional title. |

## Locate and style objects

For a live deck, use `list_slides` for previews, `list_shapes` with a one-based `slide` for geometry and stacking order, or `find_text` with `query` to locate text shapes and small table cells. For a saved PPTX, use `read_file_slide` with `slide`, `list_file_objects` for charts, pictures and tables, or `find_in_file` with `query`. Search is case-sensitive. Keep notes excluded unless requested.

Live `duplicate_slide` copies the slide immediately after the original, including content omitted from the snapshot such as notes. Re-read slide numbers. Use `set_shape_order` with `order` of `front`, `back`, `forward` or `backward`. Use `set_bullets` with `enabled` for the whole text shape.

In both modes, use `rotate_shape` with clockwise `degrees` from 0 to 359, `set_shape_fill` with `color`, or `set_shape_line` with `color` and `weight` in points. Use `set_table_cell_fill` with one-based `row`, `column` and `color` on an ordinary cell. All use `slide` and `shapeId`. Use `restore_master_background` with just the slide number and live revision. File operation names are `rotateShape`, `setShapeFill`, `setShapeLine`, `setTableCellFill` and `restoreMasterBackground`.

Live queries use the `revision` from the last live read. They return up to 50 items per page. Continue with `next_start` as `start` and the same revision. For paged file queries, keep the filters and send the original `sha256` as `expected_sha256`.

## File inspection

Use outline_file to scan the first nonempty line per slide. This may differ from the slide title. Only when asked for speaker notes, call read_file_notes with include_notes set to true.
