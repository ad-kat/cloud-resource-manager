"""
Locust load test for Cloud Resource Manager.

Usage:
    pip install locust
    locust -f tests/locustfile.py --host https://cloud-resource-manager-n2f4.onrender.com

Then open http://localhost:8089, set users/spawn rate, and click Start.

For a headless run (CI-friendly):
    locust -f tests/locustfile.py --host https://cloud-resource-manager-n2f4.onrender.com \
           --headless -u 20 -r 5 --run-time 60s --csv results/load_test
"""

import random
import uuid

from locust import HttpUser, between, task


RESOURCE_TYPES = ["vm", "bucket", "function", "database"]
COST_CENTRES   = ["eng-platform", "data-science", "finops", "ml-infra"]
REGIONS        = ["us-east-1", "eu-west-2", "ap-southeast-1"]


class CloudResourceUser(HttpUser):
    """
    Simulates a FinOps engineer exercising the full API surface:
    provisioning, querying, cost inspection and policy updates.
    """
    wait_time = between(0.5, 2.0)

    def on_start(self):
        self._resource_ids: list[str] = []

    # ── Read-heavy (most common in production) ──────────────────────

    @task(5)
    def list_resources(self):
        self.client.get("/resources", name="/resources [list]")

    @task(4)
    def get_pricing_rates(self):
        self.client.get("/cost/rates", name="/cost/rates")

    @task(3)
    def get_dashboard_json(self):
        self.client.get("/dashboard/", name="/dashboard/ [json]")

    @task(3)
    def cost_by_cost_centre(self):
        self.client.get("/cost/by-cost-centre", name="/cost/by-cost-centre")

    @task(2)
    def cost_forecast(self):
        days = random.choice([7, 30, 90])
        self.client.get(f"/cost/forecast?days={days}", name="/cost/forecast")

    @task(2)
    def budget_alerts(self):
        self.client.get("/cost/budgets/alerts", name="/cost/budgets/alerts")

    @task(2)
    def filter_by_type(self):
        rtype = random.choice(RESOURCE_TYPES)
        self.client.get(f"/resources?type={rtype}", name="/resources?type=[type]")

    @task(1)
    def health_check(self):
        self.client.get("/health", name="/health")

    # ── Write operations (less frequent) ────────────────────────────

    @task(3)
    def provision_resource(self):
        payload = {
            "name":        f"load-test-{uuid.uuid4().hex[:8]}",
            "type":        random.choice(RESOURCE_TYPES),
            "owner":       "loadtest@example.com",
            "region":      random.choice(REGIONS),
            "ttl_hours":   random.choice([1, 2, 4, 8]),
            "policy_tags": {
                "env":         random.choice(["dev", "staging"]),
                "cost-centre": random.choice(COST_CENTRES),
            },
        }
        with self.client.post("/resources", json=payload, name="/resources [provision]", catch_response=True) as resp:
            if resp.status_code == 201:
                rid = resp.json().get("id")
                if rid:
                    self._resource_ids.append(rid)
                resp.success()
            else:
                resp.failure(f"Provision failed: {resp.status_code}")

    @task(2)
    def get_single_resource(self):
        if not self._resource_ids:
            return
        rid = random.choice(self._resource_ids)
        self.client.get(f"/resources/{rid}", name="/resources/{id}")

    @task(2)
    def cost_estimate(self):
        if not self._resource_ids:
            return
        rid = random.choice(self._resource_ids)
        self.client.get(f"/cost/estimate/{rid}", name="/cost/estimate/{id}")

    @task(1)
    def stop_resource(self):
        if not self._resource_ids:
            return
        rid = random.choice(self._resource_ids)
        self.client.patch(
            f"/resources/{rid}/policy",
            json={"status": "stopped"},
            name="/resources/{id}/policy [stop]",
        )

    @task(1)
    def set_budget(self):
        self.client.post(
            "/cost/budgets",
            params={
                "cost_centre":   random.choice(COST_CENTRES),
                "monthly_limit": random.choice([500, 1000, 2500, 5000]),
            },
            name="/cost/budgets [set]",
        )

    # ── Error / boundary cases ───────────────────────────────────────

    @task(1)
    def get_nonexistent_resource(self):
        with self.client.get("/resources/does-not-exist", name="/resources/{id} [404]", catch_response=True) as resp:
            if resp.status_code == 404:
                resp.success()   # 404 is correct here, not a failure
            else:
                resp.failure(f"Expected 404, got {resp.status_code}")

    @task(1)
    def provision_missing_tags(self):
        """Policy violation: missing required tags should return 422."""
        with self.client.post(
            "/resources",
            json={"name": "bad-resource", "type": "vm", "owner": "x@x.com", "policy_tags": {}},
            name="/resources [422 policy violation]",
            catch_response=True,
        ) as resp:
            if resp.status_code == 422:
                resp.success()
            else:
                resp.failure(f"Expected 422, got {resp.status_code}")
