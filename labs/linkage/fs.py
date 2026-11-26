"""Hand-written Fellegi-Sunter record linkage: normalise, block, m/u by EM, weights, clusters."""

import math
import re
import unicodedata
from collections import defaultdict

import duckdb
import numpy as np
import pyarrow as pa

FIELDS = ("name", "dob", "phone", "email")


def fold(s: str | None) -> str:
    s = (s or "").lower().replace("đ", "d")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z ]+", " ", s).split())


def normalise(r: dict) -> dict:
    """r: {system, ref, full_name, dob, phone, email}. Word order is dropped on purpose."""
    tokens = fold(r.get("full_name")).split()
    digits = re.sub(r"\D", "", r.get("phone") or "")
    email = (r.get("email") or "").split("@")[0].lower()
    dob = str(r.get("dob") or "")
    return {"system": r["system"], "ref": r["ref"], "name": " ".join(sorted(tokens)) or None,
            "dob": dob or None, "phone": digits[-9:] if len(digits) >= 9 else None,
            "email": email or None}


# Each rule proposes pairs that agree on its key. Missing keys never match.
BLOCKS = {
    "email": "a.email = b.email",
    "phone": "a.phone = b.phone",
    "dob": "a.dob = b.dob",
    "name": "a.name = b.name",
    "dob_swapped": "a.dob = b.swapped",
    "name_dob_year": "left(a.name, 4) = left(b.name, 4) AND left(a.dob, 4) = left(b.dob, 4)",
}

LEVELS = """
CASE WHEN a.name IS NULL OR b.name IS NULL THEN 0 WHEN a.name = b.name THEN 3
     WHEN jaro_winkler_similarity(a.name, b.name) >= 0.92
       OR len(list_intersect(string_split(a.name,' '), string_split(b.name,' '))) >= 2 THEN 2
     ELSE 1 END AS l_name,
CASE WHEN a.dob IS NULL OR b.dob IS NULL THEN 0 WHEN a.dob = b.dob THEN 3
     WHEN a.dob = b.swapped THEN 2 ELSE 1 END AS l_dob,
CASE WHEN a.phone IS NULL OR b.phone IS NULL THEN 0 WHEN a.phone = b.phone THEN 2
     ELSE 1 END AS l_phone,
CASE WHEN a.email IS NULL OR b.email IS NULL THEN 0 WHEN a.email = b.email THEN 2
     ELSE 1 END AS l_email"""
N_LEVELS = {"name": 4, "dob": 4, "phone": 3, "email": 3}  # level 0 is missing: no evidence


class Linker:
    def __init__(self, records: list[dict]):
        rows = [normalise(r) for r in records]
        self.records = rows
        t = pa.table({k: pa.array([r[k] for r in rows], pa.string())
                      for k in ("system", "ref", *FIELDS)})
        self.con = duckdb.connect(config={"memory_limit": "512MB", "threads": 2})
        self.con.register("_t", t)
        self.con.execute(
            "CREATE TABLE rec AS SELECT row_number() OVER (ORDER BY system, ref) - 1 AS id, *,"
            " left(dob, 5) || right(dob, 2) || '-' || substr(dob, 6, 2) AS swapped FROM _t")
        self.ids = self.con.execute(
            "SELECT system, ref FROM rec ORDER BY id").fetchall()

    def pairs(self, rules: dict[str, str] = BLOCKS) -> np.ndarray:
        """Cross-system candidates as (a, b, level per field). One block rule at a time so that
        each stays an equi-join; UNION drops repeats."""
        sql = " UNION ".join(
            f"SELECT a.id, b.id, {LEVELS} FROM rec a JOIN rec b ON {on}"
            " WHERE a.id < b.id AND a.system <> b.system" for on in rules.values())
        rows = self.con.execute(f"SELECT * FROM ({sql}) ORDER BY 1, 2").fetchall()
        return np.array(rows, dtype=np.int64).reshape(-1, 6)

    def random_pairs(self, n: int = 200_000) -> np.ndarray:
        rows = self.con.execute(
            f"SELECT a.id, b.id, {LEVELS} FROM rec a JOIN rec b ON a.system < b.system"
            " WHERE hash(a.id * 1000003 + b.id) % 1000000 <"
            " 1000000.0 * ? / (SELECT count(*) * count(*) / 3 FROM rec)", [n]).fetchall()
        return np.array(rows, dtype=np.int64).reshape(-1, 6)

    def fit(self, iterations: int = 50) -> None:
        """u from random pairs (almost all non-matches); m by EM over candidates."""
        g, rnd = self.pairs()[:, 2:], self.random_pairs()[:, 2:]
        self.u = [self._dist(rnd[:, k], np.ones(len(rnd)), n)
                  for k, n in enumerate(N_LEVELS.values())]
        self.m = [np.array([0] + [0.05 / (n - 2)] * (n - 2) + [0.95])
                  for n in N_LEVELS.values()]
        # u restricted to candidates would be biased by blocking, so it stays fixed here
        prior = 0.1
        for _ in range(iterations):
            w = self._logratio(g) + math.log(prior / (1 - prior))
            post = 1 / (1 + np.exp(-np.clip(w, -60, 60)))
            prior = float(np.clip(post.mean(), 1e-6, 0.999))
            self.m = [self._dist(g[:, k], post, n) for k, n in enumerate(N_LEVELS.values())]

    @staticmethod
    def _dist(levels: np.ndarray, weight: np.ndarray, n: int) -> np.ndarray:
        """Distribution over levels 1..n-1 given not missing; smoothed."""
        c = np.array([weight[levels == i].sum() for i in range(n)]) + 1e-2
        c[0] = 0
        return c / c.sum()

    def _logratio(self, g: np.ndarray) -> np.ndarray:
        w = np.zeros(len(g))
        for k, (m, u) in enumerate(zip(self.m, self.u)):
            lr = np.zeros(len(m))
            lr[1:] = np.log(np.maximum(m[1:], 1e-9) / np.maximum(u[1:], 1e-9))
            w += lr[g[:, k]]
        return w

    def score(self) -> list[tuple[int, int, float]]:
        p = self.pairs()
        w = self._logratio(p[:, 2:]) / math.log(2)
        return [(int(a), int(b), float(x)) for (a, b), x in zip(p[:, :2], w)]


def cluster(ids: list[tuple[str, str]], scored: list[tuple[int, int, float]], threshold: float
            ) -> dict[int, int]:
    """Strongest edge first; refuse an edge that would put two records of one system together."""
    parent = list(range(len(ids)))
    systems = [{s} for s, _ in ids]

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b, w in sorted(scored, key=lambda e: (-e[2], e[0], e[1])):
        if w < threshold:
            break
        a, b = find(a), find(b)
        if a != b and not systems[a] & systems[b]:
            parent[max(a, b)] = min(a, b)
            systems[min(a, b)] |= systems[max(a, b)]
    return {i: find(i) for i in range(len(ids))}


def evaluate(ids, truth: dict[tuple[str, str], str], clusters: dict[int, int],
             candidates: set[tuple[int, int]]) -> dict:
    """Pair precision/recall over ALL true pairs, so pairs lost in blocking still count as missed.
    Blocking recall is separate. B-cubed is averaged over records."""
    who = [truth[i] for i in ids]
    true = _pairs_of(who)
    found = _pairs_of([clusters[i] for i in range(len(ids))])
    tp = len(true & found)
    by_c, by_p = defaultdict(set), defaultdict(set)
    for i, p in enumerate(who):
        by_c[clusters[i]].add(i)
        by_p[p].add(i)
    bp = np.mean([len(by_c[clusters[i]] & by_p[p]) / len(by_c[clusters[i]])
                  for i, p in enumerate(who)])
    br = np.mean([len(by_c[clusters[i]] & by_p[p]) / len(by_p[p]) for i, p in enumerate(who)])
    per: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])  # person -> tp, found, true
    for a, b in found:
        ok = who[a] == who[b]
        per[who[a]][1] += 1
        per[who[a]][0] += ok
    for a, _ in true:
        per[who[a]][2] += 1
    return {"precision": tp / len(found) if found else 1.0, "recall": tp / len(true),
            "blocking_recall": len(true & candidates) / len(true), "bcubed_p": float(bp),
            "bcubed_r": float(br), "true_pairs": len(true), "candidates": len(candidates),
            "per_person": dict(per)}


def _pairs_of(labels: list) -> set[tuple[int, int]]:
    by = defaultdict(list)
    for i, x in enumerate(labels):
        by[x].append(i)
    return {(v[i], v[j]) for v in by.values() for i in range(len(v)) for j in range(i + 1, len(v))}


def bootstrap(per_person: list[list[int]], seed: int = 0, n: int = 1000) -> dict[str, tuple]:
    """95% interval, resampling people (pairs of one person are not independent)."""
    a = np.array(per_person)
    g = np.random.Generator(np.random.PCG64(seed))
    s = a[g.integers(0, len(a), (n, len(a)))].sum(axis=1)
    out = {}
    for name, den in (("precision", 1), ("recall", 2)):
        v = s[:, 0] / np.maximum(s[:, den], 1)
        out[name] = (float(np.quantile(v, 0.025)), float(np.quantile(v, 0.975)))
    return out
