# Excel

Read visible worksheets by name and A1 range. Inspect raw values and formulas, set literal values, write local arithmetic formulas, sort or format a range. Excel automation can clear undo history. Excel controls saving. Document content may be sent to the selected model.

Enable Excel under Document access in the Windows desktop app. Access applies to local chats in the current window. Use the document name or full path. File tools run separately and write new files only. Installation requires managed Node.js 20+ and Python 3.13 with the pinned dependencies.

The live server uses the host's application grant and isolated native bridge. Check `document_status` with the requested names or absolute paths. Read with `read_range` and the exact `document` selector. Each write requires that selector and a current revision. A revision belongs to one chat and one document. Read again after every edit. Connections expire after 30 minutes of inactivity. See the [Excel skill](skills/excel/SKILL.md) for examples and limits.

A read accepts an optional sheet and A1 range (up to 1,024 cells). It defaults to A1:H16 of the first visible worksheet. Writes must fit inside the last read. Protected, merged, array, spill and table targets are excluded.
