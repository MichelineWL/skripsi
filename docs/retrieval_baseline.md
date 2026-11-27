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

## Reproducibility Notes
This configuration is frozen as the initial retrieval baseline. Any subsequent changes to chunking, embedding, retrieval parameters, or corpus preprocessing must be documented and evaluated against this baseline. The evaluation query set and relevance labels must be fixed before comparing experimental configurations.
