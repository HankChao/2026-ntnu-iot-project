"""實驗 A：各感測器的有效區間 —— 哪個感測器在哪一段乾燥範圍分辨得出進度。

    uv run python scripts/sensor_ranges.py

感測器：重量（基準）、電阻 log10(Ω)、電容 touch。橫軸：重量進度 p（真值，見 evaluate.truth）與含水率 MC。
訊號先取 9 分鐘滾動中位數（smooth），雜訊 = 單筆讀值的雜訊（二階差分的穩健標準差，見 noise_sd）。

A1 曲線      ：每場 p→訊號、MC→訊號
A2 場內靈敏度：橫軸切格（p 每 0.05、MC 每 0.1），相鄰兩格的訊號中位數差 ÷ 單筆讀值雜訊 = 靈敏度。
               ≥ SENS_OK 而且方向和物理預期一致（電阻隨乾燥上升、touch 與重量下降）→ 這格「有效」；
               方向相反 → 「反向」；開路或沒有讀值 → 「飽和」；其他 →「太平」。
               靈敏度 2 的意思：p 差 0.05，單筆讀值的變化是雜訊的 2 倍。
               有效區間 = 最長的連續有效格（中間允許 1 格不是有效）。
A3 跨場一致性：同一件衣物留一場，用其他場擬合 isotonic regression（訊號 → p 或 MC），預測被留下那場，按格算 MAE。
               touch 用「減去掛上後前 5 分鐘中位數」的相對值（夾的位置每次不同）；電阻絕對值與相對值兩種都比。
A4 單調性    ：寬 0.2 的視窗（每 0.05 一步）內訊號和 p 的 Spearman 相關，乘上預期方向 < 0.5 的視窗列出來。
A5 飽和點    ：電阻開路（連續 10 分鐘）時的 p／MC；1 MΩ 電路另列「電阻超過舊電路上限 3.18 MΩ」的 p／MC；
               touch 收平（離最終值剩不到 2% 的總變化，連續 10 分鐘）時的 p／MC。
A6 材質差異  ：以上結果依衣物分組。

輸出：out/A_sensor_ranges.png（結果圖）；out/csv/sensor_bins.csv、sensor_ranges.csv、sensor_cross.csv；除錯圖 out/debug/sensor_ranges.png、sensor_vs_mc.png
"""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import ListedColormap
from scipy.stats import spearmanr
from sklearn.isotonic import IsotonicRegression

from clothes_predict import evaluate
from clothes_predict import plotstyle as ps
from clothes_predict.data import CSV_DIR, DEBUG_DIR, OUT_DIR, ohm_max, session_divider, setup_font

SMOOTH = 9
SENS_OK = 2.0
HOLD = 10
P_EDGES = np.round(np.arange(0, 1.0001, 0.05), 2)
MC_EDGES = np.round(np.arange(0, 1.6001, 0.1), 2)
# 預期方向：乾燥時（p 變大、MC 變小）訊號往哪走。對 MC 的方向相反。
SENSORS = {"weight": ("重量 (g)", -1), "log_ohm": ("電阻 log10(Ω)", +1), "touch": ("touch", -1)}
LABEL = {**{k: v[0] for k, v in SENSORS.items()}, "log_ohm_rel": "電阻（減去掛上時）"}
STATUS = ["飽和", "太平", "反向", "有效"]   # 熱圖顏色順序

setup_font()
for _d in (OUT_DIR, CSV_DIR, DEBUG_DIR):
    _d.mkdir(parents=True, exist_ok=True)
data = evaluate.all_sessions()


def noise_sd(raw):
    """單筆讀值的雜訊：二階差分 x[t+1] − 2x[t] + x[t−1] 的穩健標準差 ÷ √6（白雜訊時正好是 σ，線性趨勢會被消掉）。
    不用「原始 − 平滑」：每分鐘一筆時平滑值常常就等於原始值，MAD 會變成 0。"""
    d2 = raw[2:] - 2 * raw[1:-1] + raw[:-2]
    d2 = d2[np.isfinite(d2)]
    return 1.4826 * np.median(np.abs(d2 - np.median(d2))) / np.sqrt(6) if len(d2) > 10 else np.nan


def signals(m):
    """回傳 {sensor: (原始, smooth)}。開路時電阻是 NaN（log_ohm 已處理）。"""
    raw = {"weight": m["w"].to_numpy(), "log_ohm": m["log_ohm"].to_numpy(), "touch": m["touch_raw"].to_numpy(dtype=float)}
    out = {}
    for k, v in raw.items():
        s = pd.Series(v).rolling(SMOOTH, center=True, min_periods=SMOOTH // 2 + 1).median().to_numpy()
        out[k] = (v, s)
    return out


def bin_scan(x, raw, smooth, edges, direction):
    """A2：每一格（edges[i]~edges[i+1]）的狀態與靈敏度。direction：x 變大時訊號預期的方向。"""
    noise = noise_sd(raw)
    rows = []
    meds = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = (x >= lo) & (x < hi) if hi < edges[-1] else (x >= lo) & (x <= hi + 1e-9)
        v = smooth[sel]
        n_fin = int(np.isfinite(v).sum())
        meds.append(np.nanmedian(v) if n_fin >= 3 else np.nan)
        rows.append(dict(lo=lo, hi=hi, n=int(sel.sum()), n_finite=n_fin))
    for i, r in enumerate(rows):
        a = meds[i]
        b = meds[i + 1] if i + 1 < len(meds) else np.nan
        if r["n"] == 0:
            r.update(status="", sens=np.nan)          # 這場沒有走到這一格
            continue
        if not np.isfinite(a) or (i + 1 < len(meds) and rows[i + 1]["n"] > 0 and not np.isfinite(b)):
            r.update(status="飽和", sens=np.nan)
            continue
        if not np.isfinite(b):                         # 最後一格：和前一格比
            b, a = a, meds[i - 1] if i > 0 else np.nan
        d = b - a
        sens = abs(d) / noise if noise > 0 else np.nan
        if not np.isfinite(sens):
            r.update(status="", sens=np.nan)
        elif sens >= SENS_OK and np.sign(d) == direction:
            r.update(status="有效", sens=sens)
        elif sens >= SENS_OK:
            r.update(status="反向", sens=sens)
        else:
            r.update(status="太平", sens=sens)
    return rows, noise


def longest_run(rows):
    """最長連續有效格（允許中間 1 格不是有效），回傳 (lo, hi) 或 None。"""
    ok = [r["status"] == "有效" for r in rows]
    best, cur_start, gap, last_ok = None, None, 0, None
    for i, o in enumerate(ok + [False, False]):
        if o:
            if cur_start is None:
                cur_start = i
            gap, last_ok = 0, i
        elif cur_start is not None:
            gap += 1
            if gap > 1:
                if best is None or (last_ok - cur_start) > (best[1] - best[0]):
                    best = (cur_start, last_ok)
                cur_start, gap = None, 0
    return (rows[best[0]]["lo"], rows[best[1]]["hi"]) if best else None


def first_hold(mask, hold=HOLD):
    s = pd.Series(mask.astype(float))
    idx = np.flatnonzero((s.rolling(hold).sum().shift(-(hold - 1)) == hold).to_numpy())
    return int(idx[0]) if len(idx) else None


# ---------------------------------------------------------------------------
# A2、A4、A5：每一場
# ---------------------------------------------------------------------------
bin_rows, range_rows, mono_rows = [], [], []
sig_cache = {}
for s, m, tr in data:
    sig = signals(m)
    sig_cache[s["id"]] = sig
    p = np.clip(tr["progress"], -0.05, 1.05)
    mc = tr["mc"]
    div, _ = session_divider(s)
    circuit = "1MΩ" if div == 1_000_000 else "100kΩ"
    for sensor, (label, direction) in SENSORS.items():
        raw, sm = sig[sensor]
        for axis, x, edges, dirn in (("p", p, P_EDGES, direction), ("mc", mc, MC_EDGES, -direction)):
            if x is None:
                continue
            rows, noise = bin_scan(x, raw, sm, edges, dirn)
            for r in rows:
                bin_rows.append(dict(id=s["id"], garment=s["garment"], circuit=circuit, sensor=sensor, axis=axis, noise=noise, **r))
            rng = longest_run(rows)
            range_rows.append(dict(id=s["id"], garment=s["garment"], circuit=circuit, sensor=sensor, axis=axis, noise=noise,
                                   lo=rng[0] if rng else np.nan, hi=rng[1] if rng else np.nan,
                                   ok_bins=sum(r["status"] == "有效" for r in rows), bins=sum(r["status"] != "" for r in rows)))
        # A4：單調性（對 p）
        fin = np.isfinite(sm)
        for lo in np.arange(0, 0.81, 0.05):
            sel = fin & (p >= lo) & (p < lo + 0.2)
            if sel.sum() >= 15:
                rho = spearmanr(sm[sel], p[sel]).statistic
                mono_rows.append(dict(id=s["id"], garment=s["garment"], sensor=sensor, lo=round(lo, 2), hi=round(lo + 0.2, 2), rho=rho * direction))
bins_df = pd.DataFrame(bin_rows)
ranges_df = pd.DataFrame(range_rows)
mono_df = pd.DataFrame(mono_rows)

# A5：飽和點
sat_rows = []
for s, m, tr in data:
    p, mc = tr["progress"], tr["mc"]
    div, _ = session_divider(s)
    row = dict(id=s["id"], garment=s["garment"], circuit="1MΩ" if div == 1_000_000 else "100kΩ")
    at = lambda k: (float(p[k]), float(mc[k]) if mc is not None else np.nan, float(m["t_h"].iloc[k])) if k is not None else (np.nan, np.nan, np.nan)
    row["open_p"], row["open_mc"], row["open_t"] = at(first_hold(m["ads_open"].to_numpy()))
    if div == 1_000_000:
        row["old_limit_p"], row["old_limit_mc"], _ = at(first_hold((m["ohm"] >= ohm_max(100_000)).to_numpy()))
    touch = sig_cache[s["id"]]["touch"][1]
    t0, t1 = np.nanmedian(touch[5:30]), np.nanmedian(touch[-30:])
    tn = (touch - t0) / (t1 - t0) if t1 != t0 else np.full_like(touch, np.nan)
    row["touch_flat_p"], row["touch_flat_mc"], _ = at(first_hold(np.nan_to_num(tn) >= 0.98))
    row["t_dry"] = tr["t_dry"]
    sat_rows.append(row)
sat_df = pd.DataFrame(sat_rows)

# ---------------------------------------------------------------------------
# A3：跨場一致性（同一件衣物留一場）
# ---------------------------------------------------------------------------
def cross_signal(sensor, sig):
    """跨場比較用的訊號。touch 與 log_ohm_rel 減去掛上後前 5 分鐘（有讀值的）中位數；log_ohm 用絕對值。"""
    base = "log_ohm" if sensor == "log_ohm_rel" else sensor
    raw, sm = sig[base]
    if sensor in ("touch", "log_ohm_rel"):
        fin = sm[np.isfinite(sm)]
        return sm - (np.median(fin[:5]) if len(fin) else np.nan)
    return sm


cross_rows = []
groups = {}
for i, (s, m, tr) in enumerate(data):
    groups.setdefault(s["garment"], []).append(i)
for garment, idx in groups.items():
    if len(idx) < 3:
        continue
    for sensor in ("log_ohm", "log_ohm_rel", "touch"):
        direction = SENSORS["log_ohm" if sensor == "log_ohm_rel" else sensor][1]
        for axis, edges in (("p", P_EDGES), ("mc", MC_EDGES)):
            for h in idx:
                tr_h = data[h][2]
                if axis == "mc" and tr_h["mc"] is None:
                    continue
                xs, ys = [], []
                for j in idx:
                    if j == h:
                        continue
                    trj = data[j][2]
                    y = trj["progress"] if axis == "p" else trj["mc"]
                    x = cross_signal(sensor, sig_cache[data[j][0]["id"]])
                    ok = np.isfinite(x) & np.isfinite(y)
                    xs.append(x[ok]); ys.append(y[ok])
                xs, ys = np.concatenate(xs), np.concatenate(ys)
                # 訊號 → 進度：電阻和 p 同向；touch 和 p 反向。對 MC 再反一次
                inc = (direction > 0) if axis == "p" else (direction < 0)
                iso = IsotonicRegression(increasing=inc, out_of_bounds="clip").fit(xs, ys)
                xh = cross_signal(sensor, sig_cache[data[h][0]["id"]])
                yh = tr_h["progress"] if axis == "p" else tr_h["mc"]
                ok = np.isfinite(xh) & np.isfinite(yh)
                pred = iso.predict(xh[ok])
                err = np.abs(pred - yh[ok])
                for lo, hi in zip(edges[:-1], edges[1:]):
                    sel = (yh[ok] >= lo) & (yh[ok] < hi)
                    if sel.sum() >= 3:
                        cross_rows.append(dict(garment=garment, sensor=sensor, axis=axis, held=data[h][0]["id"],
                                               lo=lo, hi=hi, mae=float(err[sel].mean()), n=int(sel.sum())))
cross_df = pd.DataFrame(cross_rows)

bins_df.to_csv(CSV_DIR / "sensor_bins.csv", index=False)
ranges_df.merge(sat_df, on=["id", "garment", "circuit"], how="left").to_csv(CSV_DIR / "sensor_ranges.csv", index=False)
cross_df.to_csv(CSV_DIR / "sensor_cross.csv", index=False)

# ---------------------------------------------------------------------------
# 終端摘要
# ---------------------------------------------------------------------------
def fmt_rng(lo, hi):
    return "—" if not np.isfinite(lo) else f"{lo:.2f}–{hi:.2f}"


print("A2 場內有效區間（以重量進度 p；最長連續有效格，允許中間 1 格例外）與雜訊")
print(f"{'場次':10} {'衣物':5} {'電路':6} | {'重量':>11} {'電阻':>11} {'touch':>11} | {'電阻雜訊':>7} {'touch雜訊':>8}")
for s, m, tr in data:
    r = ranges_df[(ranges_df.id == s["id"]) & (ranges_df.axis == "p")].set_index("sensor")
    print(f"{s['id']:10} {s['garment']:5} {r.loc['weight', 'circuit']:6} | "
          + " ".join(f"{fmt_rng(r.loc[k, 'lo'], r.loc[k, 'hi']):>11}" for k in SENSORS)
          + f" | {r.loc['log_ohm', 'noise']:7.3f} {r.loc['touch', 'noise']:8.0f}")

print("\nA2 以含水率 MC（布本身乾重已知的抹布、運動衫）")
print(f"{'場次':10} {'衣物':5} {'MC起點':>6} | {'重量':>11} {'電阻':>11} {'touch':>11}")
for s, m, tr in data:
    if tr["mc"] is None:
        continue
    r = ranges_df[(ranges_df.id == s["id"]) & (ranges_df.axis == "mc")].set_index("sensor")
    print(f"{s['id']:10} {s['garment']:5} {tr['mc'][3]:6.2f} | " + " ".join(f"{fmt_rng(r.loc[k, 'lo'], r.loc[k, 'hi']):>11}" for k in SENSORS))

print("\nA2 每格有效的場次比例（p，依衣物；只算有走到那一格的場次）")
for garment in data_g if (data_g := list(dict.fromkeys(s["garment"] for s, _, _ in data))) else []:
    for sensor in ("log_ohm", "touch"):
        sub = bins_df[(bins_df.garment == garment) & (bins_df.sensor == sensor) & (bins_df.axis == "p") & (bins_df.status != "")]
        frac = sub.groupby("lo")["status"].apply(lambda st: (st == "有效").mean())
        line = "".join("█" if f >= 0.67 else "▓" if f >= 0.34 else "░" if f > 0 else "·" for f in frac.reindex(P_EDGES[:-1]).astype(float).fillna(0.0))
        n = sub["id"].nunique()
        print(f"  {garment:5} {SENSORS[sensor][0]:12} ({n} 場) 0 {line} 1")
print("  █ ≥ 2/3 場有效  ▓ ≥ 1/3  ░ 有但少於 1/3  · 都沒有")

print("\nA3 跨場一致性（同衣物留一場，isotonic；各格 MAE 的平均，< 0.1 標 ✓）")
for (garment, sensor, axis), sub in cross_df.groupby(["garment", "sensor", "axis"]):
    g = sub.groupby("lo")["mae"].mean()
    unit = 0.1 if axis == "p" else 0.1
    cells = " ".join(f"{lo:.2f}:{v:.2f}{'✓' if v < unit else ''}" for lo, v in g.items())
    print(f"  {garment:5} {LABEL[sensor]:12} → {axis:2}  {cells}")

print("\nA4 單調性：Spearman（乘上預期方向）< 0.5 的視窗")
bad = mono_df[mono_df.rho < 0.5]
for (sid, sensor), sub in bad.groupby(["id", "sensor"]):
    print(f"  {sid:10} {SENSORS[sensor][0]:12} " + " ".join(f"{r.lo:.2f}–{r.hi:.2f}({r.rho:+.2f})" for r in sub.itertuples()))

print("\nA5 飽和點（進度 p / 含水率 MC）")
print(f"{'場次':10} {'衣物':5} {'電路':6} {'電阻開路':>13} {'超過3.18MΩ':>13} {'touch收平':>13}")
for r in sat_df.itertuples():
    f = lambda pv, mv: "—" if not np.isfinite(pv) else (f"{pv:.2f}" + (f"/{mv:.2f}" if np.isfinite(mv) else ""))
    print(f"{r.id:10} {r.garment:5} {r.circuit:6} {f(r.open_p, r.open_mc):>13} "
          f"{f(getattr(r, 'old_limit_p', np.nan), getattr(r, 'old_limit_mc', np.nan)):>13} {f(r.touch_flat_p, r.touch_flat_mc):>13}")

# ---------------------------------------------------------------------------
# 圖
# ---------------------------------------------------------------------------
COL = {"有效": "#2e9e5b", "反向": "#d1495b", "飽和": "#999999", "太平": "#f2f2f2"}

# A1 + A2：每場一列，左電阻、右 touch，有效格塗色
n = len(data)
fig, axes = plt.subplots(n, 2, figsize=(13, 2.1 * n), sharex=True)
for row, (s, m, tr) in zip(axes, data):
    p = tr["progress"]
    for ax, sensor in zip(row, ("log_ohm", "touch")):
        raw, sm = sig_cache[s["id"]][sensor]
        ax.plot(p, raw, color="#bbb", lw=0.5)
        ax.plot(p, sm, color="#2a6fdb", lw=1.2)
        sub = bins_df[(bins_df.id == s["id"]) & (bins_df.sensor == sensor) & (bins_df.axis == "p")]
        for r in sub.itertuples():
            if r.status in ("有效", "反向", "飽和"):
                ax.axvspan(r.lo, r.hi, color=COL[r.status], alpha=0.18, lw=0)
        ax.set_title(f"{s['id']}（{s['garment']}，{bins_df[bins_df.id == s['id']].circuit.iloc[0]}）{SENSORS[sensor][0]}", fontsize=9)
        ax.grid(alpha=0.3)
        ax.set_xlim(-0.02, 1.05)
for ax in axes[-1]:
    ax.set_xlabel("重量進度 p（綠：有效、紅：反向、灰：飽和）")
fig.tight_layout()
fig.savefig(DEBUG_DIR / "sensor_ranges.png", dpi=90)
plt.close(fig)

# 結果圖：上排「每場每段讀值有沒有在變」，下排「從別場學到的對照換到新的一場準不準」
ps.apply()
fig = plt.figure(figsize=(17, 11))
gs = fig.add_gridspec(2, 3, height_ratios=[1.25, 1], hspace=0.62, wspace=0.08)
cmap = ListedColormap([COL[k] for k in STATUS])
ids = [s["id"] for s, _, _ in data]
panel = {"weight": "重量", "log_ohm": "電阻", "touch": "touch（電容）"}
for k, sensor in enumerate(SENSORS):
    ax = fig.add_subplot(gs[0, k])
    sub = bins_df[(bins_df.sensor == sensor) & (bins_df.axis == "p")]
    mat = np.full((n, len(P_EDGES) - 1), np.nan)
    for r in sub.itertuples():
        if r.status:
            mat[ids.index(r.id), int(round(r.lo / 0.05))] = STATUS.index(r.status)
    ax.imshow(mat, cmap=cmap, vmin=-0.5, vmax=3.5, aspect="auto", extent=(0, 1, n, 0))
    for y in range(1, n):
        ax.axhline(y, color="white", lw=1.5)
    ax.set_yticks(np.arange(n) + 0.5, [f"{s['id'].split('_')[0]} {s['garment']}" for s, _, _ in data] if k == 0 else [])
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1], ["0\n剛掛上", "0.25", "0.5", "0.75", "1\n乾"])
    ax.grid(False)
    ax.set_title(panel[sensor])
    ax.set_xlabel("乾燥進度 p（用重量算）")
from matplotlib.patches import Patch  # noqa: E402
desc = {"有效": "有效：變化 ≥ 雜訊 2 倍，方向對", "反向": "反向：變化夠大但方向相反", "飽和": "飽和：超出量程（開路）",
        "太平": "太平：變化 < 雜訊 2 倍"}
fig.legend(handles=[Patch(facecolor=COL[s], edgecolor="#cccccc", label=desc[s]) for s in ["有效", "反向", "飽和", "太平"]],
           loc="upper left", bbox_to_anchor=(0.12, 0.455), ncol=4, fontsize=9.5)
ax = fig.add_subplot(gs[1, :])
labels, mat = [], []
for (garment, sensor), sub in cross_df[cross_df.axis == "p"].groupby(["garment", "sensor"]):
    g = sub.groupby("lo")["mae"].mean().reindex(P_EDGES[:-1])
    labels.append(f"{garment}：{LABEL[sensor].replace(' log10(Ω)', '（絕對值）')}")
    mat.append(g.to_numpy())
im = ax.imshow(np.array(mat), cmap="Reds", vmin=0, vmax=0.3, aspect="auto", extent=(0, 1, len(mat), 0))
for i, row in enumerate(mat):
    for j, v in enumerate(row):
        if np.isfinite(v):
            ax.text(j * 0.05 + 0.025, i + 0.5, f"{v:.2f}".lstrip("0"), ha="center", va="center", fontsize=8,
                    color="white" if v > 0.2 else ps.TEXT, weight="bold" if v < 0.1 else "normal")
for y in range(1, len(mat)):
    ax.axhline(y, color="white", lw=2 if y == 3 else 1)
ax.set_yticks(np.arange(len(mat)) + 0.5, labels)
ax.set_xticks(np.arange(0, 1.01, 0.1))
ax.grid(False)
ax.set_xlabel("乾燥進度 p")
ax.set_title("從同一件衣物的其他場學「讀值 → 進度」的對照，預測被留下那場：格子裡是進度的平均誤差（0.1 = 差 10% 進度；粗體 < 0.1）")
cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01)
cb.set_label("進度誤差")
ps.titles(fig, "實驗 A 每個感測器在乾燥的哪一段看得出進度？",
          "上排：每列一場，每格是 0.05 的乾燥進度，看這段期間讀值的變化有沒有大於雜訊。重量全程有效（進度本來就由重量定義，是對照）；\n"
          "電阻多數場次前段幾乎不動，p ≈ 0.75–0.9 才開始有效；touch 約從 0.45 起有效，但剛掛上常反向。"
          "下排：電阻要「減去掛上時」才能跨場用，抹布在 p ≥ 0.85、運動衫在 p ≥ 0.4 大多誤差 ≤ 0.15。")
fig.subplots_adjust(left=0.12, right=0.97, bottom=0.06, top=1 - fig._header_pt / (fig.get_figheight() * 72) - 0.02)
fig.savefig(OUT_DIR / "A_sensor_ranges.png", dpi=110)
plt.close(fig)

# 訊號 vs 含水率（布本身乾重已知的衣物），是之後「log Ω → MC」對照曲線的雛形
garments = [g for g in groups if data[groups[g][0]][2]["mc"] is not None]
fig, axes = plt.subplots(len(garments), 2, figsize=(12, 3.8 * len(garments)), squeeze=False)
for row, garment in zip(axes, garments):
    for ax, sensor in zip(row, ("log_ohm", "touch")):
        for i in groups[garment]:
            s, m, tr = data[i]
            x = cross_signal(sensor, sig_cache[s["id"]])
            ax.plot(tr["mc"], x, lw=1.2, label=s["id"])
        ax.set_xlabel("含水率 MC（水 ÷ 布本身乾重）")
        ax.set_ylabel(SENSORS[sensor][0] + ("（減去掛上時）" if sensor == "touch" else ""))
        ax.set_title(f"{garment}：{SENSORS[sensor][0]} vs MC", fontsize=10)
        ax.invert_xaxis()
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7)
fig.tight_layout()
fig.savefig(DEBUG_DIR / "sensor_vs_mc.png", dpi=100)
plt.close(fig)
print(OUT_DIR / "A_sensor_ranges.png")
for f in ("sensor_ranges.csv", "sensor_bins.csv", "sensor_cross.csv"):
    print(CSV_DIR / f)
print(f"除錯圖：{DEBUG_DIR / 'sensor_ranges.png'}、{DEBUG_DIR / 'sensor_vs_mc.png'}")
