# Technical Interview Preparation & Defense Guide

This document prepares you to defend your implementation and answer every question outlined in the evaluation rubric of **Software / DevOps Stack — Task 1**.

---

## 🎯 1. Core Discussion Points

### Q1: "What was the largest bottleneck in the system?"
> **Answer**:  
> "The primary bottleneck was **connection pool contention** on PostgreSQL. Holding database connections open while awaiting external asynchronous HTTP responses (0.5s–1.5s) tied up all 5 pool connections. The actual database queries only took ~3–5ms, meaning >99% of the connection checkout time was spent idling on downstream network I/O. Once concurrency exceeded the pool size, incoming requests backed up in the acquisition queue and failed after the 5.0-second timeout."

---

### Q2: "How did you form and eliminate hypotheses during debugging?"
> **Answer**:  
> "I used telemetry-driven elimination rather than code guessing:
> 1. **Hypothesis 1 (Downstream Slowdown)**: Checked `downstream_request_duration_seconds`. The external service responded consistently in 0.8s–1.3s with 0% errors, which did not account for the 10s+ request tail latency or client 500s $\rightarrow$ **Rejected**.
> 2. **Hypothesis 2 (ASGI Server / CPU Starvation)**: Monitored CPU usage and lightweight `/health` response times. CPU stayed below 5% and health checks responded in <5ms, proving the async event loop was unblocked $\rightarrow$ **Rejected**.
> 3. **Hypothesis 3 (DB Connection Contention)**: Inspected `db_pool_connections_in_use` (which was saturated at 5/5) and `db_connection_acquisition_seconds` (which spiked directly to the 5.0s timeout limit). Correlated logs using `request_id` proved the connection checkout spanned the entire duration of the external call $\rightarrow$ **Confirmed Root Cause**."

---

### Q3: "Why did you optimize session scoping rather than increasing pool size?"
> **Answer**:  
> "Increasing pool size (e.g. from 5 to 100) is a **temporary band-aid**, not an architectural fix. If downstream latency spikes or traffic scales 10x, a larger pool will still exhaust and simultaneously exhaust PostgreSQL server resources (memory per connection, max backend processes). Decoupling database sessions from external I/O addresses the fundamental design flaw: database connections are now held for only ~3ms, allowing a small pool of 5 connections to easily handle hundreds of concurrent requests."

---

### Q4: "What trade-offs did your optimization introduce?"
> **Answer**:  
> "In the broken version, everything was wrapped in a single database transaction. By decoupling into two distinct transactions (save opportunity $\rightarrow$ call AI $\rightarrow$ save analysis), we trade single-transaction atomicity for horizontal scalability and resource availability.  
> If the downstream call succeeds but the second database write fails, an opportunity record exists without a corresponding analysis record. In a mission-critical production environment, we would handle this with an outbox pattern, idempotent background retry worker, or state machine (`status: PENDING | COMPLETED | FAILED`)."

---

### Q5: "What happens if traffic increases 10x?"
> **Answer**:  
> 1. **Database layer**: Fully protected. Queries execute in ~3ms, so pool utilization remains low.
> 2. **Downstream AI dependency**: Becomes the next bottleneck. At 10x concurrency, downstream throughput limits and latency will queue at the HTTP client level.
> 3. **Mitigations**:
>    - Add **Redis caching** for identical opportunity analyses (deduplication via hash).
>    - Transition from synchronous REST to an **asynchronous job processing model** (FastAPI enqueues to Redis/RabbitMQ $\rightarrow$ Celery/ARQ workers process downstream calls $\rightarrow$ Webhooks or SSE notify the client).
>    - Configure **bulkheads and circuit breakers** to shed load gracefully before degrading the primary API.

---

### Q6: "What happens if the database becomes unavailable?"
> **Answer**:  
> "The `/health` endpoint detects database connection failure and immediately marks the service as `degraded` (HTTP 503), prompting container orchestrators (Kubernetes / Docker) or load balancers to route traffic away. Incoming requests fail fast with structured error logs and appropriate HTTP 503/500 responses rather than hanging indefinitely."

---

### Q7: "What did you deliberately choose NOT to build, and why?"
> **Answer**:  
> "I deliberately avoided adding Kubernetes, Kafka/RabbitMQ message queues, Redis caches, authentication servers, or a complex frontend.  
> The assignment guidelines explicitly state that *a good solution is the simplest system you can confidently operate*. Adding unnecessary infrastructure adds operational overhead without improving our ability to measure, diagnose, and fix the core request-lifecycle failure."

---

## 📋 2. Live Debugging Strategy (If given a new bug live in the interview)

If the interviewer introduces a new failure during the interview, follow this 4-step framework:

1. **Step 1: Check Ingress & Health**:
   - Query `/health` to verify database and downstream status.
   - Inspect HTTP status codes (`GET /metrics`) to determine if it is a 4xx (client validation), 502/504 (gateway/downstream), or 500 (internal error).
2. **Step 2: Trace a Specific Request**:
   - Grab a failed `request_id` from the response header `X-Request-ID`.
   - Filter logs for that `request_id` to observe the exact lifecycle step where failure occurred (`db_connection_acquisition`, `downstream_call`, etc.).
3. **Step 3: Check Metrics / Saturation**:
   - Inspect connection pool gauges (`db_pool_connections_in_use`).
   - Inspect histogram latencies (`http_request_duration_seconds` vs `downstream_request_duration_seconds`).
4. **Step 4: Formulate Hypothesis & Propose Targeted Fix**:
   - State the hypothesis aloud backed by metric evidence before making code modifications.
