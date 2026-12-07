import math

from predictor import chain
from predictor.methods.base import Prediction
from predictor.session import Session


class Fake:
    def __init__(self, name, *, available=True, result=1.0, error=None):
        self.name, self._available, self._result, self._error = name, available, result, error
        self.calls = 0

    def available(self, session, profile):
        return self._available

    def predict(self, session, profile):
        self.calls += 1
        if self._error:
            raise self._error
        return None if self._result is None else Prediction(self.name, self._result)


S = Session("s1", "g1", m=None)


def test_first_available_method_is_shown():
    r = chain.run(S, {}, {"a": Fake("a", available=False), "b": Fake("b", result=2.0)}, ["a", "b"])
    assert r.shown.method == "b" and r.shown.t_dry_h == 2.0 and r.errors == {}


def test_exception_falls_through_to_next_method():
    r = chain.run(S, {}, {"a": Fake("a", error=RuntimeError("boom")), "b": Fake("b")}, ["a", "b"])
    assert r.shown.method == "b"
    assert "boom" in r.errors["a"]


def test_none_or_infinite_falls_through():
    methods = {"a": Fake("a", result=None), "b": Fake("b", result=math.inf), "c": Fake("c", result=3.0)}
    assert chain.run(S, {}, methods, ["a", "b", "c"]).shown.method == "c"


def test_nothing_works_returns_none():
    r = chain.run(S, {}, {"a": Fake("a", error=ValueError("x"))}, ["a", "missing"])
    assert r.shown is None and "a" in r.errors


def test_shadow_runs_other_methods_but_not_the_shown_one():
    a, b = Fake("a"), Fake("b", result=5.0)
    r = chain.run(S, {}, {"a": a, "b": b}, ["a", "b"], shadow=["a", "b"])
    assert r.shown.method == "a"
    assert [p.method for p in r.shadows] == ["b"]
    assert a.calls == 1


def test_shadow_error_does_not_affect_shown():
    r = chain.run(S, {}, {"a": Fake("a"), "b": Fake("b", error=KeyError("k"))}, ["a"], shadow=["b"])
    assert r.shown.method == "a" and r.shadows == [] and "b" in r.errors
