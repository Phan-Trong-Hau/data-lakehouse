"""CRM, LMS and finance sources for one synthetic university. Same scenario, same bytes.

Answer keys go to a separate folder which must be outside the landing folder, so no pipeline
glob can pick them up. Run:
    uv run python -m generator.sources data/landing data/truth [scenario.yaml]
"""

import csv
import hashlib
import json
import random
import sys
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

from lakehouse.contracts import load

HO = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Huỳnh", "Phan", "Vũ", "Võ", "Đặng", "Bùi", "Đỗ",
      "Hồ", "Ngô", "Dương", "Lý"]
HO_W = [38, 11, 10, 7, 5, 5, 5, 4, 4, 2, 2, 2, 1, 1, 1, 1]
DEM = ["Văn", "Thị", "Minh", "Ngọc", "Đức", "Thanh", "Hữu", "Quang", "Thu", "Gia", "Bảo", "Anh"]
TEN = ["An", "Bình", "Châu", "Dũng", "Đạt", "Giang", "Hà", "Hải", "Hạnh", "Hiếu", "Hoa", "Hùng",
       "Hương", "Khánh", "Lan", "Linh", "Long", "Mai", "Nam", "Nga", "Phúc", "Phương", "Quân",
       "Sơn", "Tâm", "Thảo", "Trang", "Tuấn", "Uyên", "Việt", "Yến"]
CITIES = ["Hà Nội", "Đà Nẵng", "Huế", "Cần Thơ", "Hải Phòng", "TP Hồ Chí Minh"]
PROGRAMS = ["CNTT", "KTPM", "QTKD", "NNA", "KHDL"]
COURSES = ["AAA", "BBB", "CCC", "DDD", "EEE"]
TERMS = {"2024-1": (1, 6), "2024-2": (7, 12)}
DAILY = [1.2, 1.1, 1.1, 1.0, 0.9, 0.5, 0.6]  # Monday..Sunday


def ascii_fold(s: str) -> str:
    s = s.replace("Đ", "D").replace("đ", "d")
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


def typo(rng: random.Random, s: str) -> str:
    i = rng.randrange(len(s) - 1)
    kind = rng.randrange(3)
    if kind == 0:
        return s[:i] + s[i + 1:]
    if kind == 1:
        return s[:i] + s[i + 1] + s[i] + s[i + 2:]
    return s[:i] + rng.choice("aeiouhnt") + s[i + 1:]


def people(cfg: dict, rng: random.Random) -> list[dict]:
    out: list[dict] = []
    for i in range(cfg["persons"]):
        p = {"person_id": f"p{i:05d}",
             "name": " ".join([rng.choices(HO, HO_W)[0], rng.choice(DEM), rng.choice(TEN)]),
             "dob": date(2000, 1, 1) + timedelta(days=rng.randrange(2200)),
             "phone": "09" + "".join(rng.choice("0123456789") for _ in range(8))}
        roll = rng.random()
        if out and roll < cfg["siblings"]:
            s = rng.choice(out)
            p["name"] = " ".join([s["name"].split()[0], *p["name"].split()[1:]])
            p["phone"] = s["phone"]
            if rng.random() < 0.4:
                p["dob"] = s["dob"]
        elif out and roll < cfg["siblings"] + cfg["namesakes"]:
            p["name"] = rng.choice(out)["name"]
        p["email"] = f"{ascii_fold(p['name']).lower().replace(' ', '.')}{rng.randrange(100, 999)}"
        out.append(p)
    return out


def distort(p: dict, rng: random.Random, style: str) -> dict:
    """The same person as another system typed them."""
    name, dob, phone = p["name"], p["dob"], p["phone"]
    if style != "crm":
        r = rng.random()
        if r < 0.35:
            name = ascii_fold(name)
        elif r < 0.45:
            name = name.upper()
        elif r < 0.55:
            name = " ".join([name.split()[-1], *name.split()[:-1]])
        if rng.random() < 0.10:
            name = typo(rng, name)
        if rng.random() < 0.06 and len(name.split()) > 2:
            name = " ".join([name.split()[0], name.split()[-1]])
    if rng.random() < 0.05 and dob.day <= 12:
        dob = dob.replace(month=dob.day, day=dob.month)
    dob_text = "" if rng.random() < 0.06 else dob.isoformat()
    r = rng.random()
    if r < 0.08:
        phone = ""
    elif r < 0.16:
        phone = "09" + "".join(rng.choice("0123456789") for _ in range(8))
    elif r < 0.35:
        phone = "+84 " + phone[1:4] + " " + phone[4:]
    email = p["email"] + ("@sv.edu.vn" if style == "lms" else "@mail.example")
    return {"name": name, "dob": dob_text, "phone": phone,
            "email": "" if rng.random() < 0.08 else email}


class Writer:
    def __init__(self, root: Path):
        self.root, self.files = root, {}

    def write(self, dataset: str, name: str, rows: list[dict]) -> None:
        path = self.root / dataset / f"{name}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, list(load(dataset)["columns"]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        self.files[f"{dataset}/{name}.csv"] = {"sha256": sha, "rows": len(rows)}


def generate(landing: Path, truth_dir: Path, cfg: dict) -> dict:
    landing, truth_dir = landing.resolve(), truth_dir.resolve()
    if truth_dir.is_relative_to(landing) or landing.is_relative_to(truth_dir):
        raise ValueError("answer key and landing must be separate folders")
    rng, out, errors = random.Random(cfg["seed"]), Writer(landing), []
    persons = people(cfg, rng)
    links = _registry(cfg, rng, persons, out, errors)
    _activity(cfg, rng, links, out, errors)
    manifest = {"synthetic": True, "seed": cfg["seed"], "files": dict(sorted(out.files.items()))}
    (landing / "manifest.json").write_text(json.dumps(manifest, indent=1))
    truth_dir.mkdir(parents=True, exist_ok=True)
    (truth_dir / "identity.json").write_text(json.dumps(links, indent=0, sort_keys=True))
    (truth_dir / "errors.json").write_text(json.dumps(errors, indent=0))
    return manifest


def _registry(cfg, rng, persons, out, errors) -> list[dict]:
    """Slow-moving records. Returns person -> source refs (the linkage answer key)."""
    year = cfg["year"]
    links, crm, acc, fin_acc, pay = [], {"h1": [], "h2": []}, [], [], []
    enr, sub = {"h1": [], "h2": []}, []
    for n, p in enumerate(persons):
        link = {"person_id": p["person_id"], "crm": None, "lms": None, "finance": None}
        if rng.random() < cfg["presence"]["crm"]:
            link["crm"] = f"C{rng.randrange(16**8):08x}"
            _crm(cfg, rng, p, link["crm"], crm, errors, year)
        if rng.random() < cfg["presence"]["lms"]:
            link["lms"] = f"s{n:05d}"
            d = distort(p, rng, "lms")
            acc.append({"lms_ref": link["lms"], "full_name": d["name"], "email": d["email"],
                        "dob": d["dob"], "updated_at": f"{year}-01-02T08:00:00"})
            _study(rng, link["lms"], enr, sub, year)
        if rng.random() < cfg["presence"]["finance"]:
            link["finance"] = f"F{rng.randrange(16**8):08x}"
            d = distort(p, rng, "finance")
            fin_acc.append({"payer_ref": link["finance"], "full_name": d["name"], "dob": d["dob"],
                            "phone": d["phone"], "updated_at": f"{year}-01-03T08:00:00"})
            for term, (m, _) in TERMS.items():
                if rng.random() < 0.9:
                    pay.append({"payment_id": f"pay{len(pay):06d}", "payer_ref": link["finance"],
                                "term": term, "amount": rng.randrange(80, 250) * 100_000,
                                "paid_at": datetime(year, m, rng.randrange(1, 28),
                                                    rng.randrange(7, 20)).isoformat()})
        links.append(link)
    for rows in (*crm.values(), acc, fin_acc, pay, sub, *enr.values()):
        rng.shuffle(rows)
    for half, rows in crm.items():
        out.write("crm.student", half, rows)
    for half, rows in enr.items():
        out.write("lms.enrollment", half, rows)
    out.write("lms.account", "full", acc)
    out.write("finance.account", "full", fin_acc)
    out.write("finance.payment", "full", pay)
    out.write("lms.assessment", "full", sub)
    return links


def _crm(cfg, rng, p, ref, crm, errors, year) -> None:
    d = distort(p, rng, "crm")
    row = {"student_id": ref, "full_name": p["name"], "dob": d["dob"], "phone": d["phone"],
           "email": d["email"], "city": rng.choice(CITIES), "program": rng.choice(PROGRAMS),
           "status": "active", "effective_at": f"{year}-01-01T00:00:00", "change_seq": 1}
    crm["h1"].append(dict(row))
    if rng.random() >= cfg["crm_changes"]:
        return
    for seq in range(2, 2 + rng.randrange(1, 4)):
        row = {**row, "change_seq": seq}
        field = rng.choice(["city", "program", "status"])
        row[field] = rng.choice({"city": CITIES, "program": PROGRAMS,
                                 "status": ["active", "leave", "withdrawn"]}[field])
        when = datetime(year, 1, 5) + timedelta(days=rng.randrange(350), hours=rng.randrange(24))
        row["effective_at"] = when.isoformat()
        late = when.month <= 6 and rng.random() < cfg["crm_late"]
        if late:
            errors.append({"dataset": "crm.student", "key": f"{ref}/{seq}", "error": "late"})
        crm["h2" if late or when.month > 6 else "h1"].append(dict(row))


def _study(rng, ref, enr, sub, year) -> None:
    for term, (m0, _) in TERMS.items():
        for course in rng.sample(COURSES, rng.randrange(1, 4)):
            eid = f"{ref}-{course}-{term}"
            start = datetime(year, m0, 3)
            base = {"enrollment_id": eid, "student_ref": ref, "course": course, "term": term}
            half = "h1" if m0 == 1 else "h2"
            enr[half].append({**base, "status": "enrolled", "effective_at": start.isoformat(),
                              "change_seq": 1})
            gone = rng.random() < 0.15
            end = start + timedelta(days=rng.randrange(20, 120) if gone else 150)
            enr[half].append({**base, "status": "withdrawn" if gone else "completed",
                              "effective_at": end.isoformat(), "change_seq": 2})
            for k in range(1, 4):
                at = start + timedelta(days=40 * k, hours=rng.randrange(24))
                if at < end:
                    score = round(min(100, max(0, rng.gauss(68, 15))), 1)
                    sub.append({"submission_id": f"{eid}-{k}", "student_ref": ref,
                                "course": course, "assessment": f"TMA{k}",
                                "submitted_at": at.isoformat(), "score": score})


def _activity(cfg, rng, links, out, errors) -> None:
    refs = [x["lms"] for x in links if x["lms"]]
    weights = [rng.paretovariate(1.5) for _ in refs]  # few heavy users
    chance = cfg["activity_errors"]
    kinds, day0, n = list(chance), date(cfg["year"], 1, 1), 0
    held: dict[int, list[dict]] = {}
    days = (date(cfg["year"] + 1, 1, 1) - day0).days
    for i in range(days):
        day = day0 + timedelta(days=i)
        scale = DAILY[day.weekday()] * (0.35 if day.month in (6, 12) else 1.0)
        count = max(1, round(cfg["activity_per_day"] * scale * rng.gauss(1, 0.06)))
        mult = 1.0
        if rng.random() < cfg["bad_day"]["probability"]:
            mult = cfg["bad_day"]["multiplier"]
        rows = held.pop(i, [])
        for _ in range(count):
            row = {"event_id": f"e{n:08d}", "student_ref": rng.choices(refs, weights)[0],
                   "course": rng.choice(COURSES),
                   "occurred_at": (datetime.combine(day, datetime.min.time())
                                   + timedelta(seconds=rng.randrange(86400))).isoformat(),
                   "duration_s": rng.randrange(1, 7200)}
            n += 1
            r, kind = rng.random(), ""
            for k in kinds:
                r -= chance[k] * mult
                if r < 0:
                    kind = k
                    break
            if kind == "missing_student":
                row["student_ref"] = ""
            elif kind == "bad_duration":
                row["duration_s"] = rng.choice([-5, 999999, "nan", "3,5"])
            elif kind == "bad_time":
                row["occurred_at"] = rng.choice(["not-a-time", "2024-13-01", "0"])
            elif kind == "messy_code":
                row["course"] = f" {row['course'].lower()} "
            elif kind == "unknown_course":
                row["course"] = "ZZZ"
            if kind:
                errors.append({"dataset": "lms.activity", "key": row["event_id"], "error": kind,
                               "file": day.isoformat()})
            if kind == "duplicate":
                rows.append(dict(row))
            later = i + rng.randrange(1, 6)
            if kind == "late" and later < days:
                held.setdefault(later, []).append(row)
                continue
            rows.append(row)
        rng.shuffle(rows)
        out.write("lms.activity", day.isoformat(), rows)


if __name__ == "__main__":
    scenario = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(__file__).parent / "scenario.yaml"
    m = generate(Path(sys.argv[1]), Path(sys.argv[2]), yaml.safe_load(scenario.read_text()))
    print(len(m["files"]), "files", sum(f["rows"] for f in m["files"].values()), "rows")
