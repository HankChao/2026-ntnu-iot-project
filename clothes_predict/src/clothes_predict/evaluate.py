"""線上（逐筆）回放評估：模擬正式環境每分鐘收到一筆，每 10 分鐘問一次預測。

估計器介面（Kalman、曲線擬合都實作這個）：
    est = Estimator(prior)          # prior = dict(loss, loss_sd)：失水量的先驗
    est.update(t_h, w, aux)         # 每收到一筆就呼叫；aux = dict(wind, ads1115_raw, touch_raw, air_temp_c, air_humi_pct)，用不到可以忽略
    est.predict() -> Prediction     # 任何時間都可以問

「乾」的定義（離線真值）：重量進度 >= DRY_LEVEL 而且持續 DRY_HOLD_MIN 分鐘，進度用整段資料的 W0、W_end 算。
W_end 用每場最後 30 分鐘的平台（每場最後都乾了）。實測的乾燥基準（data.GARMENTS）不直接當 W_end：
HX711 空勾會漂移（S1 時期空勾約 103k，比校正低 2.8k），用固定讀值會讓舊場次的失水量少算一成以上。
實測基準用在：含水率 MC 的分母（布本身乾重）、以及「平台 − 基準」當作空勾漂移的指標。
線上預測時不知道 W_end，要靠模型估計乾重 Wd。單位一律公克。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .data import COUNTS_PER_GRAM, GARMENTS, OUT_DIR, SESSIONS, TARE_COUNT, load_session, setup_font

DRY_LEVEL = 0.95
DRY_HOLD_MIN = 10   # 進度要連續這麼多分鐘 >= DRY_LEVEL 才算乾（避開雜訊）
WIND_ON = 2.0       # wind（每分鐘 hx711 IQR，公克；舊門檻 800 counts）超過這個值視為有風
AUX_COLS = ["wind", "ads1115_raw", "ohm", "ohm_full", "log_ohm", "ads_open", "touch_raw", "air_temp_c", "air_humi_pct"]
EVAL_EVERY_MIN = 10


@dataclass
class Prediction:
    progress: float                  # 目前乾燥進度 0~1（以估計的乾重計算）
    t_dry: float                     # 預測「乾」的時間（掛上後小時數），np.inf 表示算不出來
    w_dry: float                     # 估計乾重（counts）
    future_t: np.ndarray = field(default_factory=lambda: np.array([]))
    future_w: np.ndarray = field(default_factory=lambda: np.array([]))
    past_t: np.ndarray = field(default_factory=lambda: np.array([]))   # 濾波後的過去曲線（可選）
    past_w: np.ndarray = field(default_factory=lambda: np.array([]))


def truth(m, sess=None) -> dict:
    """離線真值（公克）。progress：重量進度；mc：含水率（布本身乾重已知的衣物才有，否則 None）。"""
    w = m["w"].rolling(5, center=True, min_periods=1).median()
    w0 = float(w.iloc[3:8].median())
    w_end = float(w.iloc[-30:].median())
    prog = ((w0 - w) / (w0 - w_end)).to_numpy()
    t = m["t_h"].to_numpy()
    # 從這一分鐘起連續 DRY_HOLD_MIN 分鐘都 >= DRY_LEVEL
    ok = pd.Series(prog >= DRY_LEVEL, dtype=float)
    held = np.flatnonzero((ok.rolling(DRY_HOLD_MIN).sum().shift(-(DRY_HOLD_MIN - 1)) == DRY_HOLD_MIN).to_numpy())
    idx = int(held[0]) if len(held) else len(t) - 1
    out = dict(w0=w0, w_end=w_end, loss=w0 - w_end, t_dry=float(t[idx]), progress=prog, mc=None, dry_cloth_g=None, drift_g=None)
    g = GARMENTS.get((sess or {}).get("garment"))
    if g:
        out["dry_cloth_g"] = (g["dry_cloth"] - TARE_COUNT) / COUNTS_PER_GRAM
        out["drift_g"] = w_end - (g["dry_with_clip"] - TARE_COUNT) / COUNTS_PER_GRAM   # 平台 − 實測基準
        out["mc"] = ((w - w_end) / out["dry_cloth_g"]).to_numpy()
    return out


def all_sessions():
    data = []
    for s in SESSIONS:
        m = load_session(s)
        data.append((s, m, truth(m, s)))
    return data


MEASURED_WD_SD = 6.0   # 事先量乾重時的不確定性（g）：夾子重量各衣物差約 5 g，加上空勾漂移


def measured_dry(garment) -> float | None:
    """「掛之前先量不含夾子的乾重」時，估計的含夾乾重（g）。
    夾子重量用「其他衣物」實測的平均（模擬新衣物還不知道自己的夾子偏移）。沒量過的衣物回 None。"""
    g = GARMENTS.get(garment)
    clips = [o["dry_with_clip"] - o["dry_cloth"] for name, o in GARMENTS.items() if name != garment]
    if g is None or not clips:
        return None
    return (g["dry_cloth"] + float(np.mean(clips)) - TARE_COUNT) / COUNTS_PER_GRAM


def loo_prior(data, i, same_garment=True, dry="measured") -> dict:
    """留一法先驗（相當於衣物歷史紀錄，不是訓練模型），單位公克。

    same_garment=True：失水量先驗只用同一件衣物的其他場次；沒有紀錄時才退回所有其他場次的平均，標準差放寬到 40%。
    乾重先驗 wd / wd_sd（給 EKF 的乾重先驗、特徵式模型、直線外推用）：
        dry="measured"：有量過不含夾乾重的衣物用 measured_dry()，第一次晾也有；沒量過的退回 history
        dry="history" ：同衣物其他場次的乾燥平台，第一次晾沒有
        都沒有時為 None。
    """
    garment = data[i][0]["garment"]
    same = [j for j, d in enumerate(data) if j != i and d[0]["garment"] == garment]
    others = [j for j in range(len(data)) if j != i]
    pr = dict(wd=None, wd_sd=None, wd_source=None, train_ids=[data[j][0]["id"] for j in others])
    wd = measured_dry(garment) if dry == "measured" else None
    if wd is not None:
        pr.update(wd=wd, wd_sd=MEASURED_WD_SD, wd_source="量乾重")
    elif same:
        ends = np.array([data[j][2]["w_end"] for j in same])
        # 空勾漂移（±9 g）是乾重先驗的主要不確定性，至少給 5 g
        pr.update(wd=float(ends.mean()), wd_sd=max(float(ends.std()), 5.0), wd_source=f"同衣物 {len(same)} 場的乾平台")
    if same_garment and same:
        loss = np.array([data[j][2]["loss"] for j in same])
        mean = float(loss.mean())
        # 同一件衣物：剩下的不確定性主要是吸水量差異和漂移，至少給 10%
        pr.update(loss=mean, loss_sd=max(float(loss.std()), 0.10 * mean), source=f"同衣物 {len(same)} 場")
        return pr
    loss = np.array([data[j][2]["loss"] for j in others])
    mean = float(loss.mean())
    pr.update(loss=mean, loss_sd=max(float(loss.std()), 0.40 * mean), source="無紀錄，用全部平均")
    return pr


PRIOR_MODE = dict(same_garment=True, dry="measured")


def replay(make_estimator, data=None, name="method"):
    """回放所有場次，回傳每場的 (t, 預測乾燥時間, 進度) 紀錄，並畫圖。"""
    setup_font()
    OUT_DIR.mkdir(exist_ok=True)
    data = data or all_sessions()
    results = []
    for i, (sess, m, tr) in enumerate(data):
        prior = loo_prior(data, i, **PRIOR_MODE)
        prior["_session"] = sess
        est = make_estimator(prior)
        t = m["t_h"].to_numpy()
        w = m["w"].to_numpy()
        aux = m[AUX_COLS].to_dict("records")
        log = []          # (t, t_dry_pred, progress_pred, true_progress)
        snaps = {}        # 進度 25/50/75% 時的完整預測，用來畫曲線
        snap_at = {f: f * tr["t_dry"] for f in (0.25, 0.5, 0.75)}
        for k in range(len(t)):
            est.update(t[k], w[k], aux[k])
            if k % EVAL_EVERY_MIN or k < 10:
                continue
            p = est.predict()
            log.append((t[k], p.t_dry, p.progress, tr["progress"][k]))
            for f, ts in snap_at.items():
                if f not in snaps and t[k] >= ts:
                    snaps[f] = (t[k], p)
        results.append(dict(sess=sess, m=m, truth=tr, log=np.array(log), snaps=snaps, prior=prior))
    plot_results(results, name)
    print_summary(results, name)
    return results


def print_summary(results, name):
    print(f"\n[{name}]  預測乾燥時間誤差（小時，預測 - 實際），在實際乾燥時間的 25/50/75% 時")
    print(f"{'session':10} {'衣物':6} {'實際':>6} {'@25%':>7} {'@50%':>7} {'@75%':>7}  {'進度誤差MAE':>10}  先驗")
    for r in results:
        tr, log = r["truth"], r["log"]
        errs = []
        for f in (0.25, 0.5, 0.75):
            k = np.searchsorted(log[:, 0], f * tr["t_dry"])
            errs.append(log[min(k, len(log) - 1), 1] - tr["t_dry"])
        before = log[:, 0] <= tr["t_dry"]
        mae = np.nanmean(np.abs(np.clip(log[before, 2], 0, 1.5) - log[before, 3]))
        p = r["prior"]
        print(f"{r['sess']['id']:10} {r['sess']['garment']:6} {tr['t_dry']:6.2f} " + " ".join(f"{e:7.2f}" for e in errs)
              + f"  {mae:10.3f}  {p['loss']:.0f}±{p['loss_sd']:.0f}（{p['source']}）")


def plot_results(results, name):
    n = len(results)
    fig, axes = plt.subplots(n, 3, figsize=(17, 3.3 * n), gridspec_kw=dict(width_ratios=[2.2, 1.2, 1.2]))
    colors = {0.25: "#d1495b", 0.5: "#edae49", 0.75: "#00798c"}
    for row, r in zip(axes, results):
        m, tr, log = r["m"], r["truth"], r["log"]
        t, w = m["t_h"].to_numpy(), m["w"].to_numpy()
        # 1) 重量 + 三個時間點的「過去 + 預測未來」曲線
        ax = row[0]
        ax.plot(t, w, color="#999", lw=0.8, label="量測（1 分鐘中位數，g）")
        windy = m["wind"].to_numpy() > WIND_ON
        if windy.any():
            ax.fill_between(t, 0, 1, where=windy, transform=ax.get_xaxis_transform(),
                            color="#7fb3ff", alpha=0.18, lw=0, label="有風（wind 指標）")
        for f, (ts, p) in sorted(r["snaps"].items()):
            if len(p.past_t):
                ax.plot(p.past_t, p.past_w, color=colors[f], lw=1.2)
            if len(p.future_t):
                ax.plot(p.future_t, p.future_w, color=colors[f], lw=1.6, ls="--",
                        label=f"在 {ts:.1f}h 的預測（乾 @ {p.t_dry:.1f}h）")
            ax.axvline(ts, color=colors[f], lw=0.6, alpha=0.6)
        ax.axhline(tr["w_end"], color="k", lw=0.6, ls=":")
        ax.axvline(tr["t_dry"], color="k", lw=1, label=f"實際乾 @ {tr['t_dry']:.1f}h")
        lo, hi = tr["w_end"] - 0.4 * tr["loss"], tr["w0"] + 0.15 * tr["loss"]
        ax.set_ylim(lo, hi)
        ax.set_xlim(0, max(t[-1], tr["t_dry"]) * 1.05)
        ax.set_title(f"{r['sess']['id']}（{r['sess']['garment']}）重量與預測曲線", fontsize=10)
        ax.legend(fontsize=7, loc="upper right")
        ax.grid(alpha=0.3)
        # 2) 預測乾燥時間 vs 經過時間
        ax = row[1]
        ax.plot(log[:, 0], np.clip(log[:, 1], 0, 3 * tr["t_dry"]), color="#2a6fdb")
        ax.axhline(tr["t_dry"], color="k", lw=1)
        ax.fill_between(log[:, 0], tr["t_dry"] - 0.5, tr["t_dry"] + 0.5, color="k", alpha=0.08)
        ax.set_title("預測乾燥時間（灰帶 ±30 分）", fontsize=10)
        ax.set_ylim(0, 2.5 * tr["t_dry"])
        ax.grid(alpha=0.3)
        # 3) 進度
        ax = row[2]
        ax.plot(log[:, 0], log[:, 3], color="k", lw=1, label="真值")
        ax.plot(log[:, 0], np.clip(log[:, 2], -0.2, 1.3), color="#2a6fdb", label="線上估計")
        ax.set_title("乾燥進度", fontsize=10)
        ax.set_ylim(-0.2, 1.3)
        ax.legend(fontsize=7)
        ax.grid(alpha=0.3)
    for ax in axes[-1]:
        ax.set_xlabel("掛上後經過時間（小時）")
    fig.suptitle(name, fontsize=13)
    fig.tight_layout()
    out = OUT_DIR / f"predict_{name}.png"
    fig.savefig(out, dpi=100)
    plt.close(fig)
    print(out)


# ---------------------------------------------------------------------------
# 共用指標（compare_methods.py、compare_ml_methods.py 都用這一份）
# ---------------------------------------------------------------------------
EVAL_FROM, EVAL_TO = 0.2, 0.9   # 只看實際乾燥時間的 20%~90%（太早全靠先驗、太晚沒意義）
OLD_IDS = {"S1_1114", "S2_1115", "S3_1117a", "S4_1117b", "S5_1119"}   # 參數是看這 5 場調的


def session_metrics(r) -> dict:
    """一場的誤差（小時）：eta_mae（20~90% 期間 |預測乾燥時間 − 實際| 的平均）、@25/50/75% 的誤差（預測 − 實際）、
    progress_mae（線上進度 vs 真值，方法沒有輸出進度時為 NaN）。"""
    log, td = r["log"], r["truth"]["t_dry"]
    f = log[:, 0] / td
    ok = (f >= EVAL_FROM) & (f <= EVAL_TO)
    pred = np.clip(log[:, 1], 0, 5 * td)
    out = dict(id=r["sess"]["id"], garment=r["sess"]["garment"], t_dry=td,
               eta_mae=float(np.mean(np.abs(pred[ok] - td))) if ok.any() else np.nan,
               progress_mae=float(np.nanmean(np.abs(np.clip(log[ok, 2], 0, 1.5) - log[ok, 3]))) if ok.any() and np.isfinite(log[ok, 2]).any() else np.nan)
    for q in (0.25, 0.5, 0.75):
        k = min(np.searchsorted(log[:, 0], q * td), len(log) - 1)
        out[f"err@{int(q * 100)}"] = float(pred[k] - td)
    return out


def summarize(per_session: list[dict]) -> dict:
    """方法層級的彙總：全部、排除 S4（開風扇）、舊 5 場（S1–S5）、新場次（S6 以後，參數凍結後的外部驗證）。"""
    def mean(sel):
        v = [p["eta_mae"] for p in per_session if sel(p)]
        return float(np.mean(v)) if v else np.nan
    return dict(
        eta_mae=mean(lambda p: True),
        eta_mae_nofan=mean(lambda p: p["id"] != "S4_1117b"),
        eta_mae_old=mean(lambda p: p["id"] in OLD_IDS),
        eta_mae_new=mean(lambda p: p["id"] not in OLD_IDS),
        progress_mae=float(np.nanmean([p["progress_mae"] for p in per_session])) if any(np.isfinite(p["progress_mae"]) for p in per_session) else np.nan,
    )
