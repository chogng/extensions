# PDF

PDF 0.3.0 searches and cites saved PDFs, recognizes Chinese and English scans, inspects document features, extracts tables, annotates pages and creates verified copies. The [PDF skill](skills/pdf/SKILL.md) describes the tool arguments. The built-in preview owns its separate working copy.

## Installation

The plugin needs a product-trusted installation, managed Node.js 20+, CPython 3.13, Ash file mediation and a shared PDFium worker with native search support. The manifest pins Tesseract.js core, its two language models and the Python wheels for pypdf, ReportLab, Pillow and charset-normalizer by version and SHA-256. Installation may fetch missing archives. Document processing runs locally.

## Read and cite

- `inspect` reports page count, rotations, labels, outlines, destinations, layers, hidden groups, alternate layer configurations, annotations, links, embedded files, metadata keys and structural indicators for forms, signatures and encryption. It does not validate signatures or guarantee document safety.
- `read` extracts a physical page and its annotations. It can also return a rendered PNG. Annotation restrictions appear in `annotation_restriction`. An `ocr_hint` of `no_native_text` or `sparse_text_over_image` suggests checking the image.
- `search` uses the same PDFium text search as the reader. It returns up to 24 matches or scans up to 1,024 pages per call. Resume with the same query and flags, `next` as the cursor, and the returned SHA-256. Ranges are half-open UTF-16 offsets within the original extracted text. A page can contain up to 60,000 extracted characters. Inspect `empty_pages`, `sparse_image_pages`, `truncated_pages` and `bounds_truncated` before drawing conclusions. A page with a searchable header and an image covering most of the page may still need OCR. These hints can miss scans and flag photographs.
- `ocr` recognizes one page at up to 2,048 pixels on its longer side. The private worker loads the selected LSTM models into memory for up to 30 seconds. It returns text, a mean word score, and up to 1,200 positioned words with block, paragraph, line and confidence. Text is limited to 60,000 UTF-16 code units. The response budget can reduce the number of words. Check both truncation flags. The source remains unchanged.
- `extract_tables` uses drawing lines and positioned text with an aligned-column fallback. Each response is limited to 20 tables, 10,000 cells and 80,000 text characters. Up to 1,024 ruled cells per page include displayed bounds and citations. Off-page cells have no location. Check `locations_truncated` and confirm ambiguous layouts against the image.

A `citation` is a fragment to append to the original PDF URI. It contains the physical page, saved SHA-256 and, when available, displayed rectangles. Bounds use fractions from the top left. Link corners use integer millionths. Ash checks the cited version before showing transient highlights. No tool returns the host's staging path.

## Changes and verification

Only `annotate` changes a saved file in place. It requires the current digest and approval. Ash checks signature and protection indicators before editing. The native worker reopens the staged edit and verifies page, attachment and annotation counts.

New files use Ash's create-only staging contract (version 2). Combined input and individual output limits are 64 MiB. Page operations support up to 2,000 pages. The host rechecks sources before publication. Encrypted files, forms and permission dictionaries block page rewriting.

- `rotate` clones the document and changes only the selected page rotations. An empty selection means all pages.
- `split` creates one file in the requested page order. `merge` follows input order. Both require an explicit `attachments` choice. Document attachments are either preserved in full or omitted. A page attachment travels with its page. Duplicate names are numbered. Retained outline parents, local destinations, page labels and common metadata follow the new page order. Differing document metadata and excluded targets generate notices.
- An extract keeps its source layer catalog, including layer names associated with omitted pages. Merging multiple layer catalogs keeps groups distinct even if their display names match. Incompatible defaults or alternate configurations stop the merge.
- The page writer reopens the output before staging and compares page streams, media and crop boxes, rotation, initial layer visibility and direct resource bindings, annotations, links, outlines, named destinations, document metadata, embedded-file bytes and labels. A mismatch stops publication. Review `verification.warnings` for omitted structures such as document tags, portfolio details, opening actions and associations. These checks cannot establish visual equivalence.
- `create` supports literal text and paginated tables with repeating headers. It checks the title and page count after reopening. Western text uses standard Helvetica fonts. Chinese text uses the STSong-Light CID font and depends on viewer support. Requests are limited to 512 KiB.
