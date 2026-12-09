# Exception boundary review

This records the remaining broad catches after reviewing the 37 findings. They are not lint suppressions. In particular, parsers and model providers can raise exceptions outside a stable public hierarchy; their failures must not turn untrusted evidence into verified evidence or a model failure into a forecast.

- `adversarial_v4.agent`: abstain on any model/provider or response failure; `collect_evidence`: omit unavailable uploaded evidence.
- `ai_tribunal.run_tribunal` (agent and judge): abstain on any SDK/provider failure. `generate` retries only specified transient status codes and re-raises all other failures.
- `evidence.trusted_document`, `inspect_document`, and both upload extraction/screening boundaries: malformed third-party file parsers fail closed and cannot introduce trusted passages.
- `evidence_v162.verify_passage`: a PDF parser failure returns an unusable passage.
- `expand_universe.download`, `forecast_pro.fetch`, `macro_v143.download_macro`, `quant_v3.download`, and `market.refresh`: independent provider jobs report or fall back on provider/decoder errors without discarding other symbols.
- `history_v2.long_history`: provider failures fall back to a local historical snapshot; no synthetic market data is invented.
- `hybrid_security.inspect` and `official_v16.screen_passage`: a failure of semantic screening requires review or quarantine.
- `intelligence.investigate` (analyst and judge): unknown provider/response errors abstain rather than produce claims.
- `official_v16.import_document`: arbitrary PDF parser errors reject the import; the previous index remains available.
- `security_v20.document_check`: PDF decoding or screening failure marks the document unusable.
- `shocklab_v17.analyse`: unavailable independent document authentication marks the event unverified and leaves the production forecast unchanged.
- `studio.safe_indexed_rows` (file enumeration and document revalidation): any extraction or screening failure excludes evidence; `studio.index` (document screening, file extraction, and directory enumeration): preserve quarantine and the previous index on failure.
- `tribunal_v11.news`: unavailable or malformed provider responses return an unavailable feed; `collect`: unavailable uploaded documents are excluded; `agent`: provider errors abstain.
- `main.bootstrap_market_on_render` worker: log unexpected refresh failure and retry so startup is not blocked.

The remaining public research limits are process-local: 120 requests/minute per observed client, plus Gemini request and concurrency limits. JSON model fields are bounded where declared, and document inspection bounds decoded payloads; request bodies are nevertheless read before Pydantic validates field lengths, so a deployment-level request-size limit is still needed. API authentication, CSRF and rate limits are covered by regression tests.
