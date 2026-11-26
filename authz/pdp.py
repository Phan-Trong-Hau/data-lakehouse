"""Policy decision: what may this user do, on which rows and columns? Unknown means no.

Matrix from SPEC section 1. The technical admin does not read personal data.
"""

import hashlib
from dataclasses import dataclass

from authz.store import User
from lakehouse.gate import Access

ACTIONS = {
    "metric": {"admin", "analyst", "teacher", "advisor", "auditor"},
    "sql": {"analyst", "teacher", "advisor"},
    "ask": {"admin", "analyst", "teacher", "advisor", "auditor"},
    "profile": {"teacher", "advisor"},
    "lineage": {"admin", "analyst", "auditor", "steward"},
    "catalog": {"admin", "analyst", "teacher", "advisor", "auditor", "steward", "privacy"},
    "quality": {"admin", "analyst", "auditor"},
    "ops": {"admin"},
    "audit": {"admin", "auditor"},
    "unmerge": {"steward"},
    "erase": {"privacy"},
}
K = 5  # smallest group an aggregate-only role may see
FACT_COLUMNS = {
    "fact_activity_daily": ("student_key", "course_key", "date_key", "events", "seconds"),
    "fact_assessment": ("submission_id", "student_key", "course_key", "date_key", "assessment",
                        "score"),
    "fact_payment": ("payment_id", "student_key", "date_key", "term", "amount_vnd"),
    "fact_enrollment_snapshot": ("enrollment_id", "date_key", "student_key", "course_key", "term",
                                 "status"),
}
REF = {"dim_course": ("course_key", "course", "course_name", "credits"),
       "dim_date": ("date_key", "weekday", "month", "term")}
PERSONAL = ("student_key", "entity_id", "full_name", "city", "program", "status")
MASKED = ("student_key", "city", "program", "status")


@dataclass(frozen=True)
class Decision:
    allow: bool
    reason: str
    tables: dict[str, Access] | None = None
    min_group: int = 0
    mask_keys: bool = False  # replace student_key and record ids by per-role pseudonyms


DENY = Decision(False, "NO_PERMISSION")


def key(entity_id: str) -> str:
    """Same surrogate as dbt's macro."""
    return hashlib.md5(entity_id.encode()).hexdigest()


def decide(user: User | None, action: str) -> Decision:
    if user is None:
        return Decision(False, "UNAUTHENTICATED")
    if user.role not in ACTIONS.get(action, set()):
        return DENY
    if action not in ("metric", "sql", "ask", "profile"):
        return Decision(True, "role")
    ref = {t: Access(c) for t, c in REF.items()}
    if user.role in ("admin", "auditor"):
        facts = {t: Access(c) for t, c in FACT_COLUMNS.items()}
        return Decision(True, "aggregate_only", {**ref, **facts, "dim_student": Access(MASKED)},
                        min_group=K, mask_keys=True)
    if user.role == "analyst":
        facts = {t: Access(c) for t, c in FACT_COLUMNS.items()}
        return Decision(True, "pseudonymised", {**ref, **facts, "dim_student": Access(MASKED)},
                        mask_keys=True)
    if user.role == "teacher":
        courses = tuple(key(c) for c in user.scope)
        facts = {t: Access(c, "course_key", courses) for t, c in FACT_COLUMNS.items()
                 if "course_key" in c}  # payments have no course: not a teacher's business
        # dim_student rows are limited to the class by the gateway, which knows the enrolment
        return Decision(True, "own_classes",
                        {**ref, **facts, "dim_student": Access(PERSONAL, "student_key", ())})
    if user.role == "advisor":
        people = tuple(key(e) for e in user.scope)
        facts = {t: Access(c, "student_key", people) for t, c in FACT_COLUMNS.items()}
        return Decision(True, "own_students",
                        {**ref, **facts, "dim_student": Access(PERSONAL, "student_key", people)})
    return DENY
