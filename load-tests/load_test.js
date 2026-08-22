import http from 'k6/http';
import { check, sleep } from 'k6';
import { Trend, Rate, Counter } from 'k6/metrics';

const errorRate = new Rate('custom_error_rate');
const latencyTrend = new Trend('custom_request_duration');
const successfulRequests = new Counter('custom_successful_requests');

export const options = {
  scenarios: {
    // Scenario: Concurrent load ramp-up to trigger pool exhaustion
    ramp_up_stress: {
      executor: 'ramping-vus',
      startVUs: 1,
      stages: [
        { duration: '10s', target: 5 },   // Low load (within pool size 5)
        { duration: '15s', target: 15 },  // Medium concurrency (saturates pool)
        { duration: '20s', target: 25 },  // High concurrency (triggers severe timeouts in broken mode)
        { duration: '10s', target: 0 },   // Cool down
      ],
      gracefulRampDown: '5s',
    },
  },
  thresholds: {
    'http_req_duration': ['p(95)<3000'], // Goal: 95% of requests under 3s
    'custom_error_rate': ['rate<0.05'],  // Goal: error rate < 5%
  },
};

const JOB_TITLES = [
  'Senior Backend Engineer',
  'DevOps Architect',
  'Site Reliability Engineer',
  'Full Stack Developer',
  'Cloud Infrastructure Engineer',
  'Platform Engineer',
  'Machine Learning Operations Engineer',
  'Staff Systems Engineer'
];

const COMPANIES = [
  'Apex Systems', 'Nebula Cloud', 'Vector Dynamics',
  'Starlight AI', 'Horizon Networks', 'Quantum Labs'
];

const DESCRIPTIONS = [
  'Looking for deep experience in Python, FastAPI, PostgreSQL, and high-concurrency systems.',
  'Seeking an SRE to build resilient microservice architectures, CI/CD pipelines, and Prometheus monitoring.',
  'Building next-generation distributed platforms with Kubernetes, Docker, and async database connections.',
  'Architecting fault-tolerant backend services and diagnosing production bottlenecks under heavy load.'
];

export default function () {
  const targetUrl = __ENV.TARGET_URL || 'http://localhost:8000/analyze';

  const payload = JSON.stringify({
    title: JOB_TITLES[Math.floor(Math.random() * JOB_TITLES.length)],
    company: COMPANIES[Math.floor(Math.random() * COMPANIES.length)],
    description: DESCRIPTIONS[Math.floor(Math.random() * DESCRIPTIONS.length)],
  });

  const params = {
    headers: {
      'Content-Type': 'application/json',
      'X-Request-ID': `k6-${__VU}-${__ITER}-${Date.now()}`,
    },
    timeout: '12s',
  };

  const res = http.post(targetUrl, payload, params);

  const isSuccess = check(res, {
    'status is 200': (r) => r.status === 200,
    'has match_score': (r) => {
      try {
        const body = JSON.parse(r.body);
        return body && typeof body.match_score === 'number';
      } catch (e) {
        return false;
      }
    },
  });

  errorRate.add(!isSuccess);
  latencyTrend.add(res.timings.duration);

  if (isSuccess) {
    successfulRequests.inc();
  }

  // Short realistic pause between user requests
  sleep(0.2);
}
