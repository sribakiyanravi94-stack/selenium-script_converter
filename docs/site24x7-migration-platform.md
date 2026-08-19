# Synthetic Monitor Migration Platform → Site24x7

**A vendor-neutral platform for migrating Web Transaction (Synthetic Browser) monitors from any synthetic monitoring vendor into Site24x7 at scale.**

Codename: **Site24x7 Migrate** (analogous to AWS Migration Hub / Azure Migrate)

---

## 0. The one design decision everything hangs on

Before any component, fix the target format. For import/create flows, Site24x7 Web Transaction (Browser) expects a **Selenium IDE command model** — a JSON list of `{command, target, targets[], value}` steps (`.side`/`.json`) or equivalent `.txt` export — and the Terraform model mirrors this via `selenium_script` plus `script_type` (`side`/`txt`).

At the same time, many teams already maintain **Site24x7 advanced web script files** (Python-like command syntax such as `begin_step`, `load_page`, `click_element_by_css`, `select_frame_by_index`). Those are valid **source inputs** for migration. So the converter must parse them semantically and lower them into canonical steps, then emit importable `.side`/`.txt` for monitor creation.

That single fact reshapes the whole conversion engine: we are **not** doing extension-based conversion or naive text transforms. We lower every source format down to a **vendor-neutral Canonical Monitor Model (CMM)**, then emit the **Site24x7 Selenium IDE command JSON** plus a monitor configuration payload. Sources that are richer than the IDE command set (arbitrary Playwright/Python logic, custom helpers) generate manual-intervention flags because the target model is the constraint.

Everything below is built around that pipeline:

```
Source (any vendor) ──parse──▶ Canonical Monitor Model ──emit──▶ Site24x7 payload
                     adapter                            emitter
```

---

## 1. System architecture

```mermaid
flowchart TB
    subgraph Client
        UI[React Migration Wizard]
        AGENT[Optional Migration Agent CLI]
    end

    subgraph Edge
        GW[API Gateway / AuthN / Rate limit]
    end

    subgraph Control["Control plane (stateless services)"]
        DISC[Discovery Service]
        INGEST[Ingestion Service]
        CONV[Conversion Service]
        VAL[Validation Service]
        AI[AI Assist Service]
        IMPORT[Site24x7 Import Service]
        REPORT[Reporting Service]
    end

    subgraph Framework["Adapter / Plugin framework"]
        AD1[Datadog adapter]
        AD2[New Relic adapter]
        AD3[Checkly adapter]
        ADN[... n adapters]
        EMIT[Site24x7 emitter]
    end

    subgraph Async["Async plane"]
        Q[(Job Queue)]
        WORK[Worker pool]
    end

    subgraph Data["Data plane"]
        PG[(PostgreSQL — jobs, monitors, mappings)]
        OBJ[(Object store — scripts, bundles, artifacts)]
        VAULT[(Secrets Vault)]
        CACHE[(Redis — progress, dedupe, idempotency)]
    end

    subgraph Obs["Observability"]
        LOG[Structured logs]
        MET[Metrics]
        TRC[Tracing]
        AUD[Audit log store]
    end

    UI --> GW
    AGENT --> GW
    GW --> DISC & INGEST & CONV & VAL & IMPORT & REPORT
    DISC & INGEST --> Framework
    CONV --> Framework
    CONV --> AI
    IMPORT --> EMIT
    Control --> Q --> WORK --> Control
    Control --> PG & OBJ & CACHE
    Control --> VAULT
    Control --> Obs
```

**Why stateless control services + async workers:** a 5,000-monitor migration is a long-running, bursty, retry-heavy workload. HTTP request/response can't hold it. The wizard kicks off a **migration job**; everything real happens on the worker pool draining the queue, and the UI polls job/step state. This is the same shape as AWS Migration Hub: the console is a thin view over asynchronous discovery and replication jobs.

---

## 2. The Canonical Monitor Model (CMM) — the heart of extensibility

Every adapter's only job is: *vendor format → CMM*. The emitter's only job is: *CMM → Site24x7*. Adding a vendor is one new parser, zero changes elsewhere. Adding a new **target** (say, migrating *out* of Site24x7 later) is one new emitter. This decoupling is the entire reason the platform scales to new integrations — with `N` sources and `M` targets you write `N + M` components instead of `N × M` point-to-point converters.

The CMM has two halves: **monitor configuration** and **transaction steps**.

```jsonc
// Canonical Monitor Model (abridged)
{
  "cmm_version": "1.0",
  "source": { "vendor": "datadog", "native_id": "abc-123", "raw_ref": "obj://.../raw.json" },
  "identity": {
    "display_name": "Checkout flow - EU",
    "tags": ["prod", "checkout"],
    "group": "E-commerce"
  },
  "schedule": {
    "frequency_seconds": 300,
    "timeout_seconds": 45,
    "retries": 2,
    "locations": ["eu-west", "us-east"],      // canonical location keys
    "maintenance_windows": [{ "cron": "0 2 * * SUN", "duration_min": 60 }]
  },
  "browser": {
    "engine": "chrome",
    "version": "latest",
    "headless": true,
    "viewport": { "width": 1920, "height": 1080 },
    "device": "desktop",
    "user_agent": null,
    "cookies": [], "local_storage": [], "session_vars": []
  },
  "auth": {
    "type": "form|sso|saml|oauth|okta|azure_ad|ping|auth0",
    "login_url": "https://...",
    "secrets_ref": "vault://tenant/monitor/abc-123",   // never inline
    "mfa": { "type": "totp", "secret_ref": "vault://..." }
  },
  "alerting": {
    "profile_ref": "canonical-profile-7",
    "thresholds": [{ "metric": "response_time_ms", "op": ">", "value": 3000 }]
  },
  "variables": [{ "name": "BASE_URL", "value_ref": "..." }],
  "transaction": {
    "steps": [ /* CanonicalStep[] — see below */ ]
  },
  "conversion": {
    "confidence": 0.0,          // filled by conversion engine
    "unsupported": [],          // steps that couldn't be lowered
    "manual_review": []         // steps that lowered lossily
  }
}
```

### Canonical Step — the intermediate instruction set

Every source command (Selenium IDE `click`, Playwright `page.click`, Puppeteer `page.$eval`, a Datadog step object) is parsed into **one canonical step**:

```jsonc
{
  "op": "click",                 // canonical verb (closed vocabulary)
  "target": {
    "primary":  { "strategy": "css", "value": "#pay-now" },
    "fallbacks": [               // preserved for self-heal / IDE 'targets[]'
      { "strategy": "xpath", "value": "//button[text()='Pay now']" },
      { "strategy": "id", "value": "pay-now" }
    ]
  },
  "value": null,
  "wait": { "kind": "element_clickable", "timeout_ms": 10000 },
  "context": { "frame": "checkout-iframe", "window": "main" },
  "assertion": null,
  "meta": { "source_line": 42, "lowering": "exact|lossy|unsupported" }
}
```

The canonical verb vocabulary is deliberately small and maps cleanly onto Site24x7's Selenium IDE command set:
`open, click, doubleClick, type, sendKeys, select, check, uncheck, hover, dragAndDrop, uploadFile, switchToFrame, switchToDefault, selectWindow, acceptAlert, dismissAlert, answerPrompt, executeScript, storeVariable, assert*, waitFor*, screenshot, newStep`.

Anything a source can express that has **no canonical verb** is where migration honesty lives — it's tagged `unsupported` and surfaced to the user rather than silently dropped.

---

## 3. Adapter / plugin framework

A vendor adapter implements a thin, uniform contract. Nothing outside the adapter knows the vendor exists.

```python
class SourceAdapter(Protocol):
    vendor: str
    capabilities: Capabilities          # what this vendor can actually export

    def authenticate(self, creds: Credentials) -> Session: ...
    def discover(self, session, filters) -> list[MonitorRef]: ...   # API path
    def export(self, session, ref: MonitorRef) -> RawMonitor: ...   # API path
    def parse(self, raw: RawMonitor | UploadedFile) -> CanonicalMonitor: ...
    def parse_script(self, blob: bytes, fmt: ScriptFormat) -> list[CanonicalStep]: ...
```

**Two adapter families:**

| Family | Adapters | How they get data |
|---|---|---|
| **Platform (API)** | Datadog, New Relic, Dynatrace, Splunk, LogicMonitor, Checkly, Grafana Cloud, ThousandEyes, Catchpoint, Uptrends, Pingdom | REST/GraphQL discovery + export |
| **Script (file)** | Selenium IDE `.side`, Selenium Python/Java/C#/JS, Playwright, Puppeteer, recorder exports | Upload/Git → parse to steps |

**Capabilities declaration** is what keeps the wizard honest — each adapter advertises what it can and can't retrieve, so the UI only asks for what's usable and sets expectations:

```jsonc
"datadog.capabilities": {
  "exports_schedule": true, "exports_locations": true,
  "exports_alerts": true,  "exports_script": "step_model",  // not raw code
  "exports_secrets": false                                  // must re-enter
}
```

**Registration** is declarative (a manifest + entry-point), so a new vendor is: write `parse()`, declare capabilities, drop the plugin in. The registry auto-discovers it; no core redeploy of other services.

### Script-family parsing notes

- **Selenium IDE `.side`/`.json`** — already the closest to target; near 1:1 lowering.
- **Selenium Python/Java/C#/JS** — parsed via language AST (e.g. Python `ast`, Java via `javalang`, JS/TS via Babel/`ts-morph`), then pattern-matched WebDriver calls → canonical steps. **Control flow (loops, conditionals, helper functions, page objects) does not exist in the IDE model** → flagged for manual handling or unrolled where statically determinable.
- **Playwright / Puppeteer** — auto-wait semantics and `page.*` calls map to canonical `waitFor* + op`. Auto-waiting is a gift here: it tells us the *intended* wait so we can emit an explicit Site24x7 wait instead of a brittle sleep.

---

## 4. Migration methods

### Option 1 — API-based (recommended default where a source API exists)

Pull monitors directly: authenticate (API key / OAuth / Bearer), `discover()` the inventory, `export()` script + schedule + locations + alert profiles + variables. Highest fidelity for *configuration*; **secrets never come across** (no vendor exposes stored passwords/MFA seeds via API) so those are always re-collected in the wizard.

### Option 2 — Bulk upload

Accept `ZIP, JSON, YAML, XML, CSV, .side, .py, Playwright/Puppeteer .js/.ts`. A **content-first format sniffer** routes each file to the right script adapter (not just by extension).

Examples
- `.py` containing Site24x7 web script functions (`begin_step`, `load_page`, `wait_for_page_to_load`, `click_element_by_*`, `select_frame*`) -> parse as Site24x7 script source.
- `.py` containing Selenium WebDriver objects (`driver.find_element`, `WebDriverWait`) -> parse as Selenium source.
- `.json` containing Selenium IDE schema (`tests[].commands[]`) -> parse as `.side` model.

CSV is treated as a config manifest (one row = one monitor settings record) and can be joined to uploaded scripts by monitor name or file stem. This is best when customers have mixed script dumps and no stable API export path.

### Option 3 — Agent-assisted (worth building, with caveats)

**Verdict: build it, but scope it narrowly.** A lightweight CLI agent is genuinely useful for one thing the browser/API path *cannot* do — reach assets that live only on an engineer's machine or private network: local `.side`/Selenium repos, un-pushed scripts, internal Git servers behind a firewall. The agent discovers scripts, resolves local imports/page-objects, packages a signed migration bundle, and uploads over TLS with a short-lived token.

Where it is **not** worth it: anything already reachable by API or a Git app token — don't make users install software to do what an OAuth flow does. So gate it: offer the agent only when the wizard detects "on-prem / local scripts" as the source. Keep it read-only, no persistent daemon, single-shot bundle-and-exit to minimize the security surface.

### Option 4 — Git integration

GitHub / GitLab / Bitbucket / Azure DevOps via OAuth app or PAT. Clone (shallow), glob for script patterns, let the user pick paths/branches, parse in place. This is the clean substitute for the agent whenever the code is already pushed.

---

## 5. Migration wizard — collect only what's needed

The wizard is **capability-driven**: it reads the chosen adapter's `capabilities` and asks *only* for gaps. If Datadog exports schedule+locations+alerts, it never asks for them; it *does* ask for auth secrets (never exportable) and Site24x7 destination settings.

```mermaid
flowchart LR
    S1[1. Pick source] --> S2[2. Connect / upload]
    S2 --> S3[3. Discover & select monitors]
    S3 --> S4[4. Fill gaps<br/>secrets, browser, auth]
    S4 --> S5[5. Convert + validate<br/>preview & diff]
    S5 --> S6[6. Dry-run test]
    S6 --> S7[7. Import to Site24x7]
    S7 --> S8[8. Verify & report]
```

Field groups (shown conditionally): **Connection** (endpoint, key/OAuth, tenant, workspace, region) · **Browser** (engine, version, headless, resolution, device, UA, cookies, local storage, session vars) · **Auth** (login URL, credentials, TOTP secret, SSO/SAML/Okta/Azure AD/Ping/Auth0) · **Monitor settings** (schedule, interval, retry, timeout, locations, alert profile, maintenance windows, thresholds, tags, groups, dependencies).

**Location & alert-profile mapping** deserve a dedicated wizard step: source location names ("AWS eu-west-1", "Datadog Paris") don't equal Site24x7 location keys, and source alert profiles rarely map 1:1. Present a **mapping table** with best-guess suggestions the user confirms once and reuses across the batch.

---

## 6. Script conversion engine

Pipeline per monitor: **parse → normalize to CanonicalStep[] → optimize → lower to Site24x7 IDE JSON → attach confidence**.

### Mandatory behavior for `.py` script inputs

The converter must parse `.py` inputs by function semantics, not by file suffix alone.

If the file contains Site24x7 web-script commands (per the advanced web script command set), convert command-by-command into canonical steps and emit `.side`/`.txt` output that can be imported during monitor creation.

Representative mappings from your sample flow:

- `load_page("<url>")` -> canonical `open` -> IDE `open`.
- `click_element_by_css("<css>", "", "<candidates>")` -> canonical `click` with primary css + fallback targets -> IDE `click` + `targets[]`.
- `select_frame_by_index("0")` -> canonical `switchToFrame(index=0)` -> IDE `selectFrame target=index=0`.
- `select_frame("relative=up")` -> canonical `switchToDefault/parent` -> IDE `selectFrame target=relative=parent`.
- `wait_for_page_to_load()` + `verify_page_load_status()` -> canonical wait/assert pair -> IDE `waitFor*`/assert equivalents where available; otherwise emit warning plus closest safe wait.
- `begin_step("...", "...")` -> step metadata/comment; preserved in conversion report and optional IDE command comments.

This rule is non-negotiable for migration quality: **content decides parser selection**.

### Command mapping (canonical → Site24x7 Selenium IDE command)

| Source intent | Canonical `op` | Site24x7 IDE command | Lowering |
|---|---|---|---|
| click / tap | `click` | `click` | exact |
| type text | `type` | `type` | exact |
| key press | `sendKeys` | `sendKeys` | exact |
| dropdown | `select` | `select` | exact |
| checkbox | `check/uncheck` | `check/uncheck` | exact |
| drag & drop | `dragAndDrop` | `dragAndDrop` | exact |
| file upload | `uploadFile` | `type` on file input | lossy (playback env dependent) |
| enter iframe | `switchToFrame` | `selectFrame` | exact |
| back to page | `switchToDefault` | `selectFrame` (`relative=top`) | exact |
| new tab/window | `selectWindow` | `selectWindow` (handle/title) | lossy (handle timing) |
| alert/confirm/prompt | `acceptAlert`/`dismissAlert`/`answerPrompt` | same | exact |
| shadow DOM reach | `executeScript` | `executeScript` (JS piercing) | lossy |
| run JS | `executeScript` | `executeScript` | exact |
| screenshot | `screenshot` | native step screenshot | exact |
| assertion | `assert*` | `assert*` / keyword match | exact |
| store value | `storeVariable` | `store` / `${var}` | exact |
| **loop / if / function** | *(no canonical verb)* | — | **unsupported → manual** |
| **data-driven from file** | *(no canonical verb)* | Site24x7 parameterization if simple, else manual | **manual** |

The honest headline: **linear DOM interactions convert cleanly; program logic does not**, because the target is a recorded-transaction model, not a scripting runtime. The engine's value is (a) getting the 80–90% linear steps right automatically and (b) *precisely* labeling the remaining 10–20% so a human fixes the right thing.

### Wait-strategy conversion

Brittle waits are the #1 cause of flaky migrated monitors, so this gets special treatment: **collapse every wait idiom into an explicit condition on the following step.**

| Source | Canonical `wait.kind` | Emitted |
|---|---|---|
| Implicit wait (global) | attached per-step as `element_present` | `waitForElementPresent` |
| Explicit wait (`WebDriverWait`) | matched condition | `waitFor{Visible,Clickable,Present}` |
| Fluent wait | polling → bounded `waitFor*` | `waitFor*` w/ timeout |
| AJAX / network idle | `network_idle` | `waitForElementPresent` on result node (network-idle isn't a native IDE primitive → approximate on a DOM signal) |
| Page load | `page_loaded` | implicit at step boundary |
| Dynamic DOM | `element_visible` | `waitForVisible` |
| Spinner | `element_not_present` on spinner | `waitForNotVisible` |
| Shadow DOM | `executeScript` poll | JS wait |
| Lazy load / infinite scroll | `executeScript` scroll + `waitFor*` | JS + wait (often flagged) |
| `Thread.sleep` / hard sleep | `pause` | `pause` **+ warning** (recommend replacing) |

Rule: **never emit a bare sleep if the source revealed a real condition.** Hard sleeps are downgraded to warnings so the user sees the flakiness risk.

### Site24x7 command coverage policy

Implement a registry of supported Site24x7 advanced web-script commands (based on the command reference) and classify each parsed command as:

- `exact`: direct IDE/canonical equivalent exists.
- `lossy`: approximated mapping exists and needs warning.
- `unsupported`: no safe equivalent; require manual intervention.

For conditional and branching constructs (`if/elseif/else/endif`), only convert when statically reducible; otherwise emit explicit manual-fix tasks with step numbers.

### Frame, window, locator handling

- **Frames:** iframe / nested / parent / default-content all lower to `selectFrame` with `index=`, `relative=parent`, or `relative=top`. Nested frames become an ordered `selectFrame` sequence; dynamic frames keep fallback locators.
- **Windows:** new window/tab → `selectWindow` by handle or title; popups/alerts → `accept/dismiss/answer`. Handle-order fragility is flagged.
- **Locators:** ID / Name / CSS / XPath / Class / LinkText / PartialLinkText / relative & dynamic XPath / shadow-DOM (via JS) all preserved. **Every step keeps ranked fallbacks** in the IDE `targets[]` array. This dovetails with Site24x7's own **Intelligent Capture**, which already self-heals element changes (ID/name/CSS/XPath) at playback time — so our job is to *feed it good fallbacks*, and it does the runtime healing.

---

## 7. Validation engine

Runs before import, produces a per-monitor scorecard:

1. **Syntax/schema** — emitted IDE JSON parses and matches Site24x7's command schema.
2. **Unsupported-command detection** — any `unsupported`/`lossy` canonical steps.
3. **Locator sanity** — empty targets, duplicate steps, obviously dynamic XPath with no fallback.
4. **Manual-fix list** — concrete, line-referenced ("Step 14: `for` loop unrolled 3×; verify iteration count").
5. **Replacement recommendations** — "Step 8 hard sleep 5s → `waitForVisible #results`".
6. **Migration success estimate** — a transparent score, e.g.
   `confidence = exact_steps / total_steps − penalty(lossy) − heavy_penalty(unsupported)`, bucketed **Green ≥0.9 / Amber 0.6–0.9 / Red <0.6**. The number is explainable, not a black box — every deduction traces to a step.

---

## 8. Bulk migration strategy

Designed for 10 → 5,000 monitors on the same code path.

```mermaid
flowchart LR
    JOB[Migration Job] --> BATCH[Batcher<br/>size 25-50]
    BATCH --> Q[(Queue)]
    Q --> W1[Worker] & W2[Worker] & W3[Worker]
    W1 & W2 & W3 --> IDEM{Idempotency<br/>key check}
    IDEM -->|new| CREATE[Create in Site24x7]
    IDEM -->|exists| SKIP[Skip / update]
    CREATE --> STATE[(Per-monitor state)]
    STATE --> PROG[Progress aggregator]
```

- **Batching + concurrency caps** tuned to Site24x7 API rate limits (per-tenant token bucket in Redis) — the bottleneck is *their* API, not ours.
- **Idempotency:** each monitor gets a deterministic key `hash(tenant + source_native_id)`; re-running a failed job never creates duplicates. State machine per monitor: `PENDING → CONVERTED → VALIDATED → IMPORTED → TESTED → VERIFIED` (or `FAILED` at any stage, resumable).
- **Retry** with exponential backoff + jitter on transient errors; permanent errors (invalid script) fail fast to the report.
- **Duplicate detection** against monitors already in the Site24x7 account (name + URL fingerprint) before creating.
- **Rollback:** every created monitor ID is recorded in the job ledger; "Rollback job" deletes exactly those IDs (and only those) via the delete API — never a blind sweep. Rollback is itself idempotent and resumable.
- **Progress tracking:** live counts per state, ETA from throughput, drill-down to any failed monitor.

---

## 9. Site24x7 integration (emitter)

The emitter turns CMM into Site24x7 API calls. (Confirm exact endpoints/fields against the current Site24x7 API + the `site24x7/site24x7` Terraform provider, which mirrors the same resource model and is a useful spec.)

Per monitor, in order: **create Web Transaction (Browser) monitor** with `selenium_script` (IDE command JSON) + `script_type` (`side`/`txt`) + `base_url` → **configure browser** (Chrome/Firefox, resolution) → **set locations** (mapped keys) → **set schedule** (`check_frequency`, timeout, retries) → **attach threshold + alert profile** → **assign monitor group + user group** → **add tags** → **enable** → **trigger a test/poll now** → **fetch execution status** → record result. Two viable backends:

- **Direct REST** — full control, best for a productized SaaS wizard.
- **Terraform emitter** — generate HCL `site24x7_web_transaction_browser_monitor` resources and `apply`. Gives free state, drift detection, and rollback via `destroy`. Attractive for infra-savvy customers; offer as an export option.

---

## 10. UI design (React wizard)

Modern React (Vite + TypeScript), server state via React Query, component lib of choice. Screens:

- **Stepper workflow** (the 8 wizard steps) with save/resume.
- **Progress dashboard** — job cards, per-state counts, live throughput, ETA.
- **Migration preview** — per-monitor summary before commit.
- **Script diff viewer** — source steps ↔ emitted IDE steps, side by side, with confidence badges per step.
- **Validation results** — Green/Amber/Red scorecards, filterable.
- **Import summary** — created/skipped/failed with links into Site24x7.
- **Rollback control**, **error reporting**, **searchable logs**, **filtering**, **bulk edit** (retarget locations/groups/tags across selection), **dry-run toggle**.

For the visual design language, avoid the default dashboard-template look; a diff/confidence-centric tool benefits from a calm, information-dense layout.

---

## 11. AI-assisted features

Framed as *assistants that produce reviewable suggestions*, never silent auto-commits:

- **Auto-fix / locator repair** — when a locator is fragile or a step is `lossy`, propose a better selector or an explicit wait (diff shown, user accepts).
- **Recommend explicit waits** — turn detected hard sleeps into condition-based waits.
- **Simplify / dedupe** — collapse redundant navigation and duplicate steps.
- **Flaky-test detection** — flag patterns correlated with flakiness (sleeps, index-based windows, absolute XPath).
- **Explain failures** — natural-language "why did step 14 fail" from validation + test output.
- **Report generation** — executive migration summary.

**How to build it safely:** these can be LLM-in-the-loop calls (the platform already assumes an AI assist service). Keep the model on *transformation and explanation* of structured CanonicalSteps, always return a **diff for human approval**, and never let AI output bypass the validation engine. Confidence scores stay rule-based and explainable; AI *proposes*, the deterministic validator *disposes*.

---

## 12. Security architecture

- **Secrets** (API keys, passwords, MFA/TOTP seeds, tokens) → **Vault** (or cloud KMS-backed secret store). Never in DB, logs, job payloads, or the CMM — the CMM holds only `vault://` **references**.
- **Encryption** — TLS 1.2+ in transit everywhere; AES-256 at rest for DB and object store; envelope encryption for bundles.
- **MFA/TOTP** — store the seed encrypted; generate codes just-in-time inside the isolated execution step; never render seeds in UI after entry.
- **RBAC** — roles (Viewer / Migrator / Admin), scoped per tenant/workspace; approval gate before production import.
- **Audit log** — immutable, append-only: who connected what source, what was exported, every create/rollback in Site24x7, every secret access (by reference, never value).
- **Agent/Git tokens** — short-lived, least-privilege (read-only repo scope), revocable.
- **Data minimization** — raw exports and bundles have a TTL and are purged post-migration.

---

## 13. Database schema (core tables)

```sql
tenant(id, name, region, created_at)

connection(id, tenant_id, vendor, auth_type,
           secret_ref, config_json, created_by, created_at)   -- no secrets inline

migration_job(id, tenant_id, source_connection_id, method,     -- api|upload|agent|git
              status, total, converted, imported, failed,
              created_by, created_at, finished_at)

source_monitor(id, job_id, vendor, native_id, raw_ref,         -- obj store pointer
               display_name, discovered_at)

canonical_monitor(id, source_monitor_id, cmm_json,             -- the CMM
                  confidence, unsupported_count, manual_count)

conversion_step(id, canonical_monitor_id, seq, op, target_json,
                lowering, warning)                              -- for diff/report

validation_result(id, canonical_monitor_id, score, band,       -- green|amber|red
                  issues_json, created_at)

import_result(id, canonical_monitor_id, site24x7_monitor_id,
              state, test_status, error, imported_at)           -- state machine

location_map(id, tenant_id, source_key, site24x7_key)           -- reusable mappings
alert_profile_map(id, tenant_id, source_key, site24x7_profile_id)

audit_log(id, tenant_id, actor, action, target, meta_json, at)  -- append-only
```

Object store holds raw exports, uploaded scripts, generated IDE JSON, and rollback ledgers, referenced by pointer from the rows above.

---

## 14. API design (control plane, REST)

```
POST   /v1/connections                 # register source (secrets → vault)
POST   /v1/connections/{id}/discover   # → list of source monitors (async job)
GET    /v1/connections/{id}/capabilities

POST   /v1/jobs                        # start migration {method, selection, dest}
GET    /v1/jobs/{id}                   # status + aggregate progress
GET    /v1/jobs/{id}/monitors          # per-monitor state (filter by band/state)
POST   /v1/jobs/{id}/convert           # (re)run conversion+validation
POST   /v1/jobs/{id}/dry-run           # validate + test, no create
POST   /v1/jobs/{id}/import            # commit to Site24x7
POST   /v1/jobs/{id}/rollback          # delete exactly the created IDs
GET    /v1/jobs/{id}/report            # migration report (json/pdf)

GET    /v1/monitors/{id}/diff          # source steps ↔ emitted IDE steps
POST   /v1/monitors/{id}/ai/suggest    # AI fix proposals (returns diffs)
PATCH  /v1/monitors/{id}               # accept edits / bulk edit

POST   /v1/uploads                     # bulk upload (multipart) → sniff+parse
POST   /v1/git/import                   # git source import
```

Long operations return `202` + a job/step id; the UI polls or subscribes (SSE/WebSocket) for progress.

---

## 15. Technology stack

| Layer | Choice | Why |
|---|---|---|
| Frontend | React + TypeScript + Vite + React Query | wizard, diff viewer, live progress |
| API / services | Python (FastAPI) **or** Go | Python wins for the AST/parsing-heavy conversion engine and LLM integration |
| Parsing | Python `ast`, `javalang`, Babel/`ts-morph` (JS/TS), lxml, PyYAML | multi-language script ingestion |
| Queue | Redis + RQ/Celery, or SQS/Cloud Tasks | async workers, retries |
| DB | PostgreSQL | jobs, mappings, JSONB for CMM |
| Object store | S3-compatible | raw exports, bundles, artifacts |
| Cache/coord | Redis | rate-limit buckets, idempotency, progress |
| Secrets | HashiCorp Vault / cloud KMS | keys, MFA seeds, tokens |
| AI assist | LLM API (structured, diff-returning) | fixes, explanations, reports |
| Observability | OpenTelemetry → logs/metrics/traces; append-only audit | debuggability at 5k scale |
| IaC option | Site24x7 Terraform provider | alt emitter + state/rollback |
| Agent | Single Go binary | one static executable, easy to trust/audit |

---

## 16. Roadmap (MVP → Enterprise)

**MVP (prove the pipeline, 1 source + 1 method):**
Selenium IDE `.side` upload → CMM → validation → single-monitor Site24x7 create → test run → report. Establishes the CMM + emitter contract. Highest-fidelity source first so conversion isn't the risk.

**Phase 2 — breadth:** API adapters for the 2–3 most-requested vendors (e.g. Datadog, New Relic, Checkly); Playwright/Puppeteer parsers; batch of 100 with progress + rollback; diff viewer.

**Phase 3 — scale + trust:** 1k–5k batching, idempotency, dedupe, RBAC, Vault, audit log, location/alert mapping UI, dry-run.

**Phase 4 — intelligence:** AI auto-fix/locator repair, flaky detection, failure explanation, executive reports; Git + agent methods.

**Phase 5 — enterprise:** multi-tenant, SSO, scheduled/recurring migrations, self-service adapter SDK for partners, Terraform export.

---

## 17. Risks & limitations

- **Target-format ceiling (the big one):** Site24x7's recorded-transaction model can't express arbitrary program logic. Sources using heavy loops/conditionals/page-object frameworks will not fully auto-convert — by design of the target, not a bug in the converter. Set this expectation loudly.
- **Secrets never migrate** — every source requires re-entry of credentials/MFA. Non-negotiable and correct.
- **Location & alert-profile mismatch** — no clean 1:1; needs human-confirmed mapping.
- **Vendor API drift** — adapters break when vendors change APIs; version them and monitor.
- **Playback-environment differences** — file uploads, geolocation, timing behave differently on Site24x7's pollers than on the source; dry-run is essential.
- **Flaky sources produce flaky targets** — migration faithfully carries over bad waits unless the AI/validation layer intervenes.
- **Shadow DOM / dynamic frames** — JS-based workarounds are more fragile than native support.

## 18. What still needs manual intervention

Control flow (loops/conditionals), custom functions and reusable modules, complex data-driven scripts, non-TOTP MFA and interactive SSO/CAPTCHA, shadow-DOM-heavy flows, network-idle waits with no DOM signal, and any `unsupported`-tagged step. The platform's promise is **not** "zero manual work" — it's "the manual work is small, precisely located, and explained."

## 19. Future enhancements

- **Self-healing scripts** — feed Site24x7 Intelligent Capture ever-better fallback locators; close the loop by learning from playback failures.
- **AI-assisted end-to-end migration** — an agent that proposes a full corrected monitor and its own confidence.
- **Bi-directional / multi-target** — reuse the CMM to emit to other platforms (the `N+M` payoff).
- **Continuous migration** — keep source and Site24x7 in sync during a phased cutover.
- **Adapter marketplace** — partner-authored adapters via the SDK.

---

### The through-line
The platform's leverage comes from **one canonical model in the middle**: adapters only ever parse *into* it, emitters only ever render *out* of it, and the honest accounting of what can't be lowered lives in the model itself. That's what makes adding vendor #20 a weekend of adapter work instead of a rewrite — and what keeps the migration trustworthy at 5,000 monitors.

## 20. Vendor download/export formats and sample artifacts

This section focuses on your practical migration question: what you can actually download/export from each platform, and what kind of sample input to expect.

Important: some examples below are representative JSON/JS shapes for migration design, not guaranteed byte-for-byte vendor API responses. Build adapters against the latest vendor API docs and sample payloads from your tenant.

### 20.1 Quick comparison matrix

| Platform | Typical downloadable/export artifact | Script language | Public export path | Recommended migration method |
|---|---|---|---|---|
| Datadog Synthetic | Monitor JSON with browser step definitions | JS-like step model | Yes (REST API) | API export -> step mapper -> CMM |
| Dynatrace Synthetic | Monitor definition JSON | Proprietary event model | Yes (API), not raw Selenium script | API export -> event mapper -> CMM |
| ThousandEyes (1000eyes) | Transaction/config JSON | Proprietary step model | Yes (API), not raw Selenium script | API export -> JSON manifest mapper |
| Splunk Synthetic (Rigor) | Browser script/config JSON or JS-style actions | JS-like | Usually API/UI export (account-dependent) | API/UI export -> JS/JSON parser |
| New Relic Synthetics | Script text + monitor config | Selenium WebDriver JS | Yes (API/UI) | Direct JS conversion |
| SolarWinds Pingdom Synthetic | Check config JSON | Proprietary config model | API export | JSON config mapper |
| Catchpoint | Transaction definition JSON/XML | Proprietary command model | API export | API export -> command mapper |
| LogicMonitor | Synthetic/test config JSON | Proprietary model | API export | API export -> JSON mapper |
| Selenium IDE | .side JSON | Selenium IDE commands | Yes (UI export) | Direct import/conversion |
| Selenium Python | .py | Python WebDriver | Yes (repo/file) | Direct parser conversion |

### 20.2 Representative artifacts by platform

#### Datadog Synthetic

Typical source: API JSON with browser test steps and assertions.

Example (representative):

{
  "name": "Login Browser Test",
  "type": "browser",
  "locations": ["aws:eu-west-1"],
  "steps": [
    { "type": "goToUrl", "url": "https://example.com/login" },
    { "type": "typeText", "element": "#username", "value": "admin" },
    { "type": "typeText", "element": "#password", "value": "${SECRET_PASS}" },
    { "type": "click", "element": "button[type='submit']" },
    { "type": "assertElementPresent", "element": "#dashboard" }
  ]
}

Migration note: convert each browser step to canonical op and preserve element selector fallbacks where available.

#### Dynatrace Synthetic

Typical source: monitor JSON with event/action model, not Selenium source code.

Example (representative):

{
  "name": "Checkout Flow",
  "frequencyMin": 5,
  "locations": ["GEOLOCATION-1"],
  "events": [
    { "type": "navigate", "url": "https://example.com" },
    { "type": "click", "target": "#login" },
    { "type": "type", "target": "#username", "value": "admin" }
  ]
}

Migration note: map event list to linear canonical steps; any branching logic needs manual review.

#### ThousandEyes (1000eyes)

Typical source: JSON transaction/config from API; usually no raw Selenium script download.

Example (representative):

{
  "transactionName": "Login",
  "interval": 300,
  "steps": [
    { "action": "navigate", "url": "https://example.com/login" },
    { "action": "type", "locator": "#username", "value": "admin" },
    { "action": "type", "locator": "#password", "value": "${PASSWORD}" },
    { "action": "click", "locator": "#login" }
  ]
}

Migration note: this is exactly why a generic JSON-manifest parser is required in addition to Selenium IDE JSON parsing.

#### Splunk Synthetic (Rigor)

Typical source: JS-style scripted journey and monitor config metadata.

Example (representative):

browser.goto("https://example.com/login");
browser.type("#username", "admin");
browser.type("#password", process.env.PASSWORD);
browser.click("#login");
browser.waitForElement("#dashboard");

Migration note: normalize browser.* actions to canonical open/type/click/wait operations.

#### New Relic Synthetics

Typical source: Selenium WebDriver JS scripts (closest to direct conversion among major vendors).

Example:

var By = $driver.By;
await $webDriver.get("https://example.com/login");
await $webDriver.findElement(By.id("username")).sendKeys("admin");
await $webDriver.findElement(By.id("password")).sendKeys("pass");
await $webDriver.findElement(By.id("login")).click();

Migration note: convert line-by-line to canonical and then emit Site24x7-compatible Selenium IDE command model.

#### SolarWinds Pingdom Synthetic

Typical source: configuration JSON from API.

Example (representative):

{
  "checkName": "Login Test",
  "url": "https://example.com/login",
  "browser": "chrome",
  "steps": [
    { "type": "goto", "url": "https://example.com/login" },
    { "type": "click", "target": "#login" }
  ]
}

Migration note: parse as JSON config, not as raw Selenium code.

#### Catchpoint

Typical source: command-style definitions via API (JSON/XML depending on endpoint).

Example (representative):

{
  "transaction": "Checkout",
  "browser": "Chrome",
  "steps": [
    { "command": "Navigate", "target": "https://example.com" },
    { "command": "Type", "target": "#user", "value": "admin" },
    { "command": "Click", "target": "#login" }
  ]
}

Migration note: keep a command lookup table to map proprietary command names to canonical ops.

#### LogicMonitor

Typical source: synthetic/test configuration JSON.

Example (representative):

{
  "testName": "Login Journey",
  "interval": 5,
  "steps": [
    { "action": "Navigate", "target": "https://example.com/login" },
    { "action": "Click", "target": "#continue" }
  ]
}

Migration note: usually config-first parsing; enrich missing details in wizard before import.

#### Selenium IDE (.side)

Typical source: direct export file.

Example:

{
  "id": "suite-1",
  "tests": [
    {
      "name": "Login",
      "commands": [
        { "command": "open", "target": "https://example.com/login", "value": "" },
        { "command": "type", "target": "id=username", "value": "admin" },
        { "command": "click", "target": "id=login", "value": "" }
      ]
    }
  ]
}

Migration note: this is the highest-fidelity direct source for Site24x7 Selenium IDE command-model import.

#### Selenium Python (.py)

Typical source: repository/file export.

Example:

from selenium import webdriver
from selenium.webdriver.common.by import By

driver = webdriver.Chrome()
driver.get("https://example.com/login")
driver.find_element(By.ID, "username").send_keys("admin")
driver.find_element(By.ID, "password").send_keys("pass")
driver.find_element(By.ID, "login").click()

Migration note: parse WebDriver calls semantically; loops/helpers/conditionals become manual-review items if not safely reducible.

### 20.3 Practical migration guidance for these sources

1. Treat API JSON as the source of truth for monitor config (schedule, locations, alerts), and script/event blocks as the source of transactional steps.
2. Do not assume raw Selenium script export exists for every vendor; most enterprise synthetic tools export proprietary JSON models.
3. Keep a per-vendor command dictionary and confidence scoring. Mark unsupported constructs instead of silently dropping them.
4. Always separate secrets from migration payloads. Re-collect credentials/MFA in destination flow.
5. For large migrations, run a dry-run banding pass (Green/Amber/Red) and only auto-import Green by default.