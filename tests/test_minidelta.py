import multiprocessing as mp
import os
import signal

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from labs.minidelta.table import Conflict, LocalLog, MiniTable

ctx = mp.get_context("spawn")  # fork is unsafe with engine threads


def rows(tag, n=10):
    return pa.table({"tag": [tag] * n, "part": list(range(n))})


def test_snapshot_and_time_travel(tmp_path):
    t = MiniTable(tmp_path)
    assert t.read() is None
    t.append(rows("a"))
    t.append(rows("b"))
    t.overwrite(rows("c"))
    assert set(t.read()["tag"].to_pylist()) == {"c"}
    assert set(t.read(1)["tag"].to_pylist()) == {"a", "b"}


def test_second_overwrite_from_same_snapshot_conflicts(tmp_path):
    t = MiniTable(tmp_path)
    t.append(rows("a"))
    rival = MiniTable(tmp_path)

    def sneak(point):
        if point == "after_data":
            rival.append(rows("b"))

    with pytest.raises(Conflict):
        MiniTable(tmp_path, sneak).overwrite(rows("c"))
    assert set(t.read()["tag"].to_pylist()) == {"a", "b"}  # the append was not lost


def test_put_if_absent_never_overwrites(tmp_path):
    log = LocalLog(tmp_path)
    assert log.put_if_absent(0, [{"op": "add", "path": "x"}])
    assert not log.put_if_absent(0, [{"op": "add", "path": "y"}])
    assert log.read(0)[0]["path"] == "x"


def _die_at(root, point):
    def die(p):
        if p == point:
            os.kill(os.getpid(), signal.SIGKILL)

    MiniTable(root, die).append(rows("new"))


@pytest.mark.parametrize("point,durable", [
    ("before_data", False), ("after_data", False), ("before_commit", False),
    ("after_commit", True)])
def test_sigkill_at_each_point(tmp_path, point, durable):
    MiniTable(tmp_path).append(rows("old"))

    p = ctx.Process(target=_die_at, args=(tmp_path, point))
    p.start()
    p.join()
    assert p.exitcode == -signal.SIGKILL
    t = MiniTable(tmp_path)
    assert set(t.read()["tag"].to_pylist()) == ({"old", "new"} if durable else {"old"})
    assert len(t.orphans()) == (1 if point in ("after_data", "before_commit") else 0)
    t.append(rows("after"))  # the table still accepts writes
    assert "after" in t.read()["tag"].to_pylist()


def _writer(root, w, n):
    t = MiniTable(root)
    for i in range(n):
        t.append(rows(f"{w}-{i}"))


def test_1000_interleaved_commits_show_no_partial_batch(tmp_path):
    ps = [ctx.Process(target=_writer, args=(tmp_path, w, 250)) for w in range(4)]
    for p in ps:
        p.start()
    t, reads, last = MiniTable(tmp_path), 0, -1
    while any(p.is_alive() for p in ps):
        v, live = t.snapshot()
        assert v >= last  # monotonic
        last, reads = v, reads + 1
        assert len(live) == v + 1
        for path in list(live)[-3:]:  # the newest files are complete and readable
            assert pq.read_table(tmp_path / path).num_rows == 10
    assert all(p.exitcode == 0 for p in ps)
    final = t.read()
    assert final.num_rows == 10_000 and reads > 0
    assert len(set(final["tag"].to_pylist())) == 1000


@pytest.mark.integration
@pytest.mark.skipif(not os.environ.get("LAKE_S3_ENDPOINT"), reason="needs `make up`")
def test_s3_put_if_none_match_has_exactly_one_winner():
    """What replaces link() on an object store: 16 writers, one key."""
    import urllib.error
    import urllib.request
    import uuid
    from concurrent.futures import ThreadPoolExecutor

    from minio import Minio

    c = Minio(endpoint=os.environ["LAKE_S3_ENDPOINT"].split("://")[1], secure=False,
              access_key=os.environ["LAKE_S3_KEY"], secret_key=os.environ["LAKE_S3_SECRET"])
    key = f"test/{uuid.uuid4().hex}/0.json"
    url = c.presigned_put_object("lake", key)

    def put(i):
        req = urllib.request.Request(url, data=str(i).encode(), method="PUT",
                                     headers={"If-None-Match": "*"})
        try:
            return urllib.request.urlopen(req, timeout=20).status
        except urllib.error.HTTPError as e:
            return e.code

    with ThreadPoolExecutor(16) as pool:
        codes = list(pool.map(put, range(16)))
    assert codes.count(200) == 1
    assert set(codes) <= {200, 409, 412}  # 409: lost while another upload was in flight
    assert c.get_object("lake", key).read() == str(codes.index(200)).encode()
