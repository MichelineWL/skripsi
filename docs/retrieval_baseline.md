# Retrieval Baseline Configuration

## Corpus Snapshot
- Organization: Compfest Finance (organization_id=2)
- Document: Pre-Proposal COMPFEST 16 (document_id=2)
- Document version: 2
- Extracted content: 3
- Source: PDF
- Preamble removal: enabled
- Persisted chunks: 103
- Persisted vectors: 103
- Persisted ingestion audit: PASS

## Chunking Configuration
- Target chunk size: 2500 characters
- Maximum chunk size: 3500 characters
- Overlap: 400 characters
- Whitespace normalization: enabled
- Chunk count: 103

## Embedding Configuration
- Model: gemini-embedding-001
- Embedding dimension: 3072
- Embedding batching: enabled

## Vector Store
- Database: Qdrant local persistent storage
- Collection: dca_chunks
- Distance metric: cosine
- Organization scope: enabled

## Baseline Status
- Corpus ingestion and persisted metadata consistency: validated
- Retrieval evaluation queries: not yet finalized
- Relevance ground truth: not yet finalized
- Retrieval metrics: pending

## Change Log

### 2026-11-27 — Page-aware PDF extraction and chunking
- PDF extraction now stores pages separated by a form feed (`\f`) with
  `extraction_method = "pypdf-paged"`. Per-page whitespace normalization is
  unchanged.
- Chunking for `pypdf-paged` content records the page range of each chunk
  (including pages contributed by overlap). `page_number` stores the first
  page; the locator appends `:page:N` or `:pages:N-M`.
- Content extracted before this change (`pypdf`, `utf-8`) uses the previous
  code path. Verified: extracted content 3 still yields the identical 103
  chunks and locators stored in the database.
- Re-extracting the same PDF with the paged method produces a different
  configuration (offline check on Pre-Proposal CF16, preamble removal on:
  130 chunks, size 1471–2878, avg 2244, 0 oversized, every chunk segment
  found in its claimed pages). Retrieval results from the two
  configurations must not be compared as if they were the same baseline.

### 2026-11-27 — Native DOCX and XLSX extraction
- DOCX (`python-docx-blocks`): paragraphs and table rows in document order,
  one block each; headings prefixed with `#`; merged table cells kept once
  while preserving column positions. Locator suffix `:block:N` / `:blocks:N-M`.
- XLSX (`openpyxl-rows`): visible sheets only; cached formula values
  (`data_only=True`); each row serialized as `column: value | ...` with its
  original row number. Header row = row with the most text-only cells (>= 2)
  among the first 10 non-empty rows; rows before it and columns without a
  header name use column letters. Chunks never cross sheets and have no
  overlap. Locator suffix `:sheet:<name>:row:N` / `:rows:N-M`.
- Offline check on 22 local DOCX/XLSX files (staged candidates + dummy):
  all extracted, 0 oversized chunks, 0 formula cells without cached values.
- Known limitation: sheets containing several tables with different headers
  are labeled using a single detected header; later tables fall back to
  column letters.

## Reproducibility Notes
This configuration is frozen as the initial retrieval baseline. Any subsequent changes to chunking, embedding, retrieval parameters, or corpus preprocessing must be documented and evaluated against this baseline. The evaluation query set and relevance labels must be fixed before comparing experimental configurations.
