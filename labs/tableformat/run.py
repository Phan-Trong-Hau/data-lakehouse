"""Delta (delta-rs) against Iceberg (pyiceberg), 8 trials on the same rows. Local disk, no JVM.

Run: uv run python -m labs.tableformat.run
Numbers compare these two Python libraries on this machine, not the formats in Spark or Trino.
"""

import shutil
import statistics
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
from deltalake import DeltaTable, write_deltalake
from pyiceberg.catalog.sql import SqlCatalog
from pyiceberg.exceptions import CommitFailedException
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.transforms import IdentityTransform
from pyiceberg.types import LongType, NestedField, StringType

OUT = Path(__file__).resolve().parents[2] / "data/labs/tableformat"
N = 200_000


def data(lo=0, n=N, tag="a"):
    i = pa.array(range(lo, lo + n), pa.int64())
    return pa.table({"id": i, "day": pa.array([f"d{x % 30:02}" for x in range(lo, lo + n)]),
                     "v": pa.array([x * 7 % 1000 for x in range(lo, lo + n)], pa.int64()),
                     "tag": pa.array([tag] * n)})


def timed(f):
    t = time.perf_counter()
    r = f()
    return (time.perf_counter() - t) * 1000, r


def med(f, n=5):
    return statistics.median(timed(lambda i=i: f(i))[0] for i in range(n))


def size(p: Path, *suffix):
    fs = [f for f in p.rglob("*") if f.is_file() and f.suffix in suffix]
    return len(fs), sum(f.stat().st_size for f in fs)


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    d = str(OUT / "delta")
    cat = SqlCatalog("c", uri=f"sqlite:///{OUT}/cat.db", warehouse=f"file://{OUT}/ice")
    cat.create_namespace("n")
    R = []

    def row(name, a, b, note=""):
        R.append(f"| {len(R) + 1} | {name} | {a} | {b} | {note} |")

    def ice_new(name, spec=None):
        kw = {"partition_spec": spec} if spec else {}
        sch = Schema(NestedField(1, "id", LongType()), NestedField(2, "day", StringType()),
                     NestedField(3, "v", LongType()), NestedField(4, "tag", StringType()))
        return cat.create_table(f"n.{name}", schema=sch, **kw)

    # 1 bulk append
    t0 = data()
    a = med(lambda i: write_deltalake(f"{d}{i}", t0))
    ice = [ice_new(f"t{i}") for i in range(5)]
    b = med(lambda i: ice[i].append(t0))
    row("Ghi 200k dòng, p50/5 (ms)", f"{a:.0f}", f"{b:.0f}")
    # 2 many small commits, then metadata size and planning time
    write_deltalake(d, data(0, 10))
    it = ice_new("small")
    it.append(data(0, 10))
    ta = timed(lambda: [write_deltalake(d, data(i, 10), mode="append") for i in range(200)])[0]
    tb = timed(lambda: [it.append(data(i, 10)) for i in range(200)])[0]
    ma = size(Path(d) / "_delta_log", ".json", ".parquet", "")
    mb = size(OUT / "ice/n/small/metadata", ".json", ".avro")
    row("200 commit nhỏ: ms/commit", f"{ta / 200:.1f}", f"{tb / 200:.1f}")
    row("Metadata sau 200 commit (file, KB)", f"{ma[0]}, {ma[1] // 1024}",
        f"{mb[0]}, {mb[1] // 1024}", "Iceberg chưa bật xoá metadata cũ, chưa expire snapshot")
    a = med(lambda i: DeltaTable(d).to_pyarrow_table())
    b = med(lambda i: cat.load_table("n.small").scan().to_arrow())
    row("Đọc bảng 201 file nhỏ (ms)", f"{a:.0f}", f"{b:.0f}")
    # 3 merge
    src = data(N // 2, 2000, "m").append_column("x", pa.nulls(2000)).drop(["x"])

    def dmerge(i):
        (DeltaTable(f"{d}{i}").merge(src, "t.id = s.id", source_alias="s", target_alias="t")
         .when_matched_update_all().when_not_matched_insert_all().execute())

    a = med(dmerge, 3)
    b = med(lambda i: cat.load_table(f"n.t{i}").upsert(src, join_cols=["id"]), 3)
    okd = DeltaTable(f"{d}0").to_pyarrow_table()
    oki = cat.load_table("n.t0").scan().to_arrow()
    same = okd.sort_by("id").equals(oki.select(okd.schema.names).cast(okd.schema).sort_by("id"))
    row("MERGE 2.000 dòng vào 200k (ms, p50/3)", f"{a:.0f}", f"{b:.0f}",
        f"kết quả hai bên giống nhau: {same}")
    # 4 schema evolution
    extra = data(N, 10).append_column("new_col", pa.array(["z"] * 10))
    write_deltalake(f"{d}0", extra, mode="append", schema_mode="merge")
    t = cat.load_table("n.t0")
    with t.update_schema() as u:
        u.add_column("new_col", StringType())
    t.append(extra)
    with t.update_schema() as u:
        u.rename_column("v", "value")
    renamed = cat.load_table("n.t0").scan(limit=5).to_arrow().num_rows == 5
    row("Đổi schema", "thêm cột: được; đổi tên: cần column mapping, delta-rs ghi chưa thử được",
        f"thêm cột: được; đổi tên không ghi lại file: {renamed}")
    # 5 time travel
    nd = DeltaTable(f"{d}0", version=0).to_pyarrow_table().num_rows
    t = cat.load_table("n.t0")
    ni = t.scan(snapshot_id=t.history()[0].snapshot_id).to_arrow().num_rows
    row("Đọc phiên bản đầu", f"{nd} dòng", f"{ni} dòng")
    # 6 two writers from the same snapshot
    x, y = DeltaTable(f"{d}1"), DeltaTable(f"{d}1")
    before = x.to_pyarrow_table().num_rows
    write_deltalake(x, data(N * 2, 5), mode="append")
    write_deltalake(y, data(N * 3, 5), mode="append")
    da = DeltaTable(f"{d}1").to_pyarrow_table().num_rows - before
    x, y = DeltaTable(f"{d}1"), DeltaTable(f"{d}1")
    x.delete("id < 10")
    try:
        y.delete("id < 10")
        dd = "chấp nhận"
    except Exception as e:  # noqa: BLE001
        dd = f"từ chối ({type(e).__name__})"
    x, y = cat.load_table("n.t1"), cat.load_table("n.t1")
    x.append(data(N * 2, 5))
    try:
        y.append(data(N * 3, 5))
        ia = "cả hai vào"
    except CommitFailedException:
        ia = "lần hai bị từ chối (CommitFailedException), phải nạp lại và thử lại"
    row("Hai writer cùng snapshot", f"append: +{da} dòng (cả hai vào); delete: {dd}",
        f"append: {ia}")
    # 7 change feed
    f = OUT / "cdf"
    write_deltalake(str(f), data(0, 100), configuration={"delta.enableChangeDataFeed": "true"})
    DeltaTable(str(f)).update(updates={"tag": "'u'"}, predicate="id < 5")
    cdf = pa.table(DeltaTable(str(f)).load_cdf(starting_version=1).read_all())
    kinds = pc.value_counts(cdf["_change_type"].combine_chunks()).to_pylist()
    kinds = {k["values"]: k["counts"] for k in kinds}
    row("CDC từ bảng", f"CDF: {kinds}", "pyiceberg không có đọc changelog theo dòng")
    # 8 maintenance
    a, m = timed(lambda: DeltaTable(d).optimize.compact())
    has = hasattr(cat.load_table("n.small"), "optimize") or hasattr(
        cat.load_table("n.small").maintenance, "compact")
    row("Gộp file nhỏ", f"{m['numFilesRemoved']} -> {m['numFilesAdded']} file, {a:.0f} ms",
        f"pyiceberg có lệnh compact: {has}")
    # 9 partition evolution, hidden partitioning
    spec = PartitionSpec(PartitionField(2, 1000, IdentityTransform(), "day"))
    t = ice_new("part", spec)
    t.append(data(0, 300))
    with t.update_spec() as u:
        u.remove_field("day")
    t.append(data(300, 300))
    n = cat.load_table("n.part").scan(row_filter="day == 'd03'").to_arrow().num_rows
    row("Đổi phân vùng", "phải ghi lại bảng", f"không ghi lại; lọc đúng {n}/20 dòng")
    import duckdb

    con = duckdb.connect()
    eng = {}
    for ext, sql in (("delta", f"SELECT count(*) FROM delta_scan('{d}0')"),
                     ("iceberg", f"SELECT count(*) FROM iceberg_scan('{t.metadata_location}')")):
        try:
            con.execute(f"INSTALL {ext}")
            con.execute(f"LOAD {ext}")
            eng[ext] = f"{con.execute(sql).fetchone()[0]} dòng"
        except duckdb.Error as e:
            eng[ext] = f"lỗi {type(e).__name__}"
    row("DuckDB extension đọc trực tiếp", eng["delta"], eng["iceberg"])
    head = "| # | Thử nghiệm | Delta (delta-rs) | Iceberg (pyiceberg) | Ghi chú |\n|--:|---|---|---|---|"
    text = head + "\n" + "\n".join(R) + "\n"
    (Path(__file__).parent / "results.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
