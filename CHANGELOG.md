# Changelog

All notable changes to the Qeet ID Python SDK are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Webhook events for account rights and consent.** `WebhookEventType` names `user.erased` (an account erased
  at its owner's request), `consent.withdrawn` (a person withdrew an application's access), and
  `consent.purpose_granted` and `consent.purpose_withdrawn` (a person answered a consent purpose), as the API now
  sends them.
- **Test organizations:** `client.organizations.test_organizations.list(organization_id)` and
  `.get(organization_id, test_organization_id)`, and `Organization["parent_organization_id"]`, set only on a test
  organization. Creating, joining, resetting and deleting one refuse API keys, so they aren't wrapped.
- **`test_organization`** in `AccessTokenClaims` and `Introspection`: `True` on a token issued in a test
  organization, absent elsewhere.
- The contract snapshot (`tests/contract/openapi.json`) follows the server's API documents with test organizations.
- **Delegation chains (RFC 8693).** `AccessTokenActor` and `Introspection["act"]` carry `actor_type`, `agent_id` and
  the nested `act`; `qeet_id.tokens.delegation_chain(act)` lists the actors from the first to act for the person to
  the current one, and `is_delegated(claims)` says whether anyone acts. `Introspection` adds `exchange_depth`, and
  `oauth.introspect(..., explain=True)` adds `delegation`, the chain explained hop by hop with each scope removed and
  why, a `summary` and `trace` lines.
- **`applications.delegation`:** `get_policy` and `set_policy` for the organization's ceilings (chain depth, the scopes
  a delegated token may hold, and `may_act`), and `explain` for one delegated token by its jti.
- **Workload identity federation.** `QeetID(trust_source_id=..., identity_token=...)` (and `AsyncQeetID`) swaps
  the workload's own token for a service principal's access token (RFC 8693 token exchange, no client secret),
  cached and renewed; `scopes` narrows it. `qeet_id.workload` holds the identity token sources:
  `identity_token_from_file` (Kubernetes), `identity_token_from_env` (GitLab CI), `github_actions_identity_token`,
  `google_identity_token`, `azure_managed_identity_token`, or any callable (AWS `sts:GetWebIdentityToken`).
  Settings may come from `QEET_ID_TRUST_SOURCE_ID` with `QEET_ID_IDENTITY_TOKEN_FILE` or `QEET_ID_IDENTITY_TOKEN`.
  `oauth.workload_token_grant` runs one exchange.
- `workload_identity`: the platform presets, `trust_sources` (list, create, get, update, delete, test a token) and
  `rules` (list, create, get, update, delete).
- The contract snapshot carries the workload identity operations from the server's
  `feat/workload-identity-federation` branch; regenerate it from `origin/develop` once that lands.
- **`qeet_id.mcp`:** `protected_resource_metadata` (RFC 9728), `www_authenticate` (RFC 6750 §3, RFC 9728 §5.1) and
  `challenge_for`, which turns a token guard's or verifier's refusal into the status and `WWW-Authenticate` header MCP
  clients follow.
- **`oauth.register_client`:** RFC 7591 registration of a public client, without the API key and never retried; its
  refusals are `OAuthError`s `invalid_redirect_uri` and `invalid_client_metadata`.
- **Self-registered applications:** `applications.approve`, `applications.get_self_registration_policy` and
  `applications.set_self_registration_policy`; `Application` gains `registration`, `external_client_id`, `verified`,
  `pending_approval`, `approved_at`, `approved_by` and `last_used_at`.
- **Sign-in by phone.** `auth_policies.get_phone_sign_in` and `auth_policies.update_phone_sign_in` read and replace an
  organization's sign-in by SMS or WhatsApp (`PhoneSignInSettings`); second-factor types include `"whatsapp"`.
- Dormant-admin and grant-spike alerts: `audit_logs.anomalies.get_privilege_alert_settings` and
  `update_privilege_alert_settings` (`PrivilegeAlertSettings`, `PrivilegeAlertSettingsUpdateParams`), and
  `audit_logs.anomalies.suspend`, which suspends the account an anomaly is about and resolves it
  (`AnomalySuspension`). `AuditAnomaly` gains `details` and `resolution`, and the reasons `dormant_admin`,
  `admin_reactivated` and `grant_spike`.

### Changed

- The contract snapshot adds the four delegation operations from the server's delegation branch; the rest still follows
  `origin/develop` 3398fda6.

### Security

- **`organization_id` on `TokenVerifier` and `AsyncTokenVerifier` (and their `from_discovery`).** Every organization's
  tokens share one issuer, and tokens requested without a resource (a service principal's always) share one audience,
  so a verifier checking only the issuer and audience took another organization's token. With `organization_id` (an
  ID, or a list), a token whose `organization_id` isn't exactly one of them, or has none, is refused with the new
  `TokenVerificationError` code `invalid_organization`. An empty ID or list raises `ValueError`. The README, the
  docstrings and `examples/protect_an_api.py`, which now requires `QEET_ID_ORGANIZATION_ID`, pass it.

## [0.2.0] — 2026-12-17

Follows the API's rename of tenant to organization, and its single OAuth token endpoint. The API accepts
no old names alongside the new ones, so 0.1.0 can't call it: upgrade, then rename in your code as below.

Follows the API as of the 2027.1.0 release.

### Changed (breaking)

- **`email_templates.update` takes the template's words in the API's new shape**, as do the `draft` of
  `email_templates.preview` and `email_templates.send_test`: `content` (`subject`, `preheader`, `heading`,
  `message`, `button_text`), `translations` by language and `default_locale`. The API no longer reads `subject`,
  `body` or `options`, so the old call no longer saves anything. `EmailTemplate` has `kind`, `content`,
  `translations` and `default_locale` in place of `subject`, `body` and `options`; `EmailLocalizedContent` has the
  new parts; `EmailTemplateOptions` is gone. To update: `update(org, key, subject=s, body=b)` becomes
  `update(org, key, content={"subject": s, "heading": h, "message": m})`.
- **Organization, not tenant, everywhere.** `client.tenants` is `client.organizations`
  (`AsyncTenants` is `AsyncOrganizations`); every path under `/v1/tenants/{id}/…` is
  `/v1/organizations/{id}/…`, and `/v1/users/{id}/tenants/{id}/…` is `/v1/users/{id}/organizations/{id}/…`.
  Every `tenant_id` argument, request field and response field is `organization_id`. Types:
  `Tenant` → `Organization`, `TenantUpdateParams` → `OrganizationUpdateParams`, `TenantDeletion` →
  `OrganizationDeletion`, `TenantBranding` → `OrganizationBranding`, `TenantRateLimits` →
  `OrganizationRateLimits` (its `tenant` bucket is `organization`). `home_tenant_name` is
  `home_organization_name`; a decision's `decided_by.model` and an email template's `delivery_scope` say
  `organization`.
- **Access tokens** carry `organization_id` in place of `tenant_id`: `AccessTokenClaims` follows.
- **Webhooks:** an event's `organization_id` replaces `tenant_id` (`construct_webhook_event` requires it), and
  `tenant.suspended`, `tenant.reactivated` and `tenant.deleted` are `organization.suspended`,
  `organization.reactivated` and `organization.deleted`.
- **One token endpoint.** The authorization-code, refresh, token-exchange, device and CIBA grants post to
  `POST /v1/oauth/token`, with `grant_type` choosing the grant; `/v1/oauth/token-code` is gone.
- **Agent tokens** (`agents.create_token`) are the client-credentials grant at `POST /v1/oauth/token`: the
  agent's id and secret go as HTTP Basic client credentials, in place of a JSON body to `/v1/agents/token`. A
  refusal is an `OAuthError` (`invalid_client`, or `unauthorized_client` for an agent that isn't active), and
  `AgentToken` gains `expires_at`. Asking again only issues another token, so the call is retried like a read.
- `organizations.update` no longer takes `plan`, which the API refuses there, and takes `logo_url`;
  `Organization` gains `logo_url`, its `plan` may be `starter`, and its `metadata` may be `None`.
- Every request body field, query parameter and enum value the SDK sends or expects was compared with the API
  documents, and these follow them:
  - `users.list(mfa=…)` takes `"on"` or `"off"`: a boolean was sent as `true`/`false`, which the API refuses with
    400. It also takes the API's newer filters `admins_without_mfa`, `in_group`, `id` and `email` (each a list,
    sent repeated), `include_deleted`, `sort` (`created`, `name`, `last_seen`) and `order` (`asc`, `desc`).
  - `User.status` may be `deleted`, with `deleted_at`, on a member listed with `include_deleted`.
  - `audit_logs.anomalies.update_settings` takes `AuditAnomalySettingsUpdateParams`, with `enabled`,
    `score_threshold` and `min_baseline_events` all required (an update replaces all three);
    `AuditAnomalySettings` gains `organization_id`.
  - `SecurityPolicyUpdateParams` drops `password_min_length` and `password_complexity`, which the API retired
    and ignores, and `mfa_enforced_since`, which is read-only (it stays on `SecurityPolicy`).
  - `BotActivity`'s verdicts are `items`, as the API sends them, not `recent`.
  - `IPRuleList` gains `truncated`.
  - `SAMLConnectionUpdateParams` takes `allow_idp_initiated`, and `SAMLServiceProviderCreateParams` and
    `SAMLServiceProviderUpdateParams` take `status`.
  - Enum values the API added: `audit.chain_checkpoint_gone` and `audit.chain_checkpoint_unsigned` on an audit
    chain verification, `expired` on a data export.

### Added

- **ML-DSA tokens (post-quantum).** `TokenVerifier` and `AsyncTokenVerifier` (and their `from_discovery`) take
  `post_quantum=True` to verify the tokens of applications signed with ML-DSA-65 or ML-DSA-87 (FIPS 204, RFC 9964).
  Each key refresh reads the discovery document, which must name the same issuer, and fetches its `pq_jwks_uri`
  (`/.well-known/jwks-pq.json`; https, on `jwks_uri`'s origin), or its `jwks_uri` where post-quantum tokens are
  off. Each key verifies only its own algorithm; without `post_quantum` only ES256 is accepted. Needs
  `cryptography` 48 or later with ML-DSA; elsewhere an ML-DSA token is refused with `unsupported_algorithm`.
- `users.set_password(..., change_at_next_sign_in=True)` sets a temporary password, changed at the next sign-in.
- `auth_policies.update(..., sign_up_email_verification="strict" | "soft")`, and the field on `AuthPolicy`.
- `applications.update(..., disabled=..., skip_consent=...)`, and `disabled_at` and `skip_consent` on `Application`.
- `sync_interval_minutes` on `ldap_connections.create` and `update`, and on `LDAPConnection`.
- `ended_reason` and `sign_in_grace_until` on `Subscription`; `required_plans` on `Entitlements`; `preheader` on
  `EmailTemplatePreview`.
- `encryption_keys.get(organization_id)`: what protects the organization's stored secrets (`EncryptionKeyPolicy`), where
  the API has key management on.

### Changed

- **Keys are cached for the key set's `Cache-Control` `max-age`**, from 30 seconds to an hour (`no-store` and
  `no-cache` count as 0); five minutes, as before, when it sends none.
- **Keys are never used more than an hour after they were fetched.** While the issuer can't be reached, the keys in
  hand keep verifying for up to an hour, not indefinitely; then tokens are refused with `jwks_unavailable` until
  the keys can be fetched again.
- The contract snapshot and webhook fixtures come from the server's `develop`, whose documents are
  `identity.yaml` and `access.yaml` (formerly `management.yaml` and `auth.yaml`), its event catalogue in
  `internal/developer/webhook`, and its request signing in `internal/platform/crypto/requestsig`.
- Docstrings and documents spell organization as the API does.

### Security

- **Token verifiers never follow a redirect** when they fetch discovery or a key set, even with an `http_client`
  that follows redirects. Such a client could be sent to plain http or another origin, and its keys trusted.

## [0.1.0] — 2026-11-05

The SDK, built against the API's five OpenAPI documents, with the coverage and behaviour of the Node.js and
Go SDKs.

### Added

- **Two clients on one core.** `QeetID` and `AsyncQeetID` (asyncio and trio), with the same 38 namespaces
  and 269 calls. The async client is the source; the sync one is generated from it (`scripts/unasync.py`).
- **Credentials:** an API key (`Authorization: ApiKey`), or a service principal's `client_id` and
  `client_secret`, exchanged for an access token that is cached, renewed a minute before it expires, shared
  by concurrent calls, and dropped when the API refuses it.
- **Configuration:** `base_url` (https except for loopback hosts), `timeout` (seconds or an
  `httpx2.Timeout`), `max_retries`, `default_headers`, `app_info` and `http_client`; per call,
  `request_options` with `timeout`, `max_retries` and `headers`.
- **Typed errors:** `QeetIDError` → `APIError` with `BadRequestError`, `AuthenticationError`
  (→ `SessionRevokedError`), `PaymentRequiredError`, `PermissionDeniedError`, `NotFoundError`,
  `ConflictError`, `ValidationError`, `RateLimitError`, `InternalServerError` (→ `ServiceUnavailableError`)
  and `OAuthError`; `NetworkError` → `RequestTimeoutError`; `WebhookVerificationError` and
  `TokenVerificationError`. API errors carry `status`, `code`, `message`, `request_id`, `detail`, `fields`,
  `metadata`, `retryable`, `retry_after`, `translation_key` and `headers`.
- **Retries that can't do anything twice:** `GET`, `DELETE`, read-only POSTs and requests carrying an
  `Idempotency-Key`, after no response, a timeout, 408, 429, 500, 502, 503, 504 or
  `409 idempotency.in_progress`; exponential backoff with jitter; `Retry-After` honoured up to 60 s. Never a
  401, so never `auth.session_revoked`.
- **Idempotency keys** on the nine creates the API makes idempotent, generated per call or the caller's own.
- **Pagination:** paged lists iterate every item (`for`, or `async for`); the async `list()` is also
  awaitable for one page. Whole lists are a `ListResult` with `truncated`.
- **Resources** for every call an API key may make in the identity, access, federation, developer and
  operations areas, with `TypedDict` requests and responses in `qeet_id.types`.
- **Webhooks:** `construct_webhook_event`, `verify_webhook_signature`, `sign_webhook_payload`,
  `WEBHOOK_HEADERS`, `WEBHOOK_EVENT_TYPES` and the `WebhookEvent` type. Several secrets during a rotation;
  five minutes of tolerance by default. Tested against deliveries made by the server's own signing code.
- **Access tokens:** `TokenVerifier` and `AsyncTokenVerifier`, with `from_discovery`. ES256 only, `kid`
  required, issuer and audience required, 30 s of leeway, a five-minute JWKS cache, a 30-second cooldown on
  refetching for an unknown `kid`, and cached keys kept through an outage.
- **OAuth:** client credentials (with `expires_in` and `expires_at`), authorization code, refresh, token
  exchange, device and CIBA polling, device and backchannel authorization, introspection, revocation,
  discovery, consent grants, device authorizations, signing keys, and a `TokenGuard` that introspects.
- **Logging** to the `qeet_id` logger: method, path, status, duration, attempt and request ID; never
  credentials, query strings, headers or bodies.
- `py.typed`; `mypy --strict` across the package, tests, scripts and examples.

### Differences from the Node.js SDK

- Names follow PEP 8: snake_case methods and namespaces (`api_keys`, `list_sessions`), acronyms in capitals
  in class names (`APIError`, `SAMLConnection`).
- OAuth clients authenticate with `client_secret_basic`, form-encoded first (RFC 6749 §2.3.1), rather than
  in the form body. The client-credentials grant is retried like a read.
- `groups.create` sends no `tenant_id`: the API takes the organisation from the credential.
- `PaymentRequiredError` for 402.

[Unreleased]: https://github.com/qeetgroup/qeet-id-python/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/qeetgroup/qeet-id-python/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/qeetgroup/qeet-id-python/releases/tag/v0.1.0
