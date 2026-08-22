import argparse
import asyncio
import json
import statistics
import sys
import time
import uuid
from typing import List, Dict, Any
import httpx

# Ensure UTF-8 output across all platforms
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

SAMPLE_JOBS = [
    {"title": "Senior Backend Engineer", "company": "Apex Systems", "description": "Hands-on experience with FastAPI, Python async, and PostgreSQL connection pooling."},
    {"title": "DevOps Architect", "company": "Nebula Cloud", "description": "Designing high-scale Kubernetes clusters, Prometheus alerting, and Grafana dashboards."},
    {"title": "Site Reliability Engineer", "company": "Starlight AI", "description": "Diagnosing production latency spikes, database contention, and microservice degradation."},
    {"title": "Platform Infrastructure Engineer", "company": "Vector Dynamics", "description": "Building fault-tolerant REST APIs, connection pooling optimizations, and Docker orchestration."},
    {"title": "Distributed Systems Specialist", "company": "Quantum Labs", "description": "Optimizing async database sessions, high concurrency pipelines, and preventing thread exhaustion."}
]

class LoadTestResult:
    def __init__(self, request_id: str, status_code: int, duration_sec: float, error: str = ""):
        self.request_id = request_id
        self.status_code = status_code
        self.duration_sec = duration_sec
        self.error = error

async def send_single_request(client: httpx.AsyncClient, url: str, item_idx: int) -> LoadTestResult:
    job = SAMPLE_JOBS[item_idx % len(SAMPLE_JOBS)]
    req_id = f"loadtest-{uuid.uuid4().hex[:8]}"
    start = time.perf_counter()
    try:
        resp = await client.post(
            url,
            json=job,
            headers={"X-Request-ID": req_id, "Content-Type": "application/json"}
        )
        duration = time.perf_counter() - start
        if resp.status_code == 200:
            return LoadTestResult(req_id, 200, duration)
        else:
            err_msg = resp.text[:120].replace("\n", " ")
            return LoadTestResult(req_id, resp.status_code, duration, err_msg)
    except Exception as exc:
        duration = time.perf_counter() - start
        return LoadTestResult(req_id, 0, duration, f"{exc.__class__.__name__}: {str(exc)[:100]}")

async def run_worker(queue: asyncio.Queue, results: List[LoadTestResult], client: httpx.AsyncClient, url: str):
    while not queue.empty():
        try:
            item_idx = queue.get_nowait()
        except asyncio.QueueEmpty:
            break
        res = await send_single_request(client, url, item_idx)
        results.append(res)
        queue.task_done()

async def execute_load_test(url: str, total_requests: int, concurrency: int) -> Dict[str, Any]:
    print(f"\n========================================================================")
    print(f">> Starting Load Test against: {url}")
    print(f"[*] Total Requests: {total_requests} | Concurrency (Workers): {concurrency}")
    print(f"========================================================================")

    queue = asyncio.Queue()
    for i in range(total_requests):
        queue.put_nowait(i)

    results: List[LoadTestResult] = []
    timeout_config = httpx.Timeout(15.0, connect=5.0)

    start_overall = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout_config, limits=httpx.Limits(max_connections=concurrency + 10)) as client:
        workers = [
            asyncio.create_task(run_worker(queue, results, client, url))
            for _ in range(concurrency)
        ]
        await asyncio.gather(*workers)

    total_time = time.perf_counter() - start_overall

    # Calculate statistics
    durations = [r.duration_sec for r in results]
    successes = [r for r in results if r.status_code == 200]
    failures = [r for r in results if r.status_code != 200]

    durations_sorted = sorted(durations)
    p50 = statistics.median(durations)
    p90 = durations_sorted[int(len(durations_sorted) * 0.90)] if durations_sorted else 0
    p95 = durations_sorted[int(len(durations_sorted) * 0.95)] if durations_sorted else 0
    p99 = durations_sorted[int(len(durations_sorted) * 0.99)] if durations_sorted else 0
    avg_latency = statistics.mean(durations) if durations else 0

    error_rate = (len(failures) / total_requests) * 100 if total_requests > 0 else 0
    throughput = total_requests / total_time if total_time > 0 else 0

    # Categorize error types
    error_summary = {}
    for f in failures:
        key = f"HTTP {f.status_code}: {f.error}" if f.status_code != 0 else f.error
        error_summary[key] = error_summary.get(key, 0) + 1

    summary = {
        "total_requests": total_requests,
        "concurrency": concurrency,
        "successful_requests": len(successes),
        "failed_requests": len(failures),
        "error_rate_pct": round(error_rate, 2),
        "total_time_sec": round(total_time, 2),
        "throughput_rps": round(throughput, 2),
        "latency_min_sec": round(min(durations), 3) if durations else 0,
        "latency_p50_sec": round(p50, 3),
        "latency_p90_sec": round(p90, 3),
        "latency_p95_sec": round(p95, 3),
        "latency_p99_sec": round(p99, 3),
        "latency_max_sec": round(max(durations), 3) if durations else 0,
        "latency_avg_sec": round(avg_latency, 3),
        "error_breakdown": error_summary
    }

    # Print Formatted Report
    print("\n--- RESULTS SUMMARY ---")
    print(f"Total Completed:      {total_requests} in {summary['total_time_sec']}s ({summary['throughput_rps']} req/sec)")
    print(f"Successful (200 OK):  {summary['successful_requests']} ({100 - summary['error_rate_pct']}%)")
    print(f"Failed / Errors:      {summary['failed_requests']} ({summary['error_rate_pct']}%)")
    print(f"Latency p50:          {summary['latency_p50_sec']}s")
    print(f"Latency p90:          {summary['latency_p90_sec']}s")
    print(f"Latency p95:          {summary['latency_p95_sec']}s")
    print(f"Latency p99:          {summary['latency_p99_sec']}s")
    print(f"Latency Max:          {summary['latency_max_sec']}s")

    if error_summary:
        print("\n--- ERROR BREAKDOWN ---")
        for err, count in error_summary.items():
            print(f"  [{count}x] {err}")
    print("========================================================================\n")

    return summary

def main():
    parser = argparse.ArgumentParser(description="Opportunity Analysis Service Load Tester")
    parser.add_argument("--url", default="http://localhost:8000/analyze", help="Endpoint URL")
    parser.add_argument("--concurrency", type=int, default=20, help="Number of concurrent virtual workers")
    parser.add_argument("--requests", type=int, default=100, help="Total number of requests to dispatch")
    parser.add_argument("--scenario", choices=["light", "moderate", "heavy"], help="Pre-set load scenario")
    parser.add_argument("--json", action="store_true", help="Output raw JSON summary")

    args = parser.parse_args()

    concurrency = args.concurrency
    requests = args.requests

    if args.scenario == "light":
        requests, concurrency = 20, 3
    elif args.scenario == "moderate":
        requests, concurrency = 50, 10
    elif args.scenario == "heavy":
        requests, concurrency = 100, 20

    summary = asyncio.run(execute_load_test(args.url, requests, concurrency))

    if args.json:
        print(json.dumps(summary, indent=2))

if __name__ == "__main__":
    main()
