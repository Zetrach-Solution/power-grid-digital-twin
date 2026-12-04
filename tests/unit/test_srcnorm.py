"""The layout-free source comparison used by the tests that pin an order of calls in a script."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from srcnorm import norm  # noqa: E402

COMPACT = "lock = _dblock.acquire_for_process('x')\nwrite = db.execute(sql, strict=True)\n"
SPREAD = """lock = _dblock.acquire_for_process(
    "x",
)
write = db.execute(
    sql,
    strict=True,
)
"""


def test_the_same_code_laid_out_differently_compares_equal():
    assert norm(COMPACT) == norm(SPREAD)
    assert norm("f(a, b)") in norm("x = f(\n    a,\n    b,\n)")


def test_the_order_and_the_content_are_still_checked():
    flat = norm(SPREAD)
    assert flat.index(norm("_dblock.acquire_for_process('x')")) < flat.index(norm("db.execute(sql"))
    swapped = norm(SPREAD.split("write")[1] + "write" + SPREAD.split("write")[0])
    assert swapped.index(norm("_dblock.acquire_for_process('x')")) > swapped.index(norm("db.execute(sql"))
    assert norm("status='success'") not in norm("status = 'pending'")
