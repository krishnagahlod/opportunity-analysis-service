# One-Click Failure Reproduction & Comparison Runner for Windows
Write-Host "========================================================================" -ForegroundColor Cyan
Write-Host "  Opportunity Analysis Service: Failure Reproduction & Benchmark Runner" -ForegroundColor Cyan
Write-Host "========================================================================" -ForegroundColor Cyan

# 1. Check Python virtual environment
if (Test-Path ".\.venv\Scripts\python.exe") {
    $pythonCmd = ".\.venv\Scripts\python.exe"
} else {
    $pythonCmd = "python"
}

Write-Host "`n[1/3] Running Automated Test Suite..." -ForegroundColor Yellow
& $pythonCmd -m pytest tests/ -q

Write-Host "`n[2/3] Executing Side-by-Side Load Test Experiment..." -ForegroundColor Yellow
& $pythonCmd load-tests/compare_benchmark.py --requests 50 --concurrency 10

Write-Host "`n[3/3] Completed. Check docs/debugging-report.md for full analysis." -ForegroundColor Green
