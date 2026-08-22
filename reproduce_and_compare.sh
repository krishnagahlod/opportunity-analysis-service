#!/bin/bash
set -e

echo "========================================================================"
echo "  Opportunity Analysis Service: Failure Reproduction & Benchmark Runner"
echo "========================================================================"

PYTHON_CMD="python3"
if [ -f ".venv/bin/python" ]; then
    PYTHON_CMD=".venv/bin/python"
fi

echo -e "\n[1/3] Running Automated Test Suite..."
$PYTHON_CMD -m pytest tests/ -q

echo -e "\n[2/3] Executing Side-by-Side Load Test Experiment..."
$PYTHON_CMD load-tests/compare_benchmark.py --requests 50 --concurrency 10

echo -e "\n[3/3] Completed. Check docs/debugging-report.md for full analysis."
