# Sheets integration tests

Run `python tests/run_plugin.py sheets` from the marketplace repository root with Node.js 20 or later and a Python 3.13 test environment containing the wheels declared in `src/plugins/sheets/0.2.0/mcp/excel-files.json`. CI selects the Linux wheels from that file and checks their hashes. The transport tests use a simulated worker and never attach to Office.

For the live test, use a separate Windows desktop with Excel installed and no open Excel windows. From Windows PowerShell 5.1 at the repository root run

```powershell
& ([ScriptBlock]::Create([IO.File]::ReadAllText('tests/plugins/sheets/excel.ps1')))
```

Leave Excel unused until the test finishes. Use an isolated test profile and a signed test distribution for desktop installation and consent checks.
