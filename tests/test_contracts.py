import copy
from datetime import date

import pytest
import yaml

from lakehouse.contracts import ROOT, ContractError, blocked, ci, diff, load_all, validate

BASE = validate(yaml.safe_load("""
dataset: lms.x
version: 3
owner: lms-team
grain: [id]
freshness: {expected: PT1H, breach: PT3H}
compatibility: backward
columns:
  id: {type: string, required: true, unique: true}
  who: {type: string, required: true, classification: personal}
  n: {type: int, min: 0, max: 10}
  secs: {type: double, unit: second, meaning: total_time}
  at: {type: timestamp, timezone: UTC}
  kind: {type: string, enum: [a, b], description: old}
"""))


def col(name, **kw):
    def f(d):
        for k, v in kw.items():
            if v is None:
                d["columns"][name].pop(k, None)
            else:
                d["columns"][name][k] = v
    return f


def top(**kw):
    return lambda d: d.update(kw)


def rename(d):
    d["columns"]["identifier"] = d["columns"].pop("kind")


CASES = {
    "nothing": (lambda d: None, None),
    "add optional": (lambda d: d["columns"].update(z={"type": "string"}), "compatible"),
    "add required": (lambda d: d["columns"].update(z={"type": "string", "required": True}),
                     "breaking"),
    "drop column": (lambda d: d["columns"].pop("kind"), "breaking"),
    "rename column": (rename, "breaking"),
    "int to bigint": (col("n", type="bigint"), "review"),
    "int to double": (col("n", type="double"), "review"),
    "int to string": (col("n", type="string"), "breaking"),
    "double to int": (col("secs", type="int"), "breaking"),
    "timestamp to date": (col("at", type="date"), "breaking"),
    "optional to required": (col("n", required=True), "breaking"),
    "required to optional": (col("who", required=None), "review"),
    "drop unique": (col("id", unique=None), "breaking"),
    "add unique": (col("who", unique=True), "review"),
    "second to minute": (col("secs", unit="minute"), "breaking"),
    "remove unit": (col("secs", unit=None), "breaking"),
    "declare unit": (col("n", unit="count"), "review"),
    "meaning changed, type same": (col("secs", meaning="active_time"), "breaking"),
    "timezone changed": (col("at", timezone="Asia/Ho_Chi_Minh"), "breaking"),
    "tighter max": (col("n", max=5), "review"),
    "looser max": (col("n", max=99), "review"),
    "enum gains value": (col("kind", enum=["a", "b", "c"]), "review"),
    "enum loses value": (col("kind", enum=["a"]), "review"),
    "personal dropped": (col("who", classification=None), "breaking"),
    "personal added": (col("kind", classification="personal"), "review"),
    "grain changed": (top(grain=["id", "who"]), "breaking"),
    "freshness changed": (top(freshness={"expected": "P1D"}), "review"),
    "owner changed": (top(owner="other"), "compatible"),
    "description changed": (col("kind", description="new"), "compatible"),
    "column order": (lambda d: d.update(columns=dict(reversed(d["columns"].items()))), None),
}
RANK = {None: -1, "compatible": 0, "review": 1, "breaking": 2}


@pytest.mark.parametrize("name", CASES)
def test_30_changes(name):
    edit, want = CASES[name]
    new = copy.deepcopy(BASE)
    edit(new)
    new["version"] = 4
    got = max((c.level for c in diff(BASE, new)), key=RANK.get, default=None)
    assert got == want, diff(BASE, new)


def test_there_are_30():
    assert len(CASES) == 30


def test_version_must_rise_and_never_fall():
    new = copy.deepcopy(BASE)
    col("n", max=5)(new)
    assert "version not bumped" in {c.change for c in diff(BASE, new)}
    new["version"] = 2
    assert "version decreased" in {c.change for c in diff(BASE, new)}


@pytest.mark.parametrize("edit", [
    lambda d: d["columns"]["n"].update(maximum=3), lambda d: d.update(colums={}),
    lambda d: d["columns"]["n"].update(type="number"), lambda d: d.update(grain=["nope"]),
    lambda d: d.update(version="4"), lambda d: d.pop("owner")])
def test_misspelled_contract_is_refused(edit):
    d = copy.deepcopy(BASE)
    edit(d)
    with pytest.raises(ContractError):
        validate(d)


def test_exception_needs_reason_owner_and_date():
    new = copy.deepcopy(BASE)
    col("secs", unit="minute")(new)
    new["version"] = 4
    ch, today = diff(BASE, new), date(2026, 1, 10)
    e = {"dataset": "lms.x", "change": "secs: unit changed", "reason": "r", "approved_by": "a",
         "expires": "2026-01-10"}
    assert len(blocked(ch, [], today)) == 1
    assert blocked(ch, [e], today) == []
    assert blocked(ch, [e], date(2026, 1, 11))
    for k in ("reason", "approved_by"):
        assert blocked(ch, [{**e, k: ""}], today)


def test_ci_blocks_and_passes(tmp_path, capsys):
    import shutil

    new = tmp_path / "c"
    shutil.copytree(ROOT, new)
    assert ci(ROOT, new, date(2026, 1, 1)) == 0
    p = new / "lms.activity.yaml"
    p.write_text(p.read_text().replace("unit: second", "unit: minute"))
    assert ci(ROOT, new, date(2026, 1, 1)) == 1
    p.unlink()
    assert ci(ROOT, new, date(2026, 1, 1)) == 1
    assert "BLOCK breaking   lms.activity dataset removed" in capsys.readouterr().out


def test_repo_contracts_load_and_mark_personal_columns():
    for doc in load_all().values():
        for c in ("full_name", "email", "phone", "dob", "student_ref"):
            if c in doc["columns"]:
                assert doc["columns"][c]["classification"] == "personal"
