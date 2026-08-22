1. The Project We Should Build
Opportunity Analysis Service

A backend service inspired by your existing work on Opportunity OS.

The service receives an opportunity/job description and performs an analysis.

For example:

POST /analyze

Request:

{
  "title": "Software Engineering Intern",
  "company": "Example AI",
  "description": "We are looking for..."
}

The service:

                    ┌─────────────────────┐
                    │      Client         │
                    └──────────┬──────────┘
                               │
                               ▼
                    ┌─────────────────────┐
                    │     FastAPI API     │
                    │                     │
                    │  POST /analyze      │
                    └───────┬───────┬─────┘
                            │       │
                            │       │
                            ▼       ▼
                  ┌────────────┐  ┌──────────────┐
                  │ PostgreSQL │  │ AI Analyzer  │
                  │            │  │ / Mock API   │
                  └────────────┘  └──────────────┘

It will:

Receive an opportunity.
Store the request.
Call a downstream AI-analysis service.
Generate a structured analysis.
Store the result.
Return the response.

The application itself is intentionally simple because the interesting part is what happens when it is under load.

This aligns very well with the assignment's instruction that application complexity is not the point; the engineering and operational reasoning are.

2. The Core Failure We Will Engineer

I recommend using:

Database Connection Pool Exhaustion Caused by Holding Connections During Slow Downstream Calls

This is realistic, understandable, measurable, and produces a great debugging investigation.

Normal architecture

A request should ideally work like this:

Request arrives
      │
      ▼
Acquire DB connection
      │
      ▼
Save opportunity
      │
      ▼
Release DB connection
      │
      ▼
Call downstream AI service
      │
      ▼
Receive analysis
      │
      ▼
Acquire DB connection
      │
      ▼
Save result
      │
      ▼
Release connection
      │
      ▼
Return response

The important idea:

We do not hold a scarce database connection while waiting for a slow external service.

3. The Intentionally Broken Version

We deliberately implement the first version incorrectly.

Request arrives
      │
      ▼
Acquire DB connection
      │
      ▼
Save opportunity
      │
      ▼
CALL AI SERVICE
      │
      │   ⏳ 500ms – 2 seconds
      │
      ▼
Save result
      │
      ▼
Release DB connection

The database connection remains occupied during the entire external call.

Now imagine:

Database pool size = 5

With 5 concurrent requests:

Request 1 → DB Connection 1
Request 2 → DB Connection 2
Request 3 → DB Connection 3
Request 4 → DB Connection 4
Request 5 → DB Connection 5

All are now waiting for the downstream service.

Then:

Request 6 → waiting for DB connection
Request 7 → waiting
Request 8 → waiting
Request 9 → waiting
...

Under increasing concurrency:

                    Low Load
                        │
                        ▼
                 Everything works

                        │
                        │ Increase traffic
                        ▼

             DB connections stay occupied

                        │
                        ▼

              Connection acquisition slows

                        │
                        ▼

                  Request queue grows

                        │
                        ▼

                Some requests timeout

                        │
                        ▼

                  5xx responses

This perfectly satisfies the assignment requirement that the service should work normally under light usage but fail intermittently under certain conditions.

4. Recommended Tech Stack

I would use:

Backend
FastAPI

Reasons:

You already have enough Python familiarity to understand it quickly.
Fast to build using AI-assisted coding.
Async support.
Clean dependency injection.
Easy instrumentation.
Excellent for demonstrating request lifecycle issues.
Database
PostgreSQL

Using Docker Compose.

We deliberately configure:

Small connection pool

For example:

POOL_SIZE = 5
MAX_OVERFLOW = 0
POOL_TIMEOUT = 5 seconds

This makes the failure reproducible without needing hundreds of users.

ORM
SQLAlchemy Async

This gives us:

Database sessions
Connection pooling
Good observability opportunities
Observability

Start with:

Structured logging

Every log should contain:

{
  "timestamp": "...",
  "level": "INFO",
  "request_id": "abc123",
  "event": "downstream_request_started"
}

Important events:

request_started
db_connection_acquisition_started
db_connection_acquired
opportunity_saved
downstream_request_started
downstream_request_completed
result_saved
request_completed
request_failed
Metrics

Use:

Prometheus client
Prometheus
Grafana

But here's an important point:

Do not overbuild observability before the actual project works.

The minimum useful metrics:

HTTP request duration
HTTP request count
HTTP error count

Downstream API duration

Database connection acquisition time
Database pool utilization

Potential metrics:

http_requests_total

http_request_duration_seconds

http_request_errors_total

downstream_request_duration_seconds

db_connection_acquisition_seconds

db_pool_connections_active

db_pool_connections_waiting

The assignment explicitly lists logs, request IDs, metrics, traces, health checks, and dashboards as valid observability mechanisms. We don't need every one of them—just enough evidence to diagnose the failure convincingly.

5. The Downstream AI Service

I do not recommend initially using a real LLM API.

Instead, create a small downstream service:

Mock AI Analyzer Service

For example:

POST /analyze

It deliberately introduces variable latency:

await asyncio.sleep(random.uniform(0.5, 2.0))

Then returns:

{
  "match_score": 82,
  "summary": "Strong match for software engineering profile",
  "skills": [
    "Python",
    "FastAPI",
    "PostgreSQL"
  ]
}

Why this is better:

1. Reproducible

You control latency.

2. Cheap

No API costs.

3. Realistic enough

It behaves like a downstream dependency.

4. Better debugging

You can modify latency and failure rates during testing.

Later, if you have time, you could add:

ANALYZER_DELAY_MS
ANALYZER_FAILURE_RATE

controlled through environment variables.

For example:

Normal:

ANALYZER_MIN_DELAY=200
ANALYZER_MAX_DELAY=500

Failure scenario:

ANALYZER_MIN_DELAY=1000
ANALYZER_MAX_DELAY=3000

This makes your demo much more controlled.

6. Final Architecture

I recommend this:

                        ┌──────────────────┐
                        │                  │
                        │   Load Generator │
                        │      k6          │
                        │                  │
                        └────────┬─────────┘
                                 │
                                 ▼
                      ┌────────────────────┐
                      │                    │
                      │   FastAPI Service  │
                      │                    │
                      │ POST /analyze      │
                      │ GET /health        │
                      │ GET /metrics       │
                      │                    │
                      └──────┬────────┬────┘
                             │        │
                             │        │
                             ▼        ▼
                  ┌──────────────┐   ┌──────────────────┐
                  │ PostgreSQL   │   │ Analyzer Service │
                  │              │   │                  │
                  │ Pool Size: 5 │   │ Variable latency │
                  └──────────────┘   └──────────────────┘
                             │
                             │
                             ▼
                       ┌───────────┐
                       │Prometheus │
                       └─────┬─────┘
                             │
                             ▼
                         ┌───────┐
                         │Grafana│
                         └───────┘

Everything runs using:

Docker Compose
7. Project Structure

I would structure the repository like this:

unreliable-service/
│
├── app/
│   │
│   ├── main.py
│   │
│   ├── api/
│   │   ├── routes.py
│   │   └── health.py
│   │
│   ├── core/
│   │   ├── config.py
│   │   ├── logging.py
│   │   └── metrics.py
│   │
│   ├── db/
│   │   ├── database.py
│   │   └── models.py
│   │
│   ├── services/
│   │   ├── analyzer_client.py
│   │   └── opportunity_service.py
│   │
│   └── middleware/
│       └── request_id.py
│
├── analyzer/
│   └── main.py
│
├── load-tests/
│   └── load_test.js
│
├── prometheus/
│   └── prometheus.yml
│
├── grafana/
│   └── provisioning/
│
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── README.md
│
└── docs/
    ├── architecture.png
    ├── failure-evidence/
    └── debugging-report.md

Do not create all of this on Day 1.

We will build incrementally.

8. The Development Strategy

This is where AI-assisted coding becomes extremely useful.

Do not give Claude Code/Cursor one giant prompt:

Build the entire project with observability, PostgreSQL, Prometheus, Grafana, Docker, load testing, and a debugging exercise.

That will almost certainly create a project you don't fully understand.

Instead, we should build in small verified stages.

Phase 1 — Build the Smallest Working Service

First goal:

Client
  ↓
POST /analyze
  ↓
FastAPI
  ↓
PostgreSQL
  ↓
Mock Analyzer
  ↓
Response

Nothing else.

No Prometheus.

No Grafana.

No fancy logging.

No Docker complexity initially.

Prompt for your AI coding tool

You can give something close to:

We are building a technical assignment project called "Diagnose and Fix an Unreliable Production Service."

Do not build the complete project at once. We will build and verify it incrementally.

For Phase 1, create the smallest working version of the system.

Tech stack:

Python 3.11+
FastAPI
SQLAlchemy Async
PostgreSQL
httpx for calling a downstream service

Architecture:

Main FastAPI service exposes POST /analyze.
Request contains:
title
company
description
Main service stores the opportunity in PostgreSQL.
Main service calls a separate mock analyzer HTTP service.
The analyzer returns a structured response containing:
match_score
summary
skills
Main service stores the analysis result and returns it.

Create a clean but minimal project structure. Avoid adding Prometheus, Grafana, authentication, background workers, or unnecessary abstractions.

Use environment variables for database and analyzer URLs.

After implementation:

Explain the request lifecycle.
Show me how to run both services locally.
Give me example curl requests.
Do not move to additional features until I confirm this phase works.

Before writing or changing code, briefly explain the files you plan to create and why.

Phase 2 — Containerize It

Once Phase 1 works locally:

docker compose up --build

should start:

API
PostgreSQL
Analyzer

Test:

curl localhost:8000/health

and:

curl localhost:8000/analyze

At this stage, take a checkpoint:

git add .
git commit -m "feat: basic opportunity analysis service"

This is important because later you can show project evolution.

Phase 3 — Add Request IDs and Structured Logging

Now add middleware.

Every incoming request gets:

X-Request-ID

Example:

Request received

request_id=abc123
event=request_started
endpoint=/analyze

Later:

request_id=abc123
event=db_operation_started

Then:

request_id=abc123
event=downstream_call_started

Finally:

request_id=abc123
event=request_completed
duration_ms=1240

This gives you a way to trace one failing request across the logs.

AI prompt

Phase 1 and Phase 2 are working.

Now add observability without changing the existing business behavior.

Requirements:

Add request ID middleware.
Accept X-Request-ID if provided.
Otherwise generate a UUID.
Include the request ID in response headers.
Add structured JSON logging.
Log these lifecycle events:
request_started
database_operation_started
database_operation_completed
downstream_call_started
downstream_call_completed
request_completed
request_failed
Every log event should include:
timestamp
level
event
request_id
duration_ms where relevant

Keep the implementation simple and readable.

Do not add Prometheus or Grafana yet.

After implementation, explain how I can trace one request from beginning to end using its request ID.

Phase 4 — Add Metrics

Now we add metrics.

The first dashboard can be extremely simple.

Track:

Request metrics
Request count
Request errors
Request duration
Downstream metrics
Analyzer latency
Analyzer failures
Database metrics
Connection acquisition time

At this stage, we don't necessarily need Grafana.

Prometheus metrics at:

GET /metrics

are enough initially.

Test that they are changing under requests.

Phase 5 — Create the Failure

Now comes the interesting part.

Create two modes:

SAFE_MODE=false

and:

SAFE_MODE=true

Or even better:

IMPLEMENTATION_MODE=broken
IMPLEMENTATION_MODE=fixed

In the broken version:

DB transaction/session
       │
       ├── save request
       │
       ├── WAIT for downstream service
       │
       └── save result

In the fixed version:

DB session
      │
      ├── save request
      │
      └── RELEASE

Downstream call

New DB session
      │
      ├── save result
      │
      └── RELEASE

This is incredibly useful because:

Same application
Same infrastructure
Same traffic

Only architecture changes.

That makes the before/after experiment scientifically cleaner.

9. How to Trigger the Failure

Use a deliberately small pool:

POOL_SIZE=5
MAX_OVERFLOW=0
POOL_TIMEOUT=5

Then configure downstream latency:

MIN_DELAY_MS=1000
MAX_DELAY_MS=2000

Now send concurrent traffic.

I recommend k6.

Example progression:

10 requests, concurrency 1

Expected:

Everything works.

Then:

20 requests, concurrency 5

Still mostly fine.

Then:

50 requests, concurrency 10

Now:

Connections are exhausted.
Requests wait.
Latency rises.
Timeouts begin.

Then:

100 requests, concurrency 20

The failure should be obvious.

10. The Most Important Part: The Debugging Investigation

Do not present it as:

I intentionally made a database connection bug, then fixed it.

That would completely weaken the exercise.

Instead, simulate a real debugging process.

Your documentation should start with:

Incident

Under concurrent traffic, the Opportunity Analysis Service experiences intermittent request failures and significantly increased response latency. The service behaves normally under light traffic.

Then:

Evidence
Low traffic
Requests: 20
Error rate: 0%
p50: 1.2 seconds
p95: 1.9 seconds
Higher concurrency
Requests: 100
Error rate: 30%
p50: 4.8 seconds
p95: >15 seconds

Again, use your actual measured numbers.

11. Hypothesis 1 — Downstream Service Is Slow

You observe:

Requests are slow.

Natural assumption:

The analyzer service is the bottleneck.

You inspect:

downstream_request_duration_seconds

Result:

p95 downstream latency = 1.8 seconds

But failing requests take:

10–15 seconds.

Conclusion:

The downstream dependency contributes latency but does not explain the extreme tail latency.

❌ Rejected.

12. Hypothesis 2 — API Server Cannot Handle Concurrency

You observe increasing failures.

Potential explanation:

Maybe FastAPI/Uvicorn workers cannot process enough concurrent requests.

You increase worker configuration or test equivalent concurrency scenarios.

If the failure pattern remains strongly correlated with database connection waiting, this hypothesis is rejected.

❌ Rejected.

This satisfies the assignment's requirement for at least two investigated hypotheses that turned out to be wrong.

13. Hypothesis 3 — Database Connection Contention

Now you investigate:

db_connection_acquisition_seconds

Under low load:

5–10 ms

Under load:

100 ms
500 ms
2 seconds
5 seconds
timeout

At the same time:

Pool utilization = 5/5

This is the clue.

You correlate the logs:

Request A:
DB acquired
Downstream call started
... 1.8 seconds ...
Downstream completed
DB released

The connection is held throughout the downstream call.

Root cause identified.

14. The Fix

Change:

BEGIN DB SESSION

save opportunity

call external service

save result

END DB SESSION

to:

BEGIN DB SESSION

save opportunity

END DB SESSION


CALL EXTERNAL SERVICE


BEGIN NEW DB SESSION

save result

END DB SESSION

Now repeat the exact same test.

15. Before and After Experiment

Your final report should have something like:

Metric	Broken	Fixed
Requests	100	100
Concurrency	20	20
Error Rate	X%	Y%
p50 latency	X	Y
p95 latency	X	Y
DB acquisition p95	X	Y
Pool exhaustion events	X	Y

This is extremely strong evidence.

16. Grafana Dashboard

Only add this once everything else works.

I recommend three panels:

Panel 1
Request latency

Show:

p50
p95
Panel 2
Error rate
Panel 3
Database connection acquisition latency

The ideal screenshot/video sequence:

Load test starts
        ↓
Request latency rises
        ↓
DB acquisition latency rises
        ↓
Errors begin
        ↓
Switch to fixed version
        ↓
Run same test
        ↓
Metrics stabilize

That would make an excellent demo.

17. Suggested Git Commit History

This is optional, but I think it will make the project look more naturally developed.

feat: add basic opportunity analysis API

feat: add PostgreSQL persistence

feat: add mock analyzer service

chore: containerize services with docker compose

feat: add structured logging and request IDs

feat: add Prometheus metrics

test: add concurrent load test

experiment: reproduce intermittent production failure

fix: release database connection before downstream call

docs: document investigation and root cause
18. How to Use AI Coding Tools Properly

This assignment explicitly encourages AI use but also warns that you must understand and be able to modify everything you submit.

So our workflow should be:

Rule 1: Never ask AI to build everything

Instead:

Plan
↓
Implement one component
↓
Run it
↓
Inspect output
↓
Understand it
↓
Commit
↓
Move to next component
Rule 2: Ask AI to explain its changes

After every meaningful implementation:

Explain the exact request flow and why each file was added. Identify any parts of the code that I should understand before proceeding.

Then:

If I were asked to modify this during an interview, what are the three most likely changes and where would I make them?

This is incredibly useful for preparing for the technical interview.

Rule 3: Use AI for debugging, but inspect evidence first

Don't say:

The app is broken. Fix it.

Instead:

Here are:
1. The exact error
2. Relevant logs
3. The request ID
4. Metrics before and during the failure
5. My current hypothesis

Help me design the next debugging experiment.
Do not modify code yet.

This mirrors the mindset the assignment is testing.

19. A Better Workflow for You

I recommend we do this in six checkpoints:

Checkpoint 1 — Working System
FastAPI
+
PostgreSQL
+
Mock Analyzer
Checkpoint 2 — Containerized
docker compose up

Everything works.

Checkpoint 3 — Observability
Request IDs
+
Structured logs
+
Basic metrics
Checkpoint 4 — Reproducible Failure
Small DB pool
+
Slow downstream dependency
+
Concurrent load
Checkpoint 5 — Investigation
Symptom
↓
Hypothesis 1 ❌
↓
Hypothesis 2 ❌
↓
Evidence
↓
Root Cause ✅
Checkpoint 6 — Fix + Comparison
Broken implementation
        VS
Fixed implementation

Same load test.

Measure everything.

My Recommended Scope

I would not initially add:

Authentication
Real LLM integration
Frontend
Kubernetes
Redis
Background workers
AWS infrastructure
Terraform
Distributed tracing

All of these can make the project look more impressive superficially but increase the risk that you cannot confidently defend it.

The assignment itself emphasizes that the best solution is the simplest system you can confidently operate.

Our goal should be:

A small service, one subtle failure, excellent instrumentation, a convincing debugging investigation, and strong before/after evidence.

That is much more impressive than a giant architecture you assembled with AI.