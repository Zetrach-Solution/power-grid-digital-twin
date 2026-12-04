"""The estimate-0.6.5 adapter calibrates in TEPCO only (Zetrach-Solution/power-grid-dt-history#923). No data is read: `compute` is a recorder."""
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from dt.engine.estimate.national_estimate import CALIBRATION_AREA, NationalEstimateEngine  # noqa: E402


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, area, blend=None):
        self.calls.append((area, blend))
        return {"area": area}


def test_the_default_calibration_area_is_tepco_and_fits():
    rec = Recorder()
    engine = NationalEstimateEngine(compute=rec).fit()
    assert CALIBRATION_AREA == "TEPCO" and engine.calibration_area == "TEPCO" and rec.calls == [("TEPCO", None)]


@pytest.mark.parametrize("area", ["KANSAI", "tepco", "TEPCO ", ""])
def test_fit_refuses_any_other_calibration_area_and_computes_nothing(area):
    rec = Recorder()
    engine = NationalEstimateEngine(calibration_area=area, compute=rec)
    with pytest.raises(ValueError, match="TEPCO only"):
        engine.fit()
    assert rec.calls == [] and not hasattr(engine, "calibration_result_")
