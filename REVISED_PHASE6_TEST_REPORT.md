# Revised Phase 6 — offline test report

- Reconstructed backend from previously supplied code, not the live Windows workspace.
- Command: `cd phase6_check && PYTHONPATH=backend:. python -m unittest discover -s tests -q`
- Result: 93 tests passed, 0 failures, 0 errors, about 2 seconds.
- Baseline reconstructed Phase 6: 84 tests; new DIY: 9. In the user's actual repository expect about 119 tests (previous 92 + Phase 6 18 + DIY 9), subject to existing files.
- New tests: SQLite persistence and user isolation; duplicate completion idempotency; fake DynamoDB query/conditional write adapter and isolation; unverified AWS blocked; cross-language duplicate labels; invalid safety/budget/placement rejection; mocked Groq generation, cache, history-dependent regeneration and charges; consent/attempt cap/shared rolling-minute quota; invalid provider output no retry; FastAPI history/complete and production identity guard.
- Smoke run on supplied actual living room Phase 3 artifact: 33 objects, 6 candidate regions. Mocked proposal "Paper photo display"; cached replay 0 requests; completed history count 1; next mocked proposal contained both prior paper wall art and "Fabric tray liner"; only Fabric tray liner returned. 2 mocked requests, no real provider calls. The mock validates the pipeline, not LLM creativity.
- DynamoDB tested using injected fake client, not a provisioned table; Cognito middleware and AWS account verification/deployment pending.
- Frontend component provided; actual Windows Vite build and interactive UI not tested here (full frontend not available).
- Live Groq/Cloudflare requests: 0. Real AWS requests/resources: 0. Roboflow/Gemini/Amazon requests: 0.
- Safety filters are limited, language quality and physical fit are not verified; live model testing must occur only after approval. No KB or RAG used.
