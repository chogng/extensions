# Slides integration tests

Run `python tests/run_plugin.py slides` from the marketplace repository root with Node.js 20 or later and a Python 3.13 test environment containing the wheels declared in `src/plugins/slides/0.2.0/mcp/powerpoint-files.json`. CI selects the Linux wheels from that file and checks their hashes. The reader also runs with site packages disabled.

On Windows the suite also exercises the packaged Node provider and Windows PowerShell worker against a simulated PowerPoint object model. It substitutes the COM lookup only in a temporary package copy. The test never attaches to an open presentation. The fixture covers the four live operations, a stale revision after a font-size change, switching to another presentation, read-only rejection and disconnect.

To check desktop PowerPoint separately, use an isolated Windows desktop and a disposable presentation. Install the signed test package in desktop Chat. Connect and confirm the test name, verify an unsaved title, edit a unique phrase and add a slide. Check the result and undo in PowerPoint. Switch to another disposable presentation and verify the previous binding cannot modify it. Disconnect and check that a stale read fails.
