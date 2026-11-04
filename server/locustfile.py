"""Load test for paper Table 4.8 (sequential and concurrent requests: latency, Safe Default rate, memory timings).

    pip install -r requirements-dev.txt
    locust -f locustfile.py --host http://localhost:8000 --headless -u 1 -r 1 -t 5m --csv results/u1
    (then -u 3 and -u 5; set CHORDLOGIC_RATE_LIMIT_PER_MINUTE high enough on the server for the test)

Each simulated learner keeps one session and asks the same mix of questions as the user study.
"""

import random

from locust import HttpUser, between, task

PROMPTS = ["Give me a beginner progression in G major", "Explain it", "What comes next?", "Show me a C chord",
           "Explain C G Am F step by step", "I know G, C, D and Em", "Give me a progression in A minor",
           "What does V mean in D major?"]


class Learner(HttpUser):
    wait_time = between(2, 6)

    def on_start(self):
        self.session_id = None

    @task
    def ask(self):
        body = {"user_prompt": random.choice(PROMPTS)}
        if self.session_id:
            body["session_id"] = self.session_id
        with self.client.post("/api/generate", json=body, catch_response=True) as r:
            if r.status_code != 200:
                r.failure(f"HTTP {r.status_code}")
                return
            d = r.json()
            self.session_id = d["session_id"]
            if d["safe_default_triggered"]:
                r.success()  # counted from the server's answers, not as a failure
