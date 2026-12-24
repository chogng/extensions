# PowerPoint

Read slide text, shapes and small tables including hidden slides. Edit text, embed PNG images, arrange shapes, add slides and style tables. File tools also support charts and notes. PowerPoint controls saving. Document content may be sent to the selected model.

Enable PowerPoint under Document access in the Windows desktop app. Access applies to local chats in the current window. Use the document name or full path. File tools run separately and write new files only. Installation requires managed Node.js 20+ and Python 3.13 with the pinned dependencies.

The live server uses the host's application grant and isolated native bridge. Check `document_status` with the requested names or absolute paths. Read with `read_presentation` and the exact `document` selector. Each write requires that selector and a current revision. A revision belongs to one chat and one document. Read again after every edit. Connections expire after 30 minutes of inactivity. See the [PowerPoint skill](skills/powerpoint/SKILL.md) for examples and limits.

Snapshots cover up to 300 slides and 512 top-level shapes. Group contents, image bytes, charts and notes are omitted. Live `add_image` accepts base64 PNG data up to 90 KiB decoded and 4096 pixels per side. The host validates the data and supplies a temporary file to PowerPoint for embedding. The host removes it after the request. The plugin and bridge have no access to the temporary directory.

## Saved file operations

File writes report potential layout problems. The check_file_layout tool inspects individual slides. Saved deck operations support alignment, distribution, stacking order, centered image cropping and alternative text.

## Saved page preview

`mcp_ash_powerpoint_render_page` returns a PNG and physical page count for a saved PPTX revision. It requires a trusted Ash file-tool installation, the managed Node Office converter and shared PDFium. The host removes the temporary conversion after the call. Preview works independently of desktop Office and the PDF plugin. Use `ash:office` with a new PDF destination for a persistent export.
