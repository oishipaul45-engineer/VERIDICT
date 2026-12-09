# VERIDICT

An evidence-driven financial research and education platform.

## Competition rules

- Only organiser-provided datasets may be used for market facts.
- External market retrieval is disabled in the competition application.
- No deanonymisation of companies or dates.
- Judges can inject feed items and re-run security analysis.
- Unverified claims cannot change market forecasts.
- Paper research only. No real trades or brokerage connections.

## Models and technology

- Python, FastAPI, SQLite, JavaScript, React and Vite.
- Sentinel: deterministic pattern matching and similarity screening.
- Tribunal: deterministic analytical roles and rule-based adjudication.
- No hosted LLM is currently used at runtime.
- Market forecasting is disabled until the official dataset is validated.

## AI disclosure

OpenAI ChatGPT was used as an AI coding assistant for architecture,
implementation, debugging, interface development and documentation.

## Current limitations

Official dataset ingestion, model retraining and evidence-grounded
market forecasting remain pending. Feed analysis currently performs
rule-based security screening rather than factual verification.
Injected feed items are held in memory for the current server session.

## Risk disclosure

For research and education only. Not investment advice.
No real money, real trades or brokerage connections.

## Competition Studio

- Local CSV, JSON, XLSX, PDF, TXT, Markdown and ZIP indexing.
- SHA-256 document fingerprints and passage identifiers.
- BM25 evidence retrieval.
- Persistent SQLite judge feed and analysis audits.
- Rule-based security screening and conservative forecast withholding.
- Indexed passages are not independently verified facts.
- Market schema validation and calibrated forecasting require the official dataset.
- ShockLab currently screens events; quantitative stress tests are pending.
- Time Machine currently displays audit history, not historical market replay.

## AI Tribunal

VERIDICT uses Google Gemini 3.5 Flash-Lite through the
Google GenAI SDK for independent Bull, Bear, Forensic
and Judge reasoning.

Quarantined feed text is excluded from model requests.
No search grounding or external market retrieval is enabled.
Model-generated commentary is not independently verified.
Forecasts remain gated until official market data is validated.

ChatGPT was used as an AI coding assistant.
