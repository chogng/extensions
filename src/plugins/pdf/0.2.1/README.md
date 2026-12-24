# PDF

PDF 0.2.1 reads saved pages, recognizes Chinese and English scans, edits annotations, extracts tables and creates new PDFs. The built-in preview and its unsaved drafts remain independent. See the [PDF skill](skills/pdf/SKILL.md) for examples.

## Installation

The plugin requires a product-trusted installation, managed Node.js 20+, CPython 3.13, shared PDFium and Ash file mediation. The Node service pins tesseract.js-core and the chi_sim and eng language packages by version and SHA-256 in the plugin environment. The Python file service uses its own environment with pypdf, ReportLab, Pillow and charset-normalizer pinned by platform and SHA-256 in the manifest. Installation may fetch missing npm archives and wheels. The tools run locally without a network connection.

## File operations

The host supplies a read snapshot for page reads and table extraction. Annotation writes require a matching digest and explicit approval. New files use Ash's create-only file staging contract (version 2). Older hosts cannot stage creation. Inputs are limited to 64 MiB combined. Output is limited to 64 MiB and 2,000 pages. The host validates the sources again and publishes only to a missing destination.

Page extraction and rotation use distinct 1-based physical pages. Split creates a single output per call. An empty rotation selection applies to all pages. The page writer rejects encrypted PDFs and documents with form or permissions dictionaries. Bookmarks, embedded files and document-level metadata may be omitted.

The table extractor uses PDF drawing lines and positioned text. It falls back to aligned columns if no ruled grid is detected. For scanned tables, combine OCR with visual review. Each response includes at most 20 candidate tables, 10,000 cells and 80,000 text characters. Complex layouts may require manual reconciliation.

PDF generation supports literal text and paginated tables with repeating headers. Western text uses standard Helvetica fonts. Chinese text uses the STSong-Light CID font and depends on viewer font support. Requests are limited to 512 KiB.


## Local OCR

The read-only `ocr` tool renders one authorized page through PDFium at up to 2048 pixels on the longer side. A separate worker loads the selected LSTM models from plugin dependencies into memory. Recognition needs no external service, system Tesseract or persistent model cache. Supported languages are `chi_sim`, `eng` and `chi_sim+eng`. Each recognition runs for at most 30 seconds and returns up to 60,000 UTF-16 code units with a truncation flag and a mean confidence score. The result is a transcription, with no searchable layer added to the source.
