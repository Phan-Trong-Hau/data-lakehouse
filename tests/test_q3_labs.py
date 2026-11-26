import random

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from jobs.maintenance import compact, vacuum
from labs.query.hashjoin import hash_join
from lakehouse.storage import Lake


@pytest.mark.parametrize("cap", [1, 10, 10_000])
def test_hash_join_equals_nested_loop(cap):
    rng = random.Random(cap)
    b = [(rng.choice([None, *range(20)]), f"b{i}") for i in range(150)]
    p = [(rng.choice([None, *range(25)]), f"p{i}") for i in range(200)]
    stats = {}
    got = sorted(hash_join(b, p, cap, stats=stats))
    assert got == sorted((*x, *y) for x in b for y in p if x[0] is not None and x[0] == y[0])
    assert bool(stats.get("spilled")) == (cap < 150)


def test_hot_key_is_reported_not_split():
    stats = {}
    assert len(list(hash_join([(1, i) for i in range(50)], [(1, 0)], 10, stats=stats))) == 50
    assert stats["oversized"] == 1


def test_compaction_keeps_rows_and_vacuum_has_a_floor(tmp_path):
    lake = Lake(tmp_path)
    for i in range(10):
        write_deltalake(lake.uri("t"), pa.table({"a": [i]}), mode="append")
    assert compact(lake, "t")["added"] == 1
    assert sorted(lake.read("t")["a"].to_pylist()) == list(range(10))
    with pytest.raises(ValueError):
        vacuum(lake, "t", 1, dry_run=False)
    assert vacuum(lake, "t", 168) == []
