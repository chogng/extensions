# Sheets

## Work in Excel

Select a contiguous rectangle on a worksheet in Excel for Windows. In desktop Chat, choose **Connect Microsoft Excel…** in Sheets and confirm the workbook name. The connection stays with that workbook. Return to it before editing. Disconnect before switching workbooks. Reconnect after closing the workbook, restarting the host or 30 minutes of inactivity.

The app-only `document_provider` uses managed Node.js 20 or later, Windows PowerShell 5.1 and a host supporting document provider operations. Live editing needs desktop Excel with dynamic array support. The plugin never starts, saves or closes Excel. No extra account is needed. Excel controls AutoSave. **Automation can clear Excel's undo history.** Keep a separate copy for changes that need easy rollback.

- Use one workbook window and one active worksheet. Select up to 1,024 cells. With just one cell selected the plugin reads a surrounding rectangle of up to 32 rows and 16 columns. This can include hidden rows and columns. The selected model can receive workbook content, including unsaved values, formulas, worksheet names and formatting.
- The snapshot gives the exact sheet, A1 range and nonempty cells. Dates appear as numbers. Details include visible names among the first 50 worksheets, protection status, formatting for the range and any recent formatting target. Mixed styles may not have a single value. Snapshots are limited to 512 KiB of UTF-8.
- Select another range or worksheet in Excel and read again to change the view. Use one named operation at a time within that view. The worker checks that the workbook is active and the view is current. Read-only workbooks, protected worksheets, Excel tables, merged cells, array formulas and spill ranges restrict edits. After a conflict or uncertain result read again before retrying.

## Work on separate files

The host uses managed Python 3.13 for `sheets`. During installation or updates it downloads missing wheels for openpyxl and et-xmlfile from `files.pythonhosted.org`, checks their SHA-256 hashes against `mcp/sheets.json` and prepares a private environment. The verified cache supports offline startup. No manual pip install is required. File tools run locally and never open Excel. Use absolute paths to user-designated files.

- `sheets_read` takes a `path`, optional `sheet` and optional `range`. It defaults to the first visible worksheet. Without a range it scans nonempty cells on that worksheet. Continue with `next_start` as `start`, the original `sha256` as `expected_sha256` and the same sheet and range. Each page returns at most 100 cells. Formula values are cached results and may be missing or stale.
- `sheets_create` takes a new `output` and `operations`. Start with `{"type":"addSheet","sheet":"Sales"}`. `sheets_edit_copy` also needs the original `path` and its fresh `expected_sha256`. Both tools apply up to 100 operations in order and leave existing files untouched. Reopen the result to check formulas and values. Recalculate in Excel before relying on computed totals.
- Files are limited to 32 MiB on disk, 128 MiB expanded and 4,096 parts. Each request is limited to 128 KiB.

## Operations

Use `sheet` and uppercase A1 addresses such as `D2` or `A1:C3` in `range`. Each operation can change at most 1,024 cells. For files, include the name as `type` in each operation object. For live edits, send the name and the JSON-encoded input separately.

| Name | Inputs and result |
| --- | --- |
| `setValues` | Supply `values` as a rectangular array of rows matching the range. Strings stay literal. Numbers and booleans keep their types. A null clears the cell. This replaces any formulas in the range. |
| `setFormula` | Set `formula` in a single cell, for example `=SUM(B2:B9)`. Use arithmetic, local A1 references and SUM, MIN, MAX, COUNT, AVERAGE or ROUND. |
| `format` | Supply one or more of `bold`, `italic`, `fill` as #RRGGBB or `numberFormat` such as `#,##0.00`, `0%` or `yyyy-mm-dd`. |
| `addSheet` | For files only, supply a new worksheet name in `sheet`. |
