"""Demo data for ephemeral deployments (e.g. Render free tier, where SQLite is wiped on restart)."""

import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.database import engine
from app.pricing import get_rate

logger = logging.getLogger(__name__)

# (name, type, owner, region, env, cost-centre, days_ago, status)
DEMO_RESOURCES = [
    ("prod-api-vm",        "vm",       "alice@example.com", "us-east-1",      "prod",    "eng-platform", 12, "active"),
    ("staging-db",         "database", "alice@example.com", "us-east-1",      "staging", "eng-platform", 9,  "active"),
    ("ml-training-db",     "database", "bob@example.com",   "eu-west-2",      "staging", "data-science", 8,  "active"),
    ("old-test-vm",        "vm",       "bob@example.com",   "us-east-1",      "dev",     "data-science", 6,  "stopped"),
    ("log-archive-bucket", "bucket",   "carol@example.com", "ap-southeast-1", "prod",    "finops",       5,  "active"),
    ("resize-function",    "function", "dave@example.com",  "us-east-1",      "dev",     "ml-infra",     3,  "active"),
    ("batch-worker-vm",    "vm",       "dave@example.com",  "eu-west-2",      "dev",     "ml-infra",     1,  "active"),
]

DEMO_BUDGETS = [
    ("eng-platform", 200, 0.80),
    ("data-science", 300, 0.75),
    ("finops",        50, 0.90),
]


def seed_demo_data() -> None:
    if os.getenv("SEED_DEMO_DATA", "").lower() not in ("1", "true", "yes"):
        return

    with engine.connect() as conn:
        if conn.execute(text("SELECT COUNT(*) FROM resources")).scalar():
            return

        now = datetime.now(timezone.utc)

        for name, rtype, owner, region, env, cc, days_ago, status in DEMO_RESOURCES:
            rid = str(uuid.uuid4())
            created = now - timedelta(days=days_ago)
            conn.execute(
                text("""
                    INSERT INTO resources
                        (id, name, type, status, owner, policy_tags, region,
                         cost_per_hr, ttl_hours, created_at, updated_at)
                    VALUES (:id, :name, :type, :status, :owner, :tags, :region,
                            :rate, NULL, :created, :updated)
                """),
                {
                    "id": rid, "name": name, "type": rtype, "status": status,
                    "owner": owner, "region": region,
                    "tags": json.dumps({"env": env, "cost-centre": cc}),
                    "rate": get_rate(rtype),
                    "created": created,
                    "updated": now - timedelta(days=2) if status == "stopped" else created,
                },
            )
            events = [("provisioned", owner, created)]
            if status == "stopped":
                events.append(("policy_updated", owner, now - timedelta(days=2)))
            for action, actor, ts in events:
                conn.execute(
                    text("""
                        INSERT INTO events (id, resource_id, action, actor, detail, occurred_at)
                        VALUES (:id, :rid, :action, :actor, :detail, :ts)
                    """),
                    {"id": str(uuid.uuid4()), "rid": rid, "action": action, "actor": actor,
                     "detail": f"status={status}" if action == "policy_updated" else None, "ts": ts},
                )

        for cc, limit, threshold in DEMO_BUDGETS:
            conn.execute(
                text("""
                    INSERT INTO budget_alerts
                        (id, cost_centre, monthly_limit, alert_threshold, created_at, updated_at)
                    VALUES (:id, :cc, :limit, :th, :now, :now)
                """),
                {"id": str(uuid.uuid4()), "cc": cc, "limit": limit, "th": threshold, "now": now},
            )

        conn.commit()
    logger.info("Seeded %d demo resources.", len(DEMO_RESOURCES))
