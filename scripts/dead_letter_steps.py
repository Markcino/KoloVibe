"""Worker for scripts/verify_dead_letter_broker.py: the production Points Celery app and worker entry point, with a
test task body on the real `kolovibe.points.event` route and the shared delivery policy (#311).

The event type chooses what the body does:
  test.ok         succeeds
  test.terminal   raises ValueError whose text holds a personal-looking value (it must never reach a record or log)
  test.transient  raises OperationalError every time (exhausts the 10 attempts)
  test.flaky      raises OperationalError on attempts 1 and 2, then succeeds

Each call appends the event id to KV_ATTEMPT_LOG, so the harness counts real deliveries. The backoff is the real
full-jitter delay (checked against its bound) scaled by KV_BACKOFF_SCALE so the run takes seconds, not 17 minutes.
"""
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "services" / "points"), str(ROOT / "services")]
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "service.settings")

from service import delivery_policy as policy  # noqa: E402
from service.celery_app import build_app  # noqa: E402

SCALE = float(os.environ.get("KV_BACKOFF_SCALE", "0.01"))
LOG = Path(os.environ["KV_ATTEMPT_LOG"])
_real_delay = policy.backoff_delay


def _scaled_delay(redelivery, rng=policy._random):
    delay = _real_delay(redelivery, rng)
    if not 0 <= delay <= policy.backoff_bound(redelivery):
        raise AssertionError("backoff outside its bound")
    with LOG.open("a") as log:
        log.write(f"backoff {redelivery} {delay:.3f}\n")
    return delay * SCALE


policy.backoff_delay = _scaled_delay
app = build_app()


# Importing service.celery_app also registers the real Points task under this name as a Celery shared task, which
# every app adopts when it is finalized unless the name is already taken. lazy=False registers the test body now, so
# it keeps the name; shared=False keeps it out of other apps.
@app.task(name="kolovibe.points.event", ignore_result=True, shared=False, lazy=False,
          base=policy.consumer_task_base("points", "kolovibe.points", sleep=lambda seconds: time.sleep(0.2)))
def receive_event(event_id, event_type, payload):
    with LOG.open("a") as log:
        log.write(f"attempt {event_id}\n")
    calls = sum(1 for line in LOG.read_text().splitlines() if line == f"attempt {event_id}")
    if event_type == "test.terminal":
        raise ValueError("person@example.test cannot be processed")
    if event_type == "test.transient" or (event_type == "test.flaky" and calls < 3):
        from django.db import OperationalError

        raise OperationalError("database unavailable at 10.0.0.5")
    return True


if app.tasks["kolovibe.points.event"].run.__module__ != __name__:
    raise RuntimeError("the test body does not own the Points route")


if __name__ == "__main__":
    from staging_runtime import roles

    roles.run_celery("dead_letter_steps:app", "kolovibe.points")
