from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST

# HTTP Server Metrics
HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total count of HTTP requests processed",
    ["method", "endpoint", "status_code"]
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "Total HTTP request processing duration in seconds",
    ["method", "endpoint"],
    buckets=[0.05, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 15.0]
)

# Downstream Dependency Metrics
DOWNSTREAM_REQUEST_DURATION_SECONDS = Histogram(
    "downstream_request_duration_seconds",
    "Latency of downstream service calls in seconds",
    ["service", "status"],
    buckets=[0.1, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 5.0]
)

DOWNSTREAM_REQUESTS_TOTAL = Counter(
    "downstream_requests_total",
    "Total requests sent to downstream dependencies",
    ["service", "status"]
)

# Database Connection Pool Metrics
DB_CONNECTION_ACQUISITION_SECONDS = Histogram(
    "db_connection_acquisition_seconds",
    "Time spent waiting to acquire a connection from the database connection pool in seconds",
    ["mode"],
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.5, 10.0]
)

DB_POOL_IN_USE = Gauge(
    "db_pool_connections_in_use",
    "Number of database connections currently checked out / in use",
    ["mode"]
)

DB_POOL_OVERFLOW = Gauge(
    "db_pool_connections_overflow",
    "Number of overflow connections opened beyond pool_size",
    ["mode"]
)

DB_POOL_WAITING = Gauge(
    "db_pool_connections_waiting",
    "Estimated number of tasks waiting to acquire a connection from the pool",
    ["mode"]
)

DB_POOL_EXHAUSTION_TOTAL = Counter(
    "db_pool_exhaustion_errors_total",
    "Total count of database connection pool timeout / exhaustion errors encountered",
    ["mode"]
)
