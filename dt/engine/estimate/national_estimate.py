"""estimate-0.6.5 behind the engine interface (Zetrach-Solution/power-grid-dt-history#792). An adapter, not a copy: it owns no estimation logic.

`fit` is the TEPCO calibration, which is what persist has always done first ("the fallback basis for every other area"): `compute_region("TEPCO")` fills the module's
TEPCO shape cache that every other area reads. `predict(area)` is the national allocation for one area, `compute_region(area, blend=True)`. For the calibration area itself
`predict` returns the result `fit` already computed, so the area is not computed twice and its numbers are the ones a direct `compute_region("TEPCO", blend=True)` gives.

`compute` can be injected (persist's tests do). By default it is `compute_region`, imported when first needed so that reading the registry loads no data.

What `fit` learns lives in the v6.5 module, not in the engine: the TEPCO shape cache is module-global, so a second engine in the same process shares it, and
`clone` does not copy or reset it. For the same reason `calibration_area` can only be "TEPCO": v6.5 reads its fallback basis from the TEPCO entry of that cache,
and its topology KCL and its seasonal and time-of-day corrections are TEPCO-only (CLAUDE.md, traps in the data). Any other value would calibrate nothing the
allocation reads, so `fit` refuses it instead of returning an engine that looks fitted.
"""

from dt.engine.interface import BaseEngine

CALIBRATION_AREA = "TEPCO"  # the only area v6.5 calibrates in; see the module docstring


class NationalEstimateEngine(BaseEngine):
    engine_id = "national_estimate"
    engine_class = "R"

    def __init__(self, calibration_area=CALIBRATION_AREA, compute=None):
        super().__init__(calibration_area=calibration_area)
        self.compute = compute

    def _compute(self):
        if self.compute is not None:
            return self.compute
        from dt.engine.estimate.v6_5 import compute_region

        return compute_region

    def _calibrate(self):
        if self.calibration_area != CALIBRATION_AREA:
            raise ValueError(
                f"estimate-0.6.5 calibrates in {CALIBRATION_AREA} only; calibration_area={self.calibration_area!r} would calibrate nothing "
                "the allocation reads"
            )
        return self._compute()(self.calibration_area)

    def _allocate(self, area):
        if area == self.calibration_area:
            return self.calibration_result_
        return self._compute()(area, blend=True)
