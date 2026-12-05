"""線上（逐筆）回放評估：模擬正式環境每分鐘收到一筆，每 10 分鐘問一次預測。

估計器介面（Kalman、曲線擬合、基準方法都實作這個）：
    est = Estimator(profile)        # profile：這一折可用的衣物資料（見 profile()、fold()）
    est.update(obs)                 # 每分鐘一筆觀測，欄位見 data.OBS_COLUMNS（全部是換算後的值）
    est.predict() -> Prediction     # 任何時間都可以問

三種情境（SCENARIOS，見 fold()）：H 有紀錄（留一場）、N0 新衣物沒量、N1 新衣物有量乾重（兩者都留一件衣物）。

「乾」的定義（離線真值）：重量進度 >= DRY_LEVEL 而且持續 DRY_HOLD_MIN 分鐘，進度用整段資料的 W0、W_end 算。
W_end 用每場最後 30 分鐘的平台（每場最後都乾了）。實測的乾燥基準（data.GARMENTS）不直接當 W_end：
HX711 空勾會漂移（S1 時期空勾約 103k，比校正低 2.8k），用固定讀值會讓舊場次的失水量少算一成以上。
實測基準用在：含水率 MC 的分母（布本身乾重）、以及「平台 − 基準」當作空勾漂移的指標。
線上預測時不知道 W_end，要靠模型估計乾重 Wd。單位一律公克。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .data import COUNTS_PER_GRAM, DEBUG_DIR, GARMENTS, SESSIONS, TARE_COUNT, load_session, obs_frame, setup_font, vpd_kpa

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
    out.update(const_rate(m, prog))
    g = GARMENTS.get((sess or {}).get("garment"))
    if g:
        out["dry_cloth_g"] = (g["dry_cloth"] - TARE_COUNT) / COUNTS_PER_GRAM
        out["drift_g"] = w_end - (g["dry_with_clip"] - TARE_COUNT) / COUNTS_PER_GRAM   # 平台 − 實測基準
        out["mc"] = ((w - w_end) / out["dry_cloth_g"]).to_numpy()
    return out


RATE_FROM, RATE_TO = 0.1, 0.5   # 等速期：真值進度 0.1~0.5


def const_rate(m, prog) -> dict:
    """等速期的蒸發速率（g/h，正值）和這段時間的 VPD 中位數（kPa，沒有溫濕度時 NaN）。
    只當「歷史紀錄」用（profile 的 rate_hist、vpd_hist），不會拿來預測同一場。"""
    sel = (prog >= RATE_FROM) & (prog <= RATE_TO)
    t, w = m["t_h"].to_numpy()[sel], m["w"].to_numpy()[sel]
    rate = float(-np.polyfit(t, w, 1)[0]) if len(t) >= 5 else np.nan
    v = vpd_kpa(m["air_temp_c"].to_numpy()[sel], m["air_humi_pct"].to_numpy()[sel])
    return dict(rate=rate, vpd=float(np.nanmedian(v)) if np.isfinite(v).any() else np.nan)


def all_sessions():
    data = []
    for s in SESSIONS:
        m = load_session(s)
        data.append((s, m, truth(m, s)))
    return data


MEASURED_WD_SD = 6.0   # 事先量乾重時的不確定性（g）：夾子重量各衣物差約 5 g，加上空勾漂移
SCENARIOS = ("H", "N0", "N1")
SCENARIO_NAMES = {"H": "有紀錄", "N0": "新衣物・沒量", "N1": "新衣物・有量乾重"}


def clip_offset_g(garment) -> float:
    g = GARMENTS[garment]
    return (g["dry_with_clip"] - g["dry_cloth"]) / COUNTS_PER_GRAM


def measured_dry(garment, blocked=()) -> float | None:
    """「掛之前先量不含夾子的乾重」時，估計的含夾乾重（g）。沒量過的衣物回 None。

    夾子偏移用「其他」已量衣物的平均，這件衣物自己的含夾實測值不用（新衣物還不知道）。
    blocked：不能用的衣物（被測試的衣物）。扣掉以後沒有其他衣物可用時（只會發生在訓練場），
    才用這件衣物自己的偏移。"""
    if garment not in GARMENTS:
        return None
    clips = [clip_offset_g(n) for n in GARMENTS if n != garment and n not in blocked]
    if not clips:
        clips = [clip_offset_g(garment)]
    return (GARMENTS[garment]["dry_cloth"] - TARE_COUNT) / COUNTS_PER_GRAM + float(np.mean(clips))


def scenario_ok(data, i, scenario) -> bool:
    """這一場能不能當這個情境的測試場。H：同衣物還有其他場；N1：這件衣物有實測乾重。"""
    garment = data[i][0]["garment"]
    if scenario == "H":
        return any(d[0]["garment"] == garment for j, d in enumerate(data) if j != i)
    if scenario == "N1":
        return garment in GARMENTS
    return True


def profile(data, i, scenario, exclude=(), history=None, blocked=(), wd_source=None) -> dict:
    """第 i 場在某個情境下可用的衣物資料（profile），單位公克／小時。所有方法都只從這裡拿衣物資訊。

    exclude ：不能用的場次（測試場、N 情境下測試衣物的所有場次）
    history ：H 情境下指定可用的同衣物場次（實驗 B4）；None = 全部同衣物場次
    blocked ：不能用的衣物（給 measured_dry 的夾子偏移）
    wd_source：乾重先驗來源。None = 情境預設（H 用歷史乾平台、N1 用實測、N0 沒有）；
               "history"、"measured"、"none" 給實驗 B2(b) 用
    """
    sess = data[i][0]
    garment = sess["garment"]
    allowed = [j for j in range(len(data)) if j != i and j not in exclude]
    if history is not None:
        same = list(history)
    else:
        same = [j for j in allowed if data[j][0]["garment"] == garment]
    others = [j for j in allowed if data[j][0]["garment"] != garment]
    vpds = [data[j][2]["vpd"] for j in allowed if np.isfinite(data[j][2]["vpd"])]
    pr = dict(scenario=scenario, id=sess["id"], garment=garment, wd=None, wd_sd=None, wd_source="無",
              rate_hist=None, vpd_hist=None, vpd_ref=float(np.median(vpds)) if vpds else None)
    if scenario == "H":
        if not same:
            raise ValueError(f"{sess['id']} 沒有同衣物紀錄，不能當 H 情境")
        loss = np.array([data[j][2]["loss"] for j in same])
        rates = [data[j][2]["rate"] for j in same]
        vh = [data[j][2]["vpd"] for j in same if np.isfinite(data[j][2]["vpd"])]
        pr.update(loss=float(loss.mean()), loss_sd=max(float(loss.std()), 0.10 * float(loss.mean())),
                  t_hist=[data[j][2]["t_dry"] for j in same], rate_hist=float(np.mean(rates)),
                  vpd_hist=float(np.mean(vh)) if vh else None, hist_ids=[data[j][0]["id"] for j in same],
                  source=f"同衣物 {len(same)} 場")
        wd_source = wd_source or "history"
        if wd_source == "history":
            ends = np.array([data[j][2]["w_end"] for j in same])
            # 空勾漂移（±9 g）是乾重先驗的主要不確定性，至少給 5 g
            pr.update(wd=float(ends.mean()), wd_sd=max(float(ends.std()), 5.0), wd_source=f"同衣物 {len(same)} 場的乾平台")
    else:
        if not others:
            raise ValueError(f"{sess['id']} 沒有其他衣物可當先驗")
        loss = np.array([data[j][2]["loss"] for j in others])
        pr.update(loss=float(loss.mean()), loss_sd=max(float(loss.std()), 0.40 * float(loss.mean())),
                  t_hist=[data[j][2]["t_dry"] for j in others], hist_ids=[], source=f"其他衣物 {len(others)} 場平均")
        wd_source = wd_source or ("measured" if scenario == "N1" else "none")
    if wd_source == "measured":
        wd = measured_dry(garment, blocked)
        if wd is None:
            raise ValueError(f"{garment} 沒有實測乾重")
        pr.update(wd=wd, wd_sd=MEASURED_WD_SD, wd_source="實測乾重")
    return pr


def fold(data, i, scenario, history=None, wd_source=None, wd_shift=0.0) -> dict:
    """一折：測試場 i 在情境 scenario 下的 profile、ML 訓練場次、訓練場的 profile。

    H ：只拿掉測試場（history 有給時，同衣物沒被選到的場次也拿掉）
    N0／N1：拿掉測試衣物的所有場次（留一件衣物）
    訓練場的 profile 用同一種情境算（測試是 N1，訓練場也是「自己的衣物被拿掉」的 N1），
    而且看不到測試場／測試衣物。訓練場在該情境下沒資料時退回：H → N1（有實測）或 N0；N1 → N0。
    wd_shift：只加在測試場的 wd 上（實驗 B3，模擬秤不準）。
    """
    sess = data[i][0]
    garment = sess["garment"]
    same_all = [j for j, d in enumerate(data) if d[0]["garment"] == garment]
    if scenario == "H":
        exclude = {i} | ({j for j in same_all if j != i and j not in history} if history is not None else set())
        blocked = set()
    else:
        exclude = set(same_all)
        blocked = {garment}
    pr = profile(data, i, scenario, exclude=exclude - {i}, history=history, blocked=blocked, wd_source=wd_source)
    if wd_shift and pr["wd"] is not None:
        pr["wd"] += wd_shift
    train_idx = [j for j in range(len(data)) if j not in exclude]

    def train_profile(j):
        g = data[j][0]["garment"]
        scen = scenario
        if scen == "H" and not any(data[k][0]["garment"] == g for k in train_idx if k != j):
            scen = "N1"
        if scen == "N1" and g not in GARMENTS:
            scen = "N0"
        ws = wd_source if scen == scenario else None
        return profile(data, j, scen, exclude=exclude, blocked=blocked, wd_source=ws)

    pr["train_ids"] = [data[j][0]["id"] for j in train_idx]
    return dict(profile=pr, train_idx=train_idx, train_profile=train_profile, test=i, scenario=scenario)


_OBS_CACHE = {}


def obs_records(sess, m):
    """每分鐘的觀測（data.obs_frame），轉成 dict 的 list，給估計器 update(obs)。"""
    if sess["id"] not in _OBS_CACHE:
        _OBS_CACHE[sess["id"]] = obs_frame(m).to_dict("records")
    return _OBS_CACHE[sess["id"]]


def test_indices(data, scenario):
    return [i for i in range(len(data)) if scenario_ok(data, i, scenario)]


def eval_steps(n):
    """線上回放問預測的那幾筆（掛上後第 10 分鐘起每 10 分鐘），ML 直接算也用這一份。"""
    return [k for k in range(n) if k >= 10 and k % EVAL_EVERY_MIN == 0]


def replay(make_estimator, data=None, scenario="H", name=None, fold_opts=None, tests=None):
    """回放情境 scenario 下所有可測的場次，回傳每場的紀錄（t, 預測乾燥時間, 進度, 真值進度）。
    make_estimator(profile)：profile 見 profile()，另外帶 _session、_fold。name 有給才畫圖、印表。"""
    data = data or all_sessions()
    results = []
    for i in (tests if tests is not None else test_indices(data, scenario)):
        sess, m, tr = data[i]
        f = fold(data, i, scenario, **(fold_opts or {}))
        prior = dict(f["profile"], _session=sess, _fold=f)
        est = make_estimator(prior)
        obs = obs_records(sess, m)
        t = m["t_h"].to_numpy()
        steps = set(eval_steps(len(t)))
        log, snaps = [], {}
        snap_at = {q: q * tr["t_dry"] for q in (0.25, 0.5, 0.75)}
        for k in range(len(t)):
            est.update(obs[k])
            if k not in steps:
                continue
            p = est.predict()
            log.append((t[k], p.t_dry, p.progress, tr["progress"][k]))
            for q, ts in snap_at.items():
                if q not in snaps and t[k] >= ts:
                    snaps[q] = (t[k], p)
        results.append(dict(sess=sess, m=m, truth=tr, log=np.array(log), snaps=snaps, prior=prior, est=est))
    if name:
        setup_font()
        DEBUG_DIR.mkdir(parents=True, exist_ok=True)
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
    import matplotlib.pyplot as plt   # 只有畫圖時才載入（正式服務不裝 matplotlib）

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
    out = DEBUG_DIR / f"predict_{name}.png"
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


def paired_vs(per_a: list[dict], per_b: list[dict], n_boot=10_000, seed=0) -> dict:
    """方法 A 和對照組 B 逐場配對比較（ETA MAE）。diff = A − B，負值代表 A 比較準。
    回傳：場數、A 贏幾場、平均差、以場為單位 bootstrap 的 95% 信賴區間、結論（信賴區間不含 0 才算有差）。"""
    b = {p["id"]: p["eta_mae"] for p in per_b}
    d = np.array([p["eta_mae"] - b[p["id"]] for p in per_a if p["id"] in b])
    rng = np.random.default_rng(seed)
    boot = d[rng.integers(0, len(d), size=(n_boot, len(d)))].mean(axis=1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    verdict = "較好" if hi < 0 else "較差" if lo > 0 else "差異不明顯"
    return dict(n=len(d), wins=int((d < 0).sum()), mean_diff=float(d.mean()), ci_lo=float(lo), ci_hi=float(hi), verdict=verdict)
