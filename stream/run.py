"""Consume from Kafka into Delta.  uv run python -m stream.run <lake root> <topic> [idle seconds]

Seeks to the position stored in the table, never to the broker's. Stops after being idle.
"""

import os
import sys
import time
from pathlib import Path

from confluent_kafka import Consumer, TopicPartition

from lakehouse.storage import Lake
from stream.consumer import Message, Sink

TABLE = "stream/student"


def main(root: str, topic: str, idle_s: float) -> None:
    sink = Sink(Lake(root), TABLE, topic)
    c = Consumer({"bootstrap.servers": os.environ["KAFKA"], "group.id": "lake-student",
                  "enable.auto.commit": False, "auto.offset.reset": "earliest"})
    parts = c.list_topics(topic, timeout=20).topics[topic].partitions
    c.assign([TopicPartition(topic, p, sink.position(p)) for p in parts])
    last = time.monotonic()
    print("ready", flush=True)
    while time.monotonic() - last < idle_s:
        got = [m for m in c.consume(50, timeout=0.3) if not m.error()]
        if not got:
            continue
        last = time.monotonic()
        sink.apply([Message(m.topic(), m.partition(), m.offset(),
                            m.key().decode() if m.key() else None,
                            m.value().decode() if m.value() is not None else None)
                    for m in got])
        c.commit(offsets=[TopicPartition(topic, p, sink.position(p))
                          for p in {m.partition() for m in got}], asynchronous=False)
    c.close()


if __name__ == "__main__":
    main(str(Path(sys.argv[1])) if "://" not in sys.argv[1] else sys.argv[1], sys.argv[2],
         float(sys.argv[3]) if len(sys.argv) > 3 else 5)
