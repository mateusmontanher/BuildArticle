"""Static-only distinction of identifier kinds (checked by mypy, not at runtime).

Under mypy strict, an unused ``# type: ignore`` is an error, so this file fails the type
check if ``BranchId`` ever becomes interchangeable with ``StudentId``.
"""

from buildarticle.schemas import BranchId, StudentId, group_by_history


def takes_student(student: StudentId) -> StudentId:
    return student


def test_id_kinds_are_distinct_for_the_type_checker() -> None:
    student = StudentId("s1")
    branch = BranchId("main")
    assert takes_student(student) == "s1"
    assert takes_student(branch) == "main"  # type: ignore[arg-type]
    assert group_by_history([]) == {}


def test_id_kinds_are_plain_strings_at_runtime() -> None:
    # Documented limitation: the distinction is static only.
    assert isinstance(StudentId("s1"), str)
    assert str(StudentId("x")) == str(BranchId("x"))
