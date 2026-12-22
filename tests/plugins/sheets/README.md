# Excel integration tests

Run `python tests/run_plugin.py sheets 0.7.0` from the marketplace repository root with Node.js 20+ and Python 3.13 using the wheels in `src/plugins/sheets/0.7.0/plugin.json`. Omit the version to test all non-revoked releases.

The Node tests inject a simulated desktop channel in a temporary package directory. They exercise application binding, document status, per-chat revisions and disconnect. The Python tests cover separate file operations. For real Excel edits, the Windows host runs `scripts/test-office-live.ps1` with `-Application Excel` and the packaged server directory. The host suite checks the actual sandbox, permission lifecycle and edits in an unsaved fixture.

## Archived 0.5.1 worker

The following standalone test uses the archived PowerShell worker. It requires Windows PowerShell 5.1 and an isolated desktop with Excel closed.

```powershell
& ([ScriptBlock]::Create([IO.File]::ReadAllText('tests/plugins/sheets/excel.ps1')))
```
