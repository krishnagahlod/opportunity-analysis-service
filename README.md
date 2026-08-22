# Opportunity Analysis Service — Distributed Systems Debugging & Observability

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791.svg)](https://www.postgresql.org/)
[![Prometheus](https://img.shields.io/badge/Prometheus-Enabled-E6522C.svg)](https://prometheus.io/)
[![Grafana](https://img.shields.io/badge/Grafana-Provisioned-F46800.svg)](https://grafana.com/)

A backend microservice designed for **Software / DevOps Stack — Task 1: "Diagnose and Fix an Unreliable Production Service"**.

This project implements an AI-powered opportunity analysis API and intentionally demonstrates a classic real-world distributed systems failure: **Database Connection Pool Exhaustion under concurrent load caused by holding database sessions across slow downstream calls**.

---

## 🏛️ System Architecture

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

---

## ⚙️ The Failure & Dual-Mode Design

The system implements an architecture switch (`IMPLEMENTATION_MODE`) for controlled, scientific before-and-after comparison under identical traffic and infrastructure:

### 1. `IMPLEMENTATION_MODE=broken` (Anti-Pattern)
- **Mechanism**: Acquires a database connection, inserts the opportunity record, **holds the connection open while awaiting the external Mock AI service (0.5s–1.5s latency)**, then writes the result and commits.
- **Symptom**: Under low load (1–3 VUs), the service appears healthy. When concurrency reaches $\ge 10$ with `DB_POOL_SIZE=5`, connections are monopolized by network I/O wait times. Subsequent requests block on acquisition, hitting 5.0-second timeouts (`TimeoutError: QueuePool limit of size 5 overflow 0 reached`), causing latency explosions and $>50\%$ HTTP 500 errors.

### 2. `IMPLEMENTATION_MODE=fixed` (Decoupled Scoped Sessions)
- **Mechanism**: Database connection is checked out strictly for ~3–5ms to save the initial record, and **released back to the pool immediately before the downstream HTTP call**. Once the AI result returns, a fresh connection is checked out for ~3ms to persist the analysis.
- **Result**: Zero connection leakage during external network I/O. The same 5-connection pool easily handles high concurrency with **0% error rate**, **6.06x higher throughput**, and **p95 latency $<1.6s$**.

---

## 🚀 Quickstart Guide

### Option A: Running with Docker Compose (Recommended)

Start the entire stack (PostgreSQL, FastAPI API, Mock Analyzer, Prometheus, Grafana) with a single command:

```bash
docker compose up -d --build
```

#### Service URLs:
- **FastAPI API**: [http://localhost:8000](http://localhost:8000) (Swagger Docs: `http://localhost:8000/docs`)
- **Health Check**: [http://localhost:8000/health](http://localhost:8000/health)
- **Prometheus Metrics**: [http://localhost:8000/metrics](http://localhost:8000/metrics)
- **Prometheus Server**: [http://localhost:9090](http://localhost:9090)
- **Grafana Dashboard**: [http://localhost:3000](http://localhost:3000) *(Pre-provisioned dashboard: no login required)*
- **Mock AI Analyzer**: [http://localhost:8001](http://localhost:8001)

---

### Option B: Running Locally (Standalone Python)

1. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   .\.venv\Scripts\activate    # Windows (or: source .venv/bin/activate on Unix)
   pip install -r requirements.txt
   ```

2. Start the Mock AI Analyzer (Terminal 1):
   ```bash
   python -m uvicorn analyzer.main:app --port 8001 --host 127.0.0.1
   ```

3. Start the Opportunity API (Terminal 2):
   ```bash
   python -m uvicorn app.main:app --port 8000 --host 127.0.0.1
   ```

---

## 🧪 Reproducing the Failure & Verifying the Fix

We provide automated load testing tools in `load-tests/` (supporting both containerized `k6` and standalone Python async runner).

### 1. Execute Broken Baseline Load Test
Under `IMPLEMENTATION_MODE=broken`, trigger concurrent load (50 requests across 10 concurrent workers):

```bash
python load-tests/run_load_test.py --scenario moderate
```
*Result*: ~54% error rate, p95 latency ~14.0s, database timeout errors.

### 2. Switch to Fixed Architecture
Update `.env` (or Docker Compose environment):
```bash
# In .env:
IMPLEMENTATION_MODE=fixed
```
Restart the API service and re-run the exact same test:
```bash
python load-tests/run_load_test.py --scenario moderate
```
*Result*: 0% error rate, 100% success (50/50), p95 latency ~1.54s, 7.03 req/sec throughput.

### 3. Automated Side-by-Side Benchmark
Run the automated comparison script to execute both passes back-to-back:
```bash
python load-tests/compare_benchmark.py --requests 50 --concurrency 10
```

---

## 📊 Measured Benchmark Results

| Metric / KPI | Broken Mode (Held Connection) | Fixed Mode (Scoped Sessions) | Improvement |
| :--- | :--- | :--- | :--- |
| **Total Requests** | 50 | 50 | - |
| **Concurrency (Workers)** | 10 | 10 | - |
| **Successful Requests (200 OK)** | 23 (46.0%) | 50 (100.0%) | **+54.0% (+117% relative)** |
| **Failed Requests (Errors)** | 27 (54.0%) | 0 (0.0%) | **100% Elimination of Errors** |
| **Total Test Duration** | 43.25s | 7.12s | **6.07x Faster Completion** |
| **Throughput (req/s)** | 1.16 req/sec | 7.03 req/sec | **6.06x Higher Throughput** |
| **Latency p50 (Median)** | 6.705s | 1.184s | **5.66x Lower Median Latency** |
| **Latency p90** | 13.325s | 1.526s | **8.73x Lower p90 Latency** |
| **Latency p95** | 13.994s | 1.547s | **9.05x Lower p95 Latency** |
| **Latency Max** | 15.325s | 1.739s | **8.81x Lower Max Latency** |
| **DB Acquisition Latency (p95)** | 5,000ms (Timeout) | 4.2ms | **1,190x Improvement** |

For the complete technical incident breakdown, including hypotheses ruled out and root cause telemetry, see the [Incident Debugging Report](file:///c:/Software%20Assignment/docs/debugging-report.md).

---

## 🔍 Observability Stack Details

1. **Structured JSON Logs with Request Tracing**:
   - Every request is tagged with an `X-Request-ID` via middleware and propagated into log context.
   - Emits structured events: `request_started`, `db_connection_acquisition_started`, `db_connection_acquired`, `downstream_call_started`, `downstream_call_completed`, `request_completed`, `request_failed`.

2. **Prometheus Telemetry**:
   - `http_requests_total` / `http_request_duration_seconds`
   - `downstream_request_duration_seconds`
   - `db_connection_acquisition_seconds`
   - `db_pool_connections_in_use` / `db_pool_exhaustion_errors_total`

3. **Grafana Dashboards**:
   - Pre-configured dashboard automatically provisioned at `http://localhost:3000` with panels for request throughput, percentile latency graphs, connection pool saturation gauges, and acquisition delay.

4. **Deep Health Check**:
   - `GET /health` tests live PostgreSQL ping, database pool capacity status, and downstream analyzer connectivity.

---

## ⚖️ Engineering Trade-offs & Decisions

1. **Mock AI Service vs Real LLM API**:
   - A mock downstream service with configurable latency and jitter was chosen over real external API keys. This guarantees deterministic reproducibility, zero cost, and eliminates upstream rate limits during load testing.
2. **Synchronous REST vs Asynchronous Task Queue**:
   - We maintained a synchronous request-response REST interface (`POST /analyze`) rather than an asynchronous background queue (Celery/RabbitMQ) because the assignment focuses on diagnosing connection pool starvation within a real-time request lifecycle.
3. **Connection Pool Bounds**:
   - Setting `DB_POOL_SIZE=5` and `DB_MAX_OVERFLOW=0` creates a clear, deterministic boundary that demonstrates pool contention under low virtual user counts (10–20 VUs) without requiring high-volume traffic generators.

---

## ⚠️ Known Limitations & Edge Cases

- **Client Timeout Sensitivity**: Under extreme concurrency ($>50$ concurrent requests), downstream AI latency (~1s) naturally creates HTTP queueing even without database contention; clients require appropriate HTTP timeouts.
- **Two-Phase Commit**: In the fixed implementation, if the downstream AI call succeeds but the subsequent DB save fails, the opportunity record exists without an analysis row. In high-scale production, an idempotent retry key or outbox pattern would handle partial writes.

---

## 🤖 AI Usage Disclosure

AI coding assistants (Claude / Cursor / Gemini) were utilized for rapid scaffolding of Docker configurations, Grafana JSON panels, and boilerplate typing. All architectural designs, pool instrumentation logic, debugging hypotheses, and telemetry pipelines were actively structured, tested, and validated.
