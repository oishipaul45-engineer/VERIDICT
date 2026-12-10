# Exception boundary review

The following 28 `BLE001` boundaries were inspected individually. They remain broad because the listed fallback or fail-closed behavior must also cover unexpected third-party parser, SDK, or provider failures. No lint rules are suppressed.

1. `adversarial_v4.agent`: abstain if model generation or validation fails.
2. `adversarial_v4.collect_evidence`: omit uploaded evidence if retrieval fails.
3. `ai_tribunal.run_tribunal` analyst: abstain when the provider fails.
4. `ai_tribunal.run_tribunal` judge: withhold the verdict when the provider fails.
5. `evidence.trusted_document`: reject an original whose parser or screening fails.
6. `evidence.inspect_document`: quarantine when untrusted file screening fails.
7. `evidence.upload` extraction: reject a document that cannot be extracted.
8. `evidence.upload` screening: quarantine the document on any screening failure.
9. `evidence_v162.verify_passage`: leave an original-page verification unusable on parser failure.
10. `expand_universe.download`: report a single provider job as failed rather than discard other symbols.
11. `forecast_pro.fetch`: fall back to the local snapshot when download or decoding fails.
12. `hybrid_security.inspect`: require security review when semantic classification fails.
13. `intelligence.investigate` analyst: abstain when a model provider or response fails.
14. `intelligence.investigate` judge: withhold a verdict when the judge call fails.
15. `macro_v143.download_macro`: retry a failed independent macro provider job.
16. `market.refresh`: report an individual failed symbol while other jobs continue.
17. `official_v16.screen_passage`: quarantine if semantic screening fails.
18. `official_v16.import_document`: reject arbitrary PDF parser failures without indexing partial data.
19. `quant_v3.download`: retry an individual failed provider request.
20. `security_v20.document_check`: mark original evidence unusable on any parser or screening failure.
21. `shocklab_v17.analyse`: mark authentication unavailable and preserve the production forecast.
22. `studio.safe_indexed_rows` enumeration: exclude evidence if original-file enumeration fails.
23. `studio.safe_indexed_rows` verification: exclude a document if original-byte revalidation fails.
24. `studio.index` screening: quarantine a document when screening fails.
25. `studio.index` extraction: report an individual malformed document and preserve the previous index.
26. `studio.index` enumeration: reject a failed source collection and preserve the previous index.
27. `tribunal_v11.collect`: omit uploaded evidence when retrieval fails.
28. `tribunal_v11.agent`: abstain if the model provider or response fails.

The two narrowed boundaries are `tribunal_v11.news` (network, XML and invalid response errors) and `history_v2.long_history` (provider, decoding and data errors). The latter retains `RuntimeError` for provider adapters and falls back to the local snapshot.

The December 2026 verification still reports 28 BLE001 findings. PDF extraction and source enumeration remain broad fail-closed parser boundaries; public document-indexing failures now return generic messages and log only exception types. The official filing import likewise avoids returning provider or parser exception text. Portfolio risk and ShockLab return safe unavailable messages for calculation and alignment errors. No broad exception rule is globally suppressed.

The subsequent filing metadata parser catches file, PDF and extraction errors and requires a matching SHA256 before using its result. Original document and semantic screening boundaries remain fail-closed. The latest measured Ruff result remains 28 BLE001 findings; provider and untrusted-parser boundaries have not been narrowed merely to change the count.

Research request, Gemini request and concurrency limits are process-local. The ASGI middleware limits body sizes before JSON parsing, including chunked requests; a proxy limit can provide defense in depth. API authentication, CSRF and rate limits have regression tests.
