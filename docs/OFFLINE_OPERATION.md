# Offline operation without an OpenAI API key

VANDAL can continue to perform several useful business workflows when `OPENAI_API_KEY` is absent. This is a reduced-capability mode, not a local generative language model.

## Available without an external model

- The deterministic decision planner classifies supported request types, identifies missing information and risks, and stores an auditable plan for a human operator.
- Company knowledge text and supported files can be ingested, versioned and stored without generating embeddings.
- Knowledge retrieval uses bounded local keyword matching over the active version of documents belonging to the authorized company.
- Owners/admins can review and record the disposition of a task plan. Review never sends messages, books appointments, issues refunds or executes other external actions.

## How keyword fallback works

The application normalizes Unicode text, case-folds it, removes combining marks, filters a small multilingual stop-word list and matches tokens in the document title and passage text. It examines at most 500 recent active chunks and requires a minimum query-term coverage score of 0.35. Results identify their method as `keyword`; they are not semantic similarity scores.

This fallback does not provide stemming, synonyms, translation, intent inference or generated answers. A phrase written with different inflections or synonyms may not match. Operators must inspect the cited source and verify the information before using it.

## When embeddings are configured

Set `KNOWLEDGE_EMBEDDINGS_MODE=keyword` to force this mode even when an OpenAI key remains configured. In the default `auto` mode, when an embedding provider key is present, VANDAL continues to use semantic retrieval for chunks that have vectors. It also checks keyword-only chunks and can return them alongside semantic results. Existing keyword-only chunks are not silently re-embedded; a separate, controlled re-indexing process would be needed to create vectors later.

## File and database safeguards

- File uploads still require the configured malware scanner and supported-file validation. If scanning is unavailable, upload fails closed.
- Knowledge reads remain restricted by company ID, active document status, current document version and PostgreSQL Row-Level Security.
- Candidate retrieval is capped; unbounded whole-corpus scanning is not used.
- Migration `0019_knowledge_optional` allows nullable embeddings. Downgrade refuses to proceed while any keyword-only chunk remains; it never deletes such content automatically.

## Capability boundary

Without a generative provider, VANDAL does not produce free-form customer replies, summarize arbitrary documents, translate or reason beyond the deterministic workflows shipped in the application. This separation is intentional: useful business operations remain available, while features that require a generative model are reported as unavailable instead of being simulated.
