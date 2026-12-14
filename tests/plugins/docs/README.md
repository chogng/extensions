# Word integration tests

The 0.12.0 suite checks the Python and Node.js runtime declarations. For a managed install,
use a host with CPython 3.13 and Node.js 20+ and an empty profile. Confirm that installation
prepares both servers, then restart with the archive cache intact and no registry access.
Check that `mcp_ash_word_create_document` creates a separate file, that the live server advertises
34 model tools and that only the host can call `document_provider`. The standalone Python suite uses its caller's interpreter.

Run `python tests/run_plugin.py docs` from the registry root with Node.js and Python 3.11 or newer. Use a Python environment with `python-docx==1.2.0` for creation and copy tests. The suite also launches the reader with site packages disabled. The 0.4.0 submission contains the unchanged 0.3.0 servers. Its reported versions are checked against those sources.

To exercise the actual Word adapter use a separate Windows test account with desktop Word installed and no open Word windows. In Windows PowerShell 5.1, from the repository root, run

```powershell
& ([ScriptBlock]::Create([IO.File]::ReadAllText('tests/plugins/docs/word.ps1')))
```

The script uses a new hidden Word instance and two unsaved test documents. It checks binding, paginated Unicode text, replacement, append, multi-edit undo, conflict handling, revision protections, the individual Word tools and disconnect. It fails if Word is already running. Keep the desktop free of other Word activity until cleanup finishes.

The consumer's desktop suite covers installing the signed package, connecting without a document and disconnecting. Use a disposable local distribution and test profile. Never use publishing keys in these tests.
