# PDF tests

Run `python tests/run_plugin.py pdf 0.2.1` from the marketplace root with Node.js 20+ and a Python 3.13 environment containing the wheels pinned by the PDF manifest. Omit the version to check all non-revoked releases.

For the real OCR test, set `ASH_TEST_PDF_WORKER` to the absolute path of the Ash PDFium worker (protocol 2) and `NODE_PATH` to the isolated node_modules directory containing the three locked PDF dependencies. The test skips when the worker variable is absent. An invalid worker or missing models cause a failure when the variable is set.

The synthetic fixture `scan.pdf` contains two raster-only pages. The first reads “中文测试” and “English Report 2026”. The second is white. The test verifies an empty native text layer before checking the three language selections, blank results, stale revisions, invalid pages and unchanged input bytes.
