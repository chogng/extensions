# Docs

## Connect Microsoft Word

Use a Windows desktop host with support for the `word-app` connector and Microsoft Word installed. Open a document in Word and bring it to the front. In Ash Chat, open the installed Docs plugin, choose **Connect Microsoft Word…** and confirm the name of the document. This opens a dedicated conversation. No Microsoft account or Python interpreter is needed for this connection.

The host connects to the running Word application. It retains the confirmed document, including unsaved text. When you switch Word windows, Chat still reads the confirmed document. Bring it back to the front to replace a unique plain-text phrase or append a paragraph. Review changes in Word. Word controls saving, AutoSave and undo. The host never saves, closes or quits Word on your behalf.

Choose **Disconnect Microsoft Word** in the plugin to end access. To connect another document, bring it to the front and connect again. After closing the document or restarting Ash, reconnect explicitly. Never use a disk copy to recover a lost application connection.

## Separate offline reader

The independent `docs_read` stdio MCP reads one explicitly selected local DOCX. It does not connect to Word. The host must support executable Python scripts or launch the script with Python 3.11 or later. No pip packages or network access are needed.

Use an absolute local path on a trusted host. The reader returns body paragraphs and simple table rows to the host, which can share them with its model. Headers, footers, comments, nested tables, drawings and layout are omitted. The input limit is 16 MiB and the UTF-8 document XML limit is 4 MiB. Each batch returns up to 16,000 characters and at most 50 blocks. Continue with `next_start` and the original `sha256` as `expected_sha256`. Start over if the file changes.
