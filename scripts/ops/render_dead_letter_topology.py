"""Render the RabbitMQ dead-letter topology for the consumer queues (#311) as a definitions fragment.

The fragment holds only queues and bindings: no user, password or permission. Each dead-letter queue is bound to the
consumer's own existing exchange under `<queue>.deadletter`, so no account needs a new grant, and no service account
can read it (the read grants match only each service's own work queue). Retention is the approved 14 days
(DEC-P2-08/DEC-P2-21). The queue length bound is an owner decision, so it has no default:

    python scripts/ops/render_dead_letter_topology.py --max-length <N> [--queue kolovibe.points ...] > fragment.json

The proposed notification queue can be included with `--queue kolovibe.identity.notify` once its exchange exists.
Importing it into a broker is an operator change that needs the owner's approved broker plan.
"""
import argparse
import json
import re
import sys

RETENTION_DAYS = 14
CONSUMER_QUEUES = ("kolovibe.points", "kolovibe.engagement", "kolovibe.identity", "kolovibe.creators",
                   "kolovibe.moderation", "kolovibe.business", "kolovibe.content.media", "kolovibe.events")
VHOST = "/kolovibe"
NAME = re.compile(r"kolovibe(\.[a-z]+){1,2}")


def topology(max_length, queues=CONSUMER_QUEUES, vhost=VHOST):
    if not isinstance(max_length, int) or not 1 <= max_length <= 1_000_000:
        raise ValueError("max length must be an integer between 1 and 1,000,000")
    result = {"queues": [], "bindings": []}
    for queue in queues:
        if not NAME.fullmatch(queue):
            raise ValueError("unexpected queue name")
        dead_letter = queue + ".deadletter"
        result["queues"].append({
            "name": dead_letter, "vhost": vhost, "durable": True, "auto_delete": False,
            "arguments": {"x-queue-type": "classic", "x-message-ttl": RETENTION_DAYS * 24 * 3600 * 1000,
                          "x-max-length": max_length, "x-overflow": "reject-publish"}})
        result["bindings"].append({"source": queue, "vhost": vhost, "destination": dead_letter,
                                   "destination_type": "queue", "routing_key": dead_letter, "arguments": {}})
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--max-length", type=int, required=True)
    parser.add_argument("--queue", action="append")
    args = parser.parse_args(argv)
    json.dump(topology(args.max_length, tuple(args.queue or CONSUMER_QUEUES)), sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
