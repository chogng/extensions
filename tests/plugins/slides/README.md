# PowerPoint integration tests

Run `python tests/run_plugin.py slides` from the marketplace repository root with Node.js 20 or later and a Python 3.13 test environment containing the wheels declared in `src/plugins/slides/0.5.0/mcp/powerpoint-files.json`. CI selects the Linux wheels from that file and checks their hashes. The reader also runs with site packages disabled.

On Windows the suite also exercises the packaged Node provider and Windows PowerShell worker against a simulated PowerPoint object model. It substitutes the COM lookup only in a temporary package copy. The test never attaches to an open presentation. The fixture covers slide visibility and order, text formatting, geometry, background, native tables, PNG placement, a stale revision after a font-size change, switching to another presentation, read-only rejection and disconnect.

To check desktop PowerPoint separately, use an isolated Windows desktop and a disposable presentation. Install the signed test package in desktop Chat. Connect and confirm the test name, verify an unsaved title, edit a unique phrase and add a slide. Check the result and undo in PowerPoint. Switch to another disposable presentation and verify the previous binding cannot modify it. Disconnect and check that a stale read fails.

For an automated Office check, close PowerPoint on an isolated Windows test desktop. Run the following from the repository root in Windows PowerShell 5.1 with Node.js 20 or later on PATH. Leave the test instance untouched. It creates a temporary unsaved deck, checks edits and conflicts against the real object model, then closes the deck without saving.

```powershell
& ([ScriptBlock]::Create([IO.File]::ReadAllText('tests/plugins/slides/powerpoint.ps1')))
```
