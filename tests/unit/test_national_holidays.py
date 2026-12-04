"""dt/ingest/national_holidays.py on a small CSV built here in the Cabinet Office's own layout (cp932, CRLF,
its header). The dates are public calendar facts, chosen to exercise each rule of the Act on National
Holidays. Ordinary holidays carry English stand-in names: the rules read only whether a day is labelled
SUBSTITUTE_OR_CITIZENS or is a day made a holiday by its own act, and those two are the file's own Japanese
text, written as escapes. No network, no database."""
import datetime as dt
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from dt.ingest import national_holidays as nh  # noqa: E402

D = dt.date
H = nh.SUBSTITUTE_OR_CITIZENS
ACT_2019 = "\u4f11\u65e5\uff08\u795d\u65e5\u6271\u3044\uff09"     # 'holiday (treated as a national holiday)', 2019

# 2008: 5/4 (Sunday) is followed by 5/5, a holiday, so the substitute is 5/6 (a run of holidays, Art. 3(2)).
# 2019: the enthronement year. 5/1 is a holiday by its own act; 4/30 and 5/2 fall between two holidays (Art. 3(3));
#       5/5 is a Sunday, so 5/6 is its substitute.
# 2026: 9/22 falls between Respect for the Aged Day and the autumnal equinox (Art. 3(3)).
DAYS = [
    (D(2008, 5, 3), "Constitution Day"), (D(2008, 5, 4), "Greenery Day"), (D(2008, 5, 5), "Children's Day"),
    (D(2008, 5, 6), H),
    (D(2019, 4, 29), "Showa Day"), (D(2019, 4, 30), H), (D(2019, 5, 1), ACT_2019), (D(2019, 5, 2), H),
    (D(2019, 5, 3), "Constitution Day"), (D(2019, 5, 4), "Greenery Day"), (D(2019, 5, 5), "Children's Day"),
    (D(2019, 5, 6), H),
    (D(2019, 10, 22), ACT_2019),
    (D(2026, 9, 21), "Respect for the Aged Day"), (D(2026, 9, 22), H), (D(2026, 9, 23), "Autumnal Equinox Day"),
]
EXPECTED = {
    D(2008, 5, 6): "substitute_holiday", D(2019, 4, 30): "citizens_holiday", D(2019, 5, 1): "special_by_act",
    D(2019, 5, 2): "citizens_holiday", D(2019, 5, 6): "substitute_holiday", D(2019, 10, 22): "special_by_act",
    D(2026, 9, 22): "citizens_holiday",
}


def _csv(days, header=nh.HEADER):
    body = "\r\n".join([header] + [f"{d.year}/{d.month}/{d.day},{n}" for d, n in days]) + "\r\n"
    return body.encode(nh.ENCODING)


def test_the_constants_are_the_files_own_text():
    assert nh.HEADER.count(",") == 1 and len(nh.HEADER) == 21
    assert H == "\u4f11\u65e5" and ACT_2019 in nh.SPECIAL_BY_ACT and len(nh.SPECIAL_BY_ACT) == 4
    assert H not in nh.SPECIAL_BY_ACT


def test_the_file_parses_as_published():
    rows = nh.parse(_csv(DAYS))
    assert rows[0] == (D(2008, 5, 3), "Constitution Day") and len(rows) == len(DAYS)
    assert rows[3] == (D(2008, 5, 6), H)


def test_a_file_not_in_the_published_layout_is_refused():
    with pytest.raises(nh.Refused, match="header"):
        nh.parse(_csv(DAYS, header="date,name"))
    with pytest.raises(nh.Refused, match="not cp932"):
        nh.parse(_csv(DAYS) + b"2027/1/1,\x81\x7f\r\n")
    with pytest.raises(nh.Refused, match="not a date and a name"):
        nh.parse(_csv(DAYS) + b"2027/1/1,New Year's Day,extra\r\n")
    with pytest.raises(nh.Refused, match="not a date and a name"):
        nh.parse(_csv(DAYS) + b"2027-01-01,New Year's Day\r\n")
    with pytest.raises(nh.Refused, match="does not follow"):
        nh.parse(_csv(DAYS + [(D(2026, 9, 1), "Made-up Day")]))         # out of order
    with pytest.raises(nh.Refused, match="does not follow"):
        nh.parse(_csv(DAYS + [DAYS[-1]]))                                  # repeated


def test_each_day_takes_the_kind_the_act_gives_it():
    kinds = {d: k for d, _, k in nh.classify(nh.parse(_csv(DAYS)))}
    for d, k in EXPECTED.items():
        assert kinds[d] == k, d
    assert {d for d, k in kinds.items() if k == "national_holiday"} == set(dict(DAYS)) - set(EXPECTED)


def test_a_holiday_label_that_no_rule_explains_is_refused():
    with pytest.raises(nh.Refused, match="neither"):
        nh.classify([(D(2019, 6, 3), H)])                                  # a Monday after no Sunday holiday
    with pytest.raises(nh.Refused, match="neither"):
        nh.classify([(D(2019, 5, 3), "Constitution Day"), (D(2019, 5, 4), H)])   # after one holiday only; 5/5 absent
    with pytest.raises(nh.Refused, match="neither"):                      # two labelled days and no named one
        nh.classify([(D(2008, 5, 5), H), (D(2008, 5, 6), H)])
    with pytest.raises(nh.Refused, match="neither"):                      # after a Saturday holiday: no substitute
        nh.classify([(D(2019, 5, 4), "Greenery Day"), (D(2019, 5, 5), H)])
    with pytest.raises(nh.Refused, match="neither"):                      # a labelled neighbour is not a named one
        nh.classify([(D(2019, 5, 2), "Day A"), (D(2019, 5, 3), H), (D(2019, 5, 4), H), (D(2019, 5, 5), "Day B")])


def test_the_load_replaces_the_table_whole_in_one_transaction_and_counts_what_landed():
    rows = nh.classify(nh.parse(_csv(DAYS)))
    sql = nh.load_script(rows, "a" * 64, 41)
    assert sql.startswith("BEGIN;\nDELETE FROM public_data.national_holiday;") and sql.rstrip().endswith("COMMIT;")
    assert sql.count("('20") == len(rows) and f"<> {len(rows)} THEN" in sql
    assert "status = 'success' WHERE ingestion_id = 41" in sql
    assert "DROP" not in sql and "CREATE" not in sql                    # the table is Platform's migration's


def test_a_name_with_a_quote_is_escaped_in_the_load():
    sql = nh.load_script([(D(2008, 5, 5), "Children's Day", "national_holiday")], "a" * 64, 1)
    assert "'Children''s Day'" in sql


def test_the_load_refuses_bad_input():
    rows = nh.classify(nh.parse(_csv(DAYS)))
    with pytest.raises(nh.Refused):
        nh.load_script(rows, "not-a-sha", 1)
    with pytest.raises(nh.Refused):
        nh.load_script(rows, "a" * 64, 1, table="public_data.x; DROP")
    with pytest.raises(nh.Refused, match="kinds"):
        nh.load_script(rows + [(D(2027, 1, 1), "New Year's Day", "made_up")], "a" * 64, 1)
    with pytest.raises(nh.Refused):
        nh.load_script([], "a" * 64, 1)


def test_the_catalogue_row_states_the_licence_the_source_and_the_processing():
    assert "Public Data License 1.0" in nh.LICENSE and "CC BY 4.0" in nh.LICENSE
    assert nh.OFFICIAL_URL in nh.LICENSE and "derived" in nh.LICENSE
    assert nh.RAW[0] == "calendar"                                       # its own directory, beside no barred family


def test_a_load_without_the_write_opt_in_stops_before_reading_anything(monkeypatch):
    monkeypatch.delenv("ALLOW_DB_WRITE", raising=False)
    monkeypatch.setattr(nh, "parse", lambda raw: pytest.fail("the file was read"))
    with pytest.raises(SystemExit, match="ALLOW_DB_WRITE=1"):
        nh.main(["--load"])
