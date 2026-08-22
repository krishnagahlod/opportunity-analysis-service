import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from tabulate import tabulate
from run_load_test import execute_load_test

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

def set_docker_mode(mode: str):
    """Updates the IMPLEMENTATION_MODE in .env and restarts the API container."""
    print(f"\n[*] Switching IMPLEMENTATION_MODE to: [{mode.upper()}] ...")

    env_lines = []
    if os.path.exists(".env"):
        with open(".env", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("IMPLEMENTATION_MODE="):
                    continue
                env_lines.append(line.rstrip())
    env_lines.append(f"IMPLEMENTATION_MODE={mode}")

    with open(".env", "w", encoding="utf-8") as f:
        f.write("\n".join(env_lines) + "\n")

    try:
        subprocess.run(["docker", "compose", "up", "-d", "--no-deps", "api"], check=True)
        print("[*] Waiting 5s for API container healthcheck to settle...")
        time.sleep(5)
    except Exception:
        print("[!] Note: Running against standalone local service process.")

async def run_comparison(url: str, requests: int, concurrency: int):
    print("=" * 80)
    print("AUTOMATED BENCHMARK COMPARISON EXPERIMENT")
    print(f"Target: {url} | Requests: {requests} | Concurrency: {concurrency}")
    print("=" * 80)

    # 1. Run Broken Baseline
    set_docker_mode("broken")
    broken_summary = await execute_load_test(url, requests, concurrency)

    time.sleep(2)

    # 2. Run Fixed Architecture
    set_docker_mode("fixed")
    fixed_summary = await execute_load_test(url, requests, concurrency)

    # 3. Print Comparative Markdown Table
    table_data = [
        ["Total Requests", broken_summary["total_requests"], fixed_summary["total_requests"]],
        ["Concurrency (VUs)", broken_summary["concurrency"], fixed_summary["concurrency"]],
        ["Successful Requests (200 OK)", broken_summary["successful_requests"], fixed_summary["successful_requests"]],
        ["Failed Requests (Errors)", broken_summary["failed_requests"], fixed_summary["failed_requests"]],
        ["Error Rate (%)", f"{broken_summary['error_rate_pct']}%", f"{fixed_summary['error_rate_pct']}%"],
        ["Total Test Duration", f"{broken_summary['total_time_sec']}s", f"{fixed_summary['total_time_sec']}s"],
        ["Throughput (req/s)", f"{broken_summary['throughput_rps']} rps", f"{fixed_summary['throughput_rps']} rps"],
        ["Latency p50 (Median)", f"{broken_summary['latency_p50_sec']}s", f"{fixed_summary['latency_p50_sec']}s"],
        ["Latency p90", f"{broken_summary['latency_p90_sec']}s", f"{fixed_summary['latency_p90_sec']}s"],
        ["Latency p95", f"{broken_summary['latency_p95_sec']}s", f"{fixed_summary['latency_p95_sec']}s"],
        ["Latency p99", f"{broken_summary['latency_p99_sec']}s", f"{fixed_summary['latency_p99_sec']}s"],
        ["Max Latency", f"{broken_summary['latency_max_sec']}s", f"{fixed_summary['latency_max_sec']}s"],
    ]

    headers = ["Metric / KPI", "Broken (Leaked Connection)", "Fixed (Scoped Sessions)"]
    print("\n" + "=" * 80)
    print("FINAL BEFORE VS AFTER BENCHMARK RESULTS")
    print("=" * 80)
    print(tabulate(table_data, headers=headers, tablefmt="github"))
    print("=" * 80 + "\n")

    # Save to JSON file for documentation
    output_path = os.path.join("docs", "benchmark_comparison.json")
    os.makedirs("docs", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump({
            "broken": broken_summary,
            "fixed": fixed_summary,
            "comparison_table": table_data
        }, f, indent=2)
    print(f"Saved benchmark metrics to {output_path}")

def main():
    parser = argparse.ArgumentParser(description="Run side-by-side benchmark comparison")
    parser.add_argument("--url", default="http://localhost:8000/analyze")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=20)
    args = parser.parse_args()

    asyncio.run(run_comparison(args.url, args.requests, args.concurrency))

if __name__ == "__main__":
    main()
