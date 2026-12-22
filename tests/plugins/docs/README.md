# Word integration tests

The 0.12.3 suite checks the Python and Node.js runtime declarations. For a managed install,
use a host with CPython 3.13 and Node.js 20+ and an empty profile. Confirm that installation
prepares both servers, then restart with the archive cache intact and no registry access.
Check that `mcp_ash_word_create_document` creates a separate file, that the live server advertises
35 model tools in 0.13.0 (34 in 0.12.x) and that only the host can call `document_provider`. The standalone Python suite uses its caller's interpreter.

Run `python tests/run_plugin.py docs` from the registry root with Node.js and Python 3.11 or newer. Use a Python environment with `python-docx==1.2.0` for creation and copy tests. The suite also launches the reader with site packages disabled. The 0.4.0 submission contains the unchanged 0.3.0 servers. Its reported versions are checked against those sources.

The direct Word adapter test covers 0.12.1. To exercise that version use a separate Windows test account with desktop Word installed and no open Word windows. In Windows PowerShell 5.1, from the repository root, run

```powershell
& ([ScriptBlock]::Create([IO.File]::ReadAllText('tests/plugins/docs/word.ps1')))
```

The script uses a new hidden Word instance and two unsaved test documents. It checks binding, paginated Unicode text, replacement, append, multi-edit undo, conflict handling, revision protections, the individual Word tools and disconnect. It fails if Word is already running. Keep the desktop free of other Word activity until cleanup finishes.

Version 0.13.0 requires the native document channel. No PowerShell worker is
packaged or executed. The adapter runs in the managed Node sandbox. The host
chooses a verified Word window and supplies the tool arguments to its native bridge.

The Node suite supplies a test channel in a temporary directory. The standalone provider must report unavailable without one. The Python file service tests check that a held file cannot be overwritten on Windows. The live status query requires a bound chat. The file status query has no desktop access.

The consumer's desktop suite covers installing the signed package, connecting without a document and disconnecting. Use a disposable local distribution and test profile. Never use publishing keys in these tests.
