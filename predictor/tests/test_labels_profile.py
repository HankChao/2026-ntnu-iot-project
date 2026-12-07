import pytest

from predictor import labels
from predictor import profile as profiles
from predictor.session import Label, Session


def test_all_seed_sessions_are_valid(seeds):
    assert all(s.label.valid for s in seeds), [(s.id, s.label.reason) for s in seeds if not s.label.valid]


def test_outcomes_other_than_dry_are_not_labelled(seeds):
    m = seeds[0].m
    assert labels.label(m, "early").reason == "outcome=early"
    assert not labels.label(m, "early").valid


def test_taken_down_right_when_dry_has_no_plateau(seeds):
    s = next(x for x in seeds if x.id == "seed:S7_1126")
    cut = s.m[s.m["t_h"] <= s.label.t_dry_h]
    lab = labels.label(cut, "dry")
    assert not lab.valid and lab.reason in {"no_plateau", "not_dry"}


def test_too_short(seeds):
    assert labels.label(seeds[0].m.iloc[:30], "dry").reason == "too_short"


def _hist(gid, w_end, loss=60.0, rate=10.0):
    return Session(f"{gid}-{w_end}", gid, m=None, label=Label(True, "ok", w_end + loss, w_end, loss, 5.0, rate))


def test_profile_history_wins():
    hist = [_hist("g1", 100.0), _hist("g1", 104.0), _hist("g2", 200.0, loss=80.0)]
    pr = profiles.build("g1", hist, dry_weight_g=90.0, dry_weight_source="clip")
    assert pr["scenario"] == "H" and pr["wd"] == pytest.approx(102.0) and pr["wd_sd"] == 5.0
    assert pr["loss"] == pytest.approx(60.0)


def test_profile_measured_dry_weight():
    hist = [_hist("g2", 200.0, loss=80.0), _hist("g3", 150.0, loss=40.0)]
    clip = profiles.build("g1", hist, 90.0, "clip")
    manual = profiles.build("g1", hist, 90.0, "manual")
    assert clip["scenario"] == manual["scenario"] == "N1"
    assert (clip["wd_sd"], manual["wd_sd"]) == (3.0, 6.0)
    assert clip["loss"] == pytest.approx(60.0) and clip["loss_sd"] == pytest.approx(24.0)


def test_profile_new_garment_without_anything():
    pr = profiles.build("g1", [_hist("g2", 200.0)])
    assert pr["scenario"] == "N0" and pr["wd"] is None and pr["loss"] == pytest.approx(60.0)
    assert profiles.build("g1", [])["loss"] is None


def test_invalid_history_is_ignored():
    bad = Session("x", "g1", m=None, label=Label(False, "no_plateau"))
    assert profiles.build("g1", [bad])["scenario"] == "N0"
