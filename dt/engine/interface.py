"""The contract every estimation engine meets (decision 0034, Zetrach-Solution/power-grid-dt-history#792): a scikit-learn style `fit` / `predict`.

`Engine` is the Protocol the rest of the repository depends on. `BaseEngine` is a thin scikit-learn estimator that gives an engine the usual machinery
(`get_params`, `clone`, `check_is_fitted`) and nothing else. Configuration goes in `__init__`; what `fit` learns is stored in attributes that end in an
underscore, so nothing is moved into the constructor and an unfitted engine says so.

An engine's class (decision 0036) is part of its identity: R reconstructs the past from public covariates only, S learns from public measured flows,
F forecasts, W answers a stated what-if. Only class R exists today. The class is a class attribute, so the registry can check it without building the engine.
"""

from typing import Any, Protocol, runtime_checkable

from sklearn.base import BaseEstimator
from sklearn.utils.validation import check_is_fitted

ENGINE_CLASSES = ("R", "S", "F", "W")


@runtime_checkable
class Engine(Protocol):
    """What persist and the registry rely on. `fit` returns the engine; `predict` returns what the engine returns for one area (for estimate-0.6.5, the dict
    that `compute_region` returns today: stations, net, gross, pv, src, and the rest)."""

    engine_id: str
    engine_class: str

    def fit(self) -> "Engine": ...

    def predict(self, area: str) -> Any: ...


class BaseEngine(BaseEstimator):
    """Subclasses set `engine_id` and `engine_class` and implement `_calibrate` and `_allocate`. `calibration_result_` exists only after `fit`."""

    engine_id = ""
    engine_class = ""

    def __init__(self, calibration_area="TEPCO"):
        self.calibration_area = calibration_area

    def _calibrate(self):  # pragma: no cover - the subclass's
        raise NotImplementedError

    def _allocate(self, area):  # pragma: no cover - the subclass's
        raise NotImplementedError

    def fit(self):
        self.calibration_result_ = self._calibrate()
        return self

    def predict(self, area):
        check_is_fitted(self, "calibration_result_")
        return self._allocate(area)
