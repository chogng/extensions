# PowerPoint integration tests

Run `python tests/run_plugin.py slides 0.7.0` from the marketplace repository root with Node.js 20+ and Python 3.13 using the wheels in `src/plugins/slides/0.7.0/plugin.json`. Omit the version to test all non-revoked releases.

The Node tests inject a simulated desktop channel in a temporary package directory. They exercise application binding, document status, per-chat revisions and disconnect. The Python tests cover separate file operations. For real PowerPoint edits, the Windows host runs `scripts/test-office-live.ps1` with `-Application PowerPoint` and the packaged server directory. The host suite checks the actual sandbox, permission lifecycle and edits in an unsaved fixture. It verifies picture bounds through PowerPoint and compares the embedded PNG in a disposable PPTX copy with the original bytes.

## Archived 0.5.1 worker

The following standalone test uses the archived PowerShell worker. It requires Windows PowerShell 5.1 and an isolated desktop with PowerPoint closed.

```powershell
& ([ScriptBlock]::Create([IO.File]::ReadAllText('tests/plugins/slides/powerpoint.ps1')))
```
