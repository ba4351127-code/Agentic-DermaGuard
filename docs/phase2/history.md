# Member 3 integration handoff

Branch `feature/history-integration` starts at `72f52550048a216401df02121cff29fa026984b5`. The additive router is ready for coordinator review. The release app still exposes its original routes. Use `git rev-parse feature/history-integration` to identify the local handoff commit.

## Coordinator setup

1. Select an approved, active Supabase project with email/password sign-in enabled. Configure the confirmation email and approved redirect origin, session lifetime and provider rate limits. Both projects visible during implementation were inactive. Registration, login, refresh, expiry and logout were exercised against a mocked Auth HTTP transport. Live email delivery and session revocation still require provider acceptance testing.
2. Set the following variables in the **server process**. Keep configuration files outside Git.

| Variable | Required value |
| --- | --- |
| `SUPABASE_URL` | Approved HTTPS project origin, without an API path |
| `SUPABASE_PUBLISHABLE_KEY` | That project's `sb_publishable_` key. The backend never needs a service-role key |
| `DERMAGUARD_HISTORY_DB` | Absolute SQLite file path in an existing service-account-only directory outside the web root, worktree, synchronized folders and shared temp |
| `DERMAGUARD_MODEL_VERSION` | Verified release model identifier for screenings that exit before A2. Native A2 version takes precedence when present |
| `A0_MODEL_DIR`, `A2_MODEL_DIR` | Read-only artifact directories specified in the coordination README |

3. Review the proposed local SQLite storage provider. Start **one application process and one router instance per database**, using a private encrypted volume and a restricted Windows directory ACL. Initialization applies the numbered migration transactionally. SQLite has no database roles or native RLS. Authorization is enforced by the API and owner-scoped repository reads, with composite lesion ownership and a database consent trigger. Direct filesystem/database access is privileged. Never expose this DB via a data API. A hosted database or external object bucket requires a separate approved provider and its access policies.
4. Review runtime dependencies `httpx` (tested 0.29.0), ReportLab (tested 4.4.7), and test-only `pypdf` (tested 6.4.2). Pillow, FastAPI, multipart and SQLite are reused. No shared environment or dependency manifest changes. For deployment use a coordinator-managed environment with reviewed compatible versions.
5. In integration-owned wiring use `from backend.history.api import configured_router` and `app.include_router(configured_router())`. Preserve router shutdown so active work drains. Configure explicit frontend CORS origins, GET/POST/DELETE, Authorization, Content-Type and Last-Event-ID headers. Configure TLS, upstream upload/concurrency limits and SSE streaming without proxy buffering. For a single limit across legacy and v2 inference, coordinate a shared admission gate in root wiring. This branch limits v2 to one job.
6. Integrate Member 1's modules at their documented import paths. The default adapters import `backend.visuals.gradcam.generate_gradcam` and `backend.explainability.comparison.compare_lesions` lazily. Supply Member 2 functions to `configured_router(visuals={"quality_overlay": quality_fn, "segmentation_mask": mask_fn})` when available. Coordinate additive fields below before frontend release.

## Identity and data lifecycle

Supabase Auth verifies each protected request at its project-specific user endpoint. Only authenticated, non-anonymous identities are accepted. Identity and authorization come from that response. Client owner fields have no authority. Bearer tokens stay outside history and event payloads. Public auth responses allow-list session fields. Keep tokens out of URLs and logs, use a short access-token lifetime and clear the client session after logout. Supabase revokes refresh capability on sign-out. An already issued access token can remain usable until expiry. Browser clients should use authenticated fetch for SSE, images, and PDFs. No cookie-based credentials are used. [Supabase Auth sessions](https://supabase.com/docs/guides/auth/sessions)

Creating a screening records context, consent choice and timestamp, owner, lesion and model version. The worker stores the full Phase 1 result, including agent evidence. Only explicit `retain_images=true` enables private source and visual retention. Source bytes must decode as JPEG/PNG to enter the bucket. Bounded multipart uploads can temporarily spool during request processing. Place the process temp directory on the protected volume too. The store contains no bearer tokens or public object links. Proxy downloads require fresh authorization and carry no-store headers.

The private bucket is an SQLite BLOB table sharing transactions with history. A failure during creation rolls back the screening and source together. A failed final write rolls back that batch of visuals and the result, then marks the job failed if storage is writable. A previously committed consented original remains available for owner deletion. On single-process startup, unfinished jobs become failed. Users may retry with a new screening. Deletion cascades to evidence, events and consent, removes the last empty lesion group and uses SQLite secure deletion. The profile identity may remain. Encrypted volume, backup retention/erasure and crash-dump handling are deployment responsibilities. No PDF or comparison copy is persisted. History remains until owner deletion. Automatic expiry requires a coordinator retention policy.

## HTTP interface

All paths below are relative to `/api/v2`. Read endpoints and screening writes require `Authorization: Bearer <access-token>`. Foreign UUIDs return 404. JSON errors contain `error.code`, `error.message` and `error.request_id`.

| Method and path | Input and result |
| --- | --- |
| POST /auth/register | JSON email/password. Returns confirmation_required or a provider session |
| POST /auth/login | JSON email/password. Returns access_token, refresh_token, token_type, expires_in |
| POST /auth/refresh | JSON refresh_token. Replace the client session with the response |
| POST /auth/logout | Authenticated. Signs out the current session, 204 |
| POST /screenings | Multipart image, optional image_id, age, sex, lesion_location, retain_images and lesion_id. Omit lesion_id for a new lesion. 202 |
| GET /screenings | Newest first. Optional limit 1–100, opaque cursor and lesion_id filter. Items expose lesion_id for grouping and report_available |
| GET /screenings/{id} | Screening summary and exact Phase 1 result, null while unfinished. Terminal summary includes recommendation |
| GET /screenings/{id}/events | Authenticated SSE. Send integer Last-Event-ID for exclusive replay |
| GET /screenings/{id}/image | Private source bytes, 404 when absent |
| GET /screenings/{id}/visuals | Available assets and per-kind capability state |
| GET /screenings/{id}/visuals/{kind} | Authorized PNG or 404 |
| POST /screenings/{id}/compare | JSON baseline_screening_id. Both screenings must be completed, distinct, same owner and lesion, earlier baseline |
| GET /screenings/{id}/report.pdf | In-memory attachment for a completed screening. Optional baseline_screening_id selects a comparison |
| DELETE /screenings/{id} | 204 after committed deletion. Active jobs return 409 |

Example creation using synthetic development data in PowerShell:

```powershell
curl.exe -X POST "$origin/api/v2/screenings" -H "Authorization: Bearer $accessToken" -F "image=@synthetic.png" -F "retain_images=false"
```

Example accepted response, with illustrative identifiers:

```json
{"screening_id":"32430ecd-49e5-40da-8ba1-010bc58f0511","status":"queued","created_at":"2026-12-23T09:00:00+00:00","events_url":"/api/v2/screenings/32430ecd-49e5-40da-8ba1-010bc58f0511/events","result_url":"/api/v2/screenings/32430ecd-49e5-40da-8ba1-010bc58f0511"}
```

Use the detail's lesion_id in a subsequent multipart request. To select a pair, POST `{"baseline_screening_id":"32430ecd-49e5-40da-8ba1-010bc58f0511"}` to the later record's compare route. When measurements cannot be supported, `comparison.lesion` contains `{"available":false,"reliability":"unavailable","note":"Registered images and quality-checked masks are required."}`. Decision and confidence fields come from the stored individual screenings. Acquisition differences limit interpretation.

## Event and evidence contracts

The original pipeline function executes in a worker thread with invocation-local wrappers around its two agent dispatch functions. These emit actual boundaries without global monkeypatches or a second copy of safety policy. The adapter depends on those two private Phase 1 dispatch points. Re-run sequencing and output-equivalence tests if the pipeline changes. A2 and A3 retain the release execution order. Validation, seven agents, optional visuals and persistence make ten stages. Progress counts resolved stages including explicit skips. It estimates no elapsed or remaining time. Terminal events point to result_url after the database transaction commits. SSE disconnect ends the subscription, while inference continues. Replay reads the ordered per-screening journal. An active connection rechecks provider identity on each one-second poll. Size and concurrency limits return 413 and 429 respectively.

Each optional visual function accepts `(screening_id, source_bytes, phase1_result)` and returns `(png_bytes, metadata)` or None. Each receives a private copy of the result. The worker verifies PNG dimensions against the source. Grad-CAM uses the native A2 result for this screening and requires target_class, method and model_version. Quality overlays require quality.status and normalized flags with code, severity and bounds. Single-channel masks require labels including background ID 0. A provider must explicitly set mask_reliable=true for comparison. Providers can decline an image. Exceptions yield a failed capability with a sanitized warning. Pending capabilities resolve to available, failed or unavailable.

Historical measurements require two retained sources and masks, A1 PASS in both records, explicit mask reliability, and Member 1 reporting available=true and reliability=passed_checks after registration. The service verifies metric ranges and suppresses unsupported measurements and narrative. The PDF includes only the explicitly selected reliable comparison. Reports omit missing visual evidence and label attribution separately from measured features.

## Verification and policy

Use the coordination interpreter with read-only A0/A2 model directories and an isolated dependency directory on PYTHONPATH. Run `python -m pytest -q tests/phase2_history tests/test_api.py tests/test_pipeline.py` for focused and compatibility checks, or `python -m pytest -q tests` for the repository suite. Leave the optional real-image acceptance environment variables unset. All new image fixtures are synthetic.

The full run passed 143 tests and skipped four optional real-image tests. Coverage includes real frozen-A0 rejection, injected deterministic full-pipeline output equivalence, A1 short circuit, replay, saturation, owner isolation, consent, atomic failure recovery, PDF parsing, comparison safeguards, and Phase 1 compatibility. A separate read-only adapter check invoked Member 1's comparison code on identical synthetic views and masks. It returned passed_checks, IoU 1.0 and fractional area change 0.0. Live Supabase, deployed CORS/proxy behavior, real Grad-CAM rendering through the assembled application and Member 2 provider output still need integration verification.

Offline CONF_TAU=0.95 and MARGIN_TAU=0.15, mandatory referral classes mel/bcc/akiec, and offline log-only A0 remain as recorded. The release README describes Option B approval as pending, while the assignment describes it as approved. The coordinator owns reconciliation. Leave DERMAGUARD_AUTO_TRIAGE_MIN_CONFIDENCE and DERMAGUARD_LESION_REFER_THRESHOLD unset. Live AUTO_TRIAGE remains disabled.
