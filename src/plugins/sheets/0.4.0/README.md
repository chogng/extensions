# Excel

## Work in Excel

Select a contiguous rectangle on a worksheet in Excel for Windows. In desktop Chat, choose **Connect Microsoft Excel…** in the Excel plugin and confirm the workbook name. The connection stays with that workbook. Return to it before editing. Disconnect before switching workbooks. Reconnect after closing the workbook, restarting the host or 30 minutes of inactivity.

The host uses `document_provider` only to describe, connect, bind and disconnect. The confirmed chat can use `mcp_ash_excel_read_range`, `set_values`, `set_formula`, `set_formulas`, `clear_range` and `format_range`. Separate XLSX files use `mcp_ash_excel_read_file`, `create_workbook` and `edit_copy` under the same prefix. Excel automation uses managed Node.js 20 or later, Windows PowerShell 5.1 and a host supporting thread-bound MCP tools. Live editing needs desktop Excel with dynamic array support. The plugin never starts, saves or closes Excel. No extra account is needed. Excel controls AutoSave. **Automation can clear Excel's undo history.** Keep a separate copy for changes that need easy rollback.

- Use one workbook window and one active worksheet. Select up to 1,024 cells. With just one cell selected the plugin reads a surrounding rectangle of up to 32 rows and 16 columns. This can include hidden rows and columns. The selected model can receive workbook content, including unsaved values, formulas, worksheet names and formatting.
- The snapshot gives the exact sheet, A1 range and nonempty cells. Dates appear as numbers. Details include visible names among the first 50 worksheets, protection status, formatting for the range and any recent formatting target. Mixed styles may not have a single value. Snapshots are limited to 512 KiB of UTF-8.
- Select another range or worksheet in Excel and read again to change the view. Use one named operation at a time within that view. The worker checks that the workbook is active and the view is current. Read-only workbooks, protected worksheets, Excel tables, merged cells, array formulas and spill ranges restrict edits. After a conflict or uncertain result read again before retrying.

## Work on separate files

The host uses managed Python 3.13 for `xlsx`. During installation or updates it downloads missing wheels for openpyxl and et-xmlfile from `files.pythonhosted.org`, checks their SHA-256 hashes against `mcp/excel-files.json` and prepares a private environment. The verified cache supports offline startup. No manual pip install is required. File tools run locally and never open Excel. Use absolute paths to user-designated files.

- `read_file` takes a `path`, optional `sheet` and optional `range`. It defaults to the first visible worksheet. Without a range it scans nonempty cells on that worksheet. Continue with `next_start` as `start`, the original `sha256` as `expected_sha256` and the same sheet and range. Each page returns at most 100 cells. Formula values are cached results and may be missing or stale.
- `create_workbook` takes a new `output` and `operations`. Start with `{"type":"addSheet","sheet":"Sales"}`. `edit_copy` also needs the original `path` and its fresh `expected_sha256`. Both tools apply up to 100 operations in order and leave existing files untouched. Reopen the result to check formulas and values. Recalculate in Excel before relying on computed totals.
- Files are limited to 32 MiB on disk, 128 MiB expanded and 4,096 parts. Each request is limited to 128 KiB.

## Operations

Use `sheet` and uppercase A1 addresses such as `D2` or `A1:C3` in `range`. Each operation can change at most 1,024 cells. For files, include the name as `type` in each operation object. For live edits, pass the fields and current `revision` directly to the corresponding tool.

| File operation | Live tool | Inputs and result |
| --- | --- | --- |
| `setValues` | `mcp_ash_excel_set_values` | Supply `values` as a rectangular array of rows matching the range. Strings stay literal. Numbers and booleans keep their types. A null clears the cell. This replaces any formulas in the range. |
| `setFormulas` | `mcp_ash_excel_set_formulas` | Supply a matching grid of `formulas` with local references. Live targets need one non-text number format. |
| `clearRange` | `mcp_ash_excel_clear_range` | Remove values and formulas, keeping formatting. |
| `freezePanes` | File only | Set `cell` to the first scrollable cell. A1 unfreezes. |
| `autoFilter` | File only | Add filter controls to headers and data on a sheet without existing filters or tables. |
| `setColumnWidth` | File only | Use a single row such as A1:C1 to identify columns and set `width` from 1 to 255. |
| `setFormula` | `mcp_ash_excel_set_formula` | Set `formula` in a single cell, for example `=SUM(B2:B9)`. Use arithmetic, local A1 references and SUM, MIN, MAX, COUNT, AVERAGE or ROUND. |
| `format` | `mcp_ash_excel_format_range` | Supply one or more of text `color`, `size` in points, `align` (left, center or right), `wrap`, `bold`, `italic`, `fill` as #RRGGBB or `numberFormat` such as `#,##0.00`, `0%` or `yyyy-mm-dd`. |
| `addSheet` | — | For files only, supply a new worksheet name in `sheet`. |
