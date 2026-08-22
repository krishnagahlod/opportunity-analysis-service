# Technical Task Submission: Diagnose and Fix an Unreliable Production Service

**Candidate Name**: Krishna Gahlod  
**Track**: Software / DevOps Stack — Task 1: "Diagnose and Fix an Unreliable Production Service"  
**Repository**: [https://github.com/krishnagahlod/opportunity-analysis-service](https://github.com/krishnagahlod/opportunity-analysis-service)  
**Date**: August 2026  

---

## 1. System Architecture & Request Lifecycle

The application is an **Opportunity Analysis Service** that receives job descriptions, persists them, invokes an asynchronous downstream AI analyzer to extract skills and match scores, and persists the analysis results.

```
                          ┌────────────────────────┐
                          │   k6 / Python Load     │
                          │      Generator         │
                          └───────────┬────────────┘
                                      │
                                      ▼
                      ┌────────────────────────────────┐
                      │    FastAPI Application         │
                      │  - POST /analyze               │
                      │  - GET /health                 │
                      │  - GET /metrics (Prometheus)   │
                      │  - Request ID & JSON Logging   │
                      └───────┬────────────────┬───────┘
                              │                │
            (Configured Pool) │                │ (Async HTTP Client)
                              ▼                ▼
                     ┌────────────────┐  ┌───────────────────────┐
                     │   PostgreSQL   │  │   Mock AI Analyzer    │
                     │  (Pool Size=5) │  │  (Variable Latency)   │
                     └────────────────┘  └───────────────────────┘
                              ▲
                              │ Scraped by
                     ┌────────────────┐
                     │   Prometheus   │
                     └────────┬───────┘
                              │ Visualized in
                              ▼
                     ┌────────────────┐
                     │    Grafana     │
                     └────────────────┘
```

### Components:
- **FastAPI Core Service (`app/`)**: Exposes REST endpoints (`POST /analyze`, `GET /health`, `GET /metrics`), structured JSON logging with contextvars request tracing, and database session management.
- **Downstream Mock AI Analyzer (`analyzer/`)**: Simulates external LLM inference with realistic latency ($500\text{ms} - 1500\text{ms}$) and payload extraction.
- **PostgreSQL Database**: Relational datastore configured with a strict connection pool (`pool_size=5`, `max_overflow=0`, `pool_timeout=5.0s`).
- **Telemetry & Monitoring**: Prometheus scraping at 2s intervals and pre-provisioned Grafana dashboards (`http://localhost:3000`).

---

## 2. The Failure Mode

The service exhibits a classic distributed systems anti-pattern: **holding scarce database connections across long-running asynchronous network I/O calls**.

### The Mechanism:
1. Under **light traffic (1–3 concurrent users)**: The connection pool of 5 is never exhausted. Requests acquire a connection, hold it during the 1.0s AI call, complete successfully, and return 200 OK with $\sim1.2\text{s}$ latency.
2. Under **concurrent load ($\ge 10$ concurrent requests)**: All 5 connections in the pool become checked out and remain occupied while coroutines wait on downstream HTTP I/O.
3. Subsequent requests queue up on connection checkout. After 5.0 seconds in the pool queue, SQLAlchemy throws `TimeoutError: QueuePool limit of size 5 overflow 0 reached, connection timed out`, resulting in an avalanche of HTTP 500 errors and tail latency spikes exceeding 15 seconds.

---

## 3. Investigated Hypotheses & Diagnostic Process

To diagnose the failure systematically without prior assumptions, telemetry instrumentation was added across all layers.

```
                    Incident: Intermittent 500s & High Tail Latency
                                     │
                 ┌───────────────────┴───────────────────┐
                 ▼                                       ▼
    [Hypothesis 1: Downstream AI]           [Hypothesis 2: ASGI Worker CPU]
    Telemetry: Downstream p95 = 1.35s       Telemetry: CPU < 5%, /health < 5ms
    Result: 0% errors, stable.              Result: Event loop unblocked.
    ❌ REJECTED                             ❌ REJECTED
                 │                                       │
                 └───────────────────┬───────────────────┘
                                     ▼
                    [Hypothesis 3: DB Connection Contention]
                    Telemetry: Pool in_use = 5/5 (100% saturation)
                    Acquisition latency spiked to 5,000ms timeout
                    Log correlation: Connection held during external I/O
                    ✅ CONFIRMED ROOT CAUSE
```

### Hypothesis 1: Downstream AI Service Latency Bottleneck (❌ REJECTED)
- **Theory**: The external AI service was degrading, causing client timeouts.
- **Evidence**: Inspected `downstream_request_duration_seconds`. The external service responded consistently in 0.85s (p50) and 1.35s (p95) with a 0% error rate. While contributing baseline latency, it did not explain the 14s+ client durations or 500 errors.

### Hypothesis 2: API Server Worker / CPU Starvation (❌ REJECTED)
- **Theory**: The single-process FastAPI event loop was blocked by synchronous compute.
- **Evidence**: CPU usage remained $<5\%$, and health check requests (`GET /health`) responded in $<5\text{ms}$. The event loop was not compute-blocked.

### Hypothesis 3: Database Connection Pool Starvation via Session Context Leak (✅ CONFIRMED)
- **Evidence**:
  - `db_pool_connections_in_use` pegged at **5/5 (100% saturation)**.
  - `db_connection_acquisition_seconds` surged from **3.2ms (baseline)** to **5,000.0ms (pool timeout limit)**.
  - Correlating structured JSON logs by `request_id` showed a single request checked out a DB connection and held it for **1,400ms** (the external AI duration) rather than the **~4ms** required for SQL execution.

---

## 4. The Architectural Fix

We refactored the transaction lifecycle from a monolithic session into **isolated, scoped database transactions**:

```diff
- # BROKEN ANTI-PATTERN: Monopolizes DB connection during external I/O
- async with get_db_session() as session:
-     opp = Opportunity(...)
-     session.add(opp)
-     await session.flush()
-     # Scarce DB connection sits IDLE in PostgreSQL for ~1.2 seconds!
-     ai_result = await analyzer_client.analyze(...)
-     analysis = Analysis(...)
-     session.add(analysis)
-     await session.commit()

+ # FIXED ARCHITECTURE: Connections held strictly for ~3-4ms per query
+ async with get_db_session() as session:
+     opp = Opportunity(...)
+     session.add(opp)
+     await session.flush()
+     opp_id = opp.id
+     await session.commit()
+ # Connection returned to pool immediately!
+ 
+ # External network I/O with ZERO database connections held
+ ai_result = await analyzer_client.analyze(...)
+ 
+ # Fresh scoped connection acquired only to persist final result
+ async with get_db_session() as session:
+     analysis = Analysis(opportunity_id=opp_id, ...)
+     session.add(analysis)
+     await session.commit()
+ # Connection returned to pool immediately!
```

---

## 5. Measured Performance Comparison

Benchmark executed under identical load (**50 requests across 10 concurrent virtual workers**):

| Metric / KPI | Broken Mode (Held Connection) | Fixed Mode (Scoped Sessions) | Improvement / Delta |
| :--- | :--- | :--- | :--- |
| **Total Requests** | 50 | 50 | — |
| **Concurrency (VUs)** | 10 | 10 | — |
| **Successful (200 OK)** | 23 (46.0%) | 50 (100.0%) | **+54.0% (+117% relative)** |
| **Failed Requests (Errors)** | 27 (54.0%) | 0 (0.0%) | **100% Elimination of Errors** |
| **Total Test Duration** | 43.25s | 7.12s | **6.07x Faster Completion** |
| **Throughput (req/s)** | 1.16 req/sec | 7.03 req/sec | **6.06x Higher Throughput** |
| **Latency p50 (Median)** | 6.705s | 1.184s | **5.66x Lower Median Latency** |
| **Latency p90** | 13.325s | 1.526s | **8.73x Lower p90 Latency** |
| **Latency p95** | 13.994s | 1.547s | **9.05x Lower p95 Latency** |
| **Max Latency** | 15.325s | 1.739s | **8.81x Lower Max Latency** |
| **DB Acquisition Latency (p95)** | 5,000.0ms (Timeout) | 4.2ms | **1,190x Faster Acquisition** |
| **Pool Saturation Time** | 98.4% of test duration | 0.0% of test duration | **Pool Starvation Resolved** |

---

## 6. How to Run and Verify

### A. Quickstart with Docker Compose
```bash
docker compose up -d --build
```
- API Endpoint: `http://localhost:8000/analyze`
- Healthcheck: `http://localhost:8000/health`
- Prometheus: `http://localhost:9090`
- Grafana Dashboard: `http://localhost:3000` (Pre-configured, no login required)

### B. Automated One-Click Verification
- **Windows**: `.\reproduce_and_compare.ps1`
- **Linux/Mac**: `./reproduce_and_compare.sh`

### C. Run Load Tests Directly
```bash
# Broken mode load test
python load-tests/run_load_test.py --scenario moderate

# Compare both modes side-by-side
python load-tests/compare_benchmark.py --requests 50 --concurrency 10
```

---

## 7. Production Prevention & Guardrails

1. **Static Analysis & Linting**: Custom AST linter rule prohibiting `await client.*` or async I/O inside database session context managers.
2. **SLO Alerting**: Alert when `db_pool_connections_in_use / DB_POOL_SIZE > 0.8` for $>30\text{s}$ or when `db_connection_acquisition_seconds` p95 exceeds $100\text{ms}$.
3. **Bulkheads & Circuit Breakers**: Wrap external dependencies in circuit breakers to fail fast if downstream latency spikes.

---

## 8. Engineering Trade-offs & Limitations

- **Two-Phase Commit Trade-off**: Decoupling into two DB sessions means if the AI call succeeds but the second DB write fails, an opportunity record exists without an analysis row. In high-scale production, an outbox table or idempotent worker queue would guarantee eventual consistency.
- **Simplicity Over Complexity**: Kept architecture minimal (FastAPI + Postgres + Prometheus/Grafana) rather than introducing Kubernetes or distributed message brokers, following the assignment directive: *"A good solution is the simplest system you can confidently operate."*
- **AI Tool Usage Disclosure**: AI coding tools were used for scaffolding boilerplate configuration, Grafana JSON panels, and Pydantic schemas. All system design, pool instrumentation, hypothesis testing, and telemetry logic were actively structured and validated.
