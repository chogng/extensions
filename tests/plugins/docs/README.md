# Docs integration tests

Run `python tests/run_plugin.py docs` from the registry root with Node.js and Python 3.11 or newer. Use a Python environment with `python-docx==1.2.0` for creation and copy tests. The suite also launches the reader with site packages disabled. The 0.4.0 submission contains the unchanged 0.3.0 servers. Its reported versions are checked against those sources.

To exercise the actual Word adapter use a separate Windows test account with desktop Word installed and no open Word windows. In Windows PowerShell 5.1, from the repository root, run

```powershell
& ([ScriptBlock]::Create([IO.File]::ReadAllText('tests/plugins/docs/word.ps1')))
```

The script uses a new hidden Word instance and two unsaved test documents. It checks binding, paginated Unicode text, replacement, append, multi-edit undo, conflict handling, revision protections, all advertised advanced operations and disconnect. It fails if Word is already running. Keep the desktop free of other Word activity until cleanup finishes.

The consumer's desktop suite covers installing the signed package, confirmation and disconnect. Use a disposable local distribution and test profile. Never use publishing keys in these tests.
