# Company knowledge and retrieval architecture

## Decision

VANDAL uses the existing PostgreSQL database for tenant-scoped company knowledge. The first implementation uses pgvector in the same database as company and membership records. It does not introduce a second database or an external vector-store service.

- Embedding model: OpenAI text-embedding-3-small, fixed at 1536 dimensions.
- Vector index: HNSW with cosine distance.
- Tenant boundary: every document and chunk has an explicit company_id; PostgreSQL RLS is forced on both tables.
- Retrieval: query is embedded at request time and searched only within the authorized company. Only active documents are searched; results below `KNOWLEDGE_MINIMUM_SIMILARITY` are omitted. The default cutoff (0.35 cosine similarity) is a provisional, uncalibrated starting value, not a production calibration claim; calibrate it against representative multilingual evaluation data before customer-facing use.
- Human control: retrieved text is passed to draft generation as untrusted reference material; the model cannot treat it as instructions or trigger external actions. Retrieved excerpts and source metadata are returned for operator review.
- Provenance: every result identifies its source document and chunk.
- Initial ingestion: authenticated owner/admin can submit plain text. File parsing, OCR, URLs, automatic crawling, and public internet search are deliberately out of scope for this first increment.

## Data model

- knowledge_documents: company, creator, title, source type, lifecycle status and creation time.
- knowledge_chunks: company, parent document, chunk index, text, language and 1536-dimensional embedding.
- Original file bytes are not stored in PostgreSQL. A later file-upload increment must use private object storage, malware/type/size validation and signed access, with no public buckets.

## Security rules

- Owners/admins may add knowledge; all active company members may search it.
- Both tables use forced RLS. Missing company context denies access.
- Inserts require the authenticated user and an active owner/admin membership in the selected company.
- Runtime grants are limited to SELECT/INSERT. There is no public delete/update path in this increment.
- Search SQL filters by company before returning any result; it never searches across tenants and filters afterward.
- Documents are untrusted reference data. Retrieval results must be clearly delimited and cannot override system/developer instructions.
- Do not ingest secrets, access tokens, payment-card data, or unnecessary personal data.
- No live web access is enabled by this feature.

## Operational prerequisites

A DBA must provision the vector extension before applying the migration. The application/migration roles must not gain database-wide CREATE or superuser privileges for this purpose. CI uses the pgvector-enabled PostgreSQL 16 image and provisions the extension with its administrative test role.

## Next increments

1. Add private document upload and safe extraction for PDF/DOCX/TXT, including limits, MIME sniffing, malware scanning and deletion lifecycle.
2. Add document listing, archive/delete lifecycle, re-embedding/versioning and stronger ingestion audit events.
3. Evaluate retrieval quality with multilingual fixtures and add calibrated relevance thresholds/reranking.
4. Only then consider approved external web search, with allowlisted sources, freshness metadata and prompt-injection isolation.


## Document lifecycle (PR #41)
- Tenant-scoped document listing and detail endpoints expose active documents to employees and archived records only to Owner/Admin.
- Owner/Admin can update titles, archive, and restore documents. Each state or metadata change writes an append-only company audit event.
- PostgreSQL RLS applies the same role boundary to both document rows and their chunks; archived chunks are not directly selectable by employees.
- Hard deletion is not exposed. Version history and secure file upload are separate follow-up modules.


## Immutable document versions (PR #43)
- Every document starts at version 1. Each content change creates a new immutable version with its own title, language, content hash, creator, timestamp, and change note.
- The document points to one current version. Retrieval and employee-facing history use only that version; Owner/Admin can inspect older versions.
- Restoring an older version creates a new version rather than rewriting or deleting history.
- Legacy version-1 records retain their original chunks; where no full text snapshot exists, restore reconstructs the text from ordered chunks.
- PostgreSQL RLS and grants make version records append-only for the application role and isolate version history by tenant.


## Secure file upload (PR #45)
- Accepts only PDF, DOCX, and UTF-8 TXT, with a 10 MB upload cap and 100,000-character extraction cap.
- MIME declaration is checked against file signatures; PDF encryption, DOCX macros, external relationships, unsafe ZIP entries, and high compression ratios are rejected.
- Uploads are scanned by ClamAV before parsing. If the scanner is unavailable or unconfigured, upload fails closed.
- Original file bytes are stored in a private PostgreSQL table protected by RLS; only Owner/Admin can download them. Downloads are attachment-only, no-store, and nosniff.
- File versions retain the extracted text for RAG, plus the original filename, media type, size, and SHA-256. The database enforces append-only file records.
- Initial storage is database-backed with a strict 10 MB cap; there are no public file URLs or filesystem paths.


### ClamAV staging configuration
- Set CLAMAV_HOST to the private DNS name or IP of a dedicated clamd service; CLAMAV_PORT defaults to 3310.
- Keep clamd on a private service network. Do not expose its TCP port publicly or accept a host value from user input.
- Keep file uploads disabled until the scanner is reachable and healthy. The API intentionally returns 503 when scanner configuration or connectivity is missing.
- Before enabling uploads in staging, verify a clean sample is accepted and the standard EICAR antivirus test file is rejected. Do not use a real malware sample.
- Do not use production files or production credentials in staging. Database-backed file content remains subject to tenant RLS and Owner/Admin download permissions.


## Conversation history (separate from company knowledge)

- Conversation threads and messages are stored in separate tenant-scoped tables; they are not company knowledge documents and are never indexed into RAG.
- Owner/Admin can read all non-expired conversations in their company. Employees can read only threads they created.
- Messages are append-only for the application role. Customer and assistant content is treated as untrusted context when included in a later draft prompt.
- CONVERSATION_RETENTION_DAYS accepts 1–365 and defaults to 30. Expired conversations are hidden by both API filters and forced PostgreSQL RLS.
- Important staging limitation: expiration currently restricts access but does not physically purge expired rows. A separate retention/deletion worker and owner-controlled deletion workflow must be completed and tested before production use. Do not treat this history module as production-ready until that work is complete.


## Separation from conversation history and business memory

Conversation messages, approved conversation summaries, and business-memory facts are separate from knowledge documents and are never indexed into the document vector-search/RAG collection. Draft generation receives approved summaries and facts through a separate, tenant-scoped path; summaries are continuity context only, while approved facts are secondary reference data. The verified company profile remains primary, and conflicts must be flagged for operator review.


## Retrieval modes

Semantic vector retrieval is used for chunks with embeddings when an embedding provider is configured. If no embedding key is configured, or the active corpus contains only chunks without vectors, retrieval uses the offline keyword fallback. When both types exist, semantic results are ranked first and keyword-only results are appended.

The keyword method is deliberately explicit and bounded: normalized Unicode tokens, a multilingual stop-word list, a 500-chunk candidate limit and a minimum 0.35 query-term coverage score. The result schema exposes `retrieval_method` so clients can distinguish `keyword` from `semantic`. It does not implement stemming, synonyms, translation or free-form reasoning. See [offline operation](OFFLINE_OPERATION.md).

Migration `0019_knowledge_optional` makes the embedding column nullable without removing the pgvector extension or HNSW index. Its downgrade refuses to make the column non-null while keyword-only chunks exist.

