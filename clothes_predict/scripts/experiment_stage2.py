"""實驗 B2–B6（第二階段）：只用 EKF 和 B1 選出的最佳 ML（out/csv/best_ml.json）。

    uv run python scripts/experiment_stage2.py              # 全部
    uv run python scripts/experiment_stage2.py --only B2,B5 # 只跑部分

B2 量乾重的價值：(a) N0 vs N1 逐場配對（8 場）；(b) H 情境乾重來源：歷史乾平台 vs 實測 vs 不用乾重
B3 乾重輸入誤差：N1 的 wd 故意偏 −10、−5、0、+5、+10 g；並列出「實測推估乾重 − 實際平台」
B4 紀錄筆數：H 只給 k 場同衣物紀錄（所有組合取平均），ML 訓練集 = 其他衣物 + 這 k 場；k = 0 為 N0／N1
B5 特徵：(a) permutation importance（三種情境）；(b) 依組累加 重量 → +衣物資料 → +電阻 → +電容 → +溫濕度（H、N1）
B6 溫濕度：(a) 等速期速率（除以同衣物平均）對 VPD；(b) EKF vs EKF+速率歷史 vs EKF+VPD；(c) ML 見 B5(b)；
           (d) 都另列排除 S1（沒有溫濕度）
ML 在第二階段只跑 seed 0（seed 的影響在 B1 已經看過，≤ 0.04 h）。
比較一律逐場配對、bootstrap 95% 信賴區間（evaluate.paired_vs），信賴區間不含 0 才算有差。

輸出：out/B2_dry_weight.png、B3_dry_error.png、B4_history.png、B5_features.png、B6_climate.png；數字在 out/csv/
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from clothes_predict import ml  # noqa: E402

ml.ensure_openmp()

import argparse  # noqa: E402
import itertools  # noqa: E402
import json  # noqa: E402

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from clothes_predict.ekf import EKF  # noqa: E402

from clothes_predict import evaluate  # noqa: E402
from clothes_predict import plotstyle as ps  # noqa: E402
from clothes_predict.data import CSV_DIR, OUT_DIR  # noqa: E402
from clothes_predict.evaluate import SCENARIO_NAMES, SCENARIOS, paired_vs, session_metrics  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--only", default="B2,B3,B4,B5,B6")
ONLY = set(ap.parse_args().only.split(","))

ps.apply()
CSV_DIR.mkdir(parents=True, exist_ok=True)
data = evaluate.all_sessions()
BEST = json.loads((CSV_DIR / "best_ml.json").read_text())["best"]
ID = {d[0]["id"]: i for i, d in enumerate(data)}
CLIMATE_C = "#ec4647"                       # 溫濕度（類別色 8）
SC_C = {"H": "#00b894", "N1": "#6a4ce2"}    # 情境（類別色 3、7），和方法的藍／橘分開
FEATURE_LABEL = {
    "elapsed_h": "已晾時間", "loss_g": "已失水量", "slope30": "近 30 分斜率", "slope60": "近 60 分斜率",
    "slope_ratio": "斜率比（變慢程度）", "mean_rate": "平均速率", "wind": "風（重量抖動）",
    "prior_loss": "先驗失水量", "rem_over_rate": "剩餘先驗失水 ÷ 速率", "rem_wd": "目前重量 − 乾重", "has_wd": "有沒有乾重",
    "log_ohm": "電阻", "dlog_ohm": "電阻比掛上時升多少", "ohm_high": "電阻 > 3.18 MΩ", "ads_dry": "電阻 > 8.4 MΩ",
    "touch_drop": "touch 下降量", "temp": "溫度", "humi": "濕度", "vpd": "VPD", "vpd_x_rate": "速率 ÷ VPD",
}
print(f"第二階段：EKF + {BEST}（B1 選出）")


def ekf(rate="global"):
    return lambda p: EKF(p, "twophase", "inflate", True, rate)


def per_ekf(scenario, rate="global", fold_opts=None, tests=None):
    res = evaluate.replay(ekf(rate), data, scenario, fold_opts=fold_opts, tests=tests)
    return [session_metrics(r) for r in res]


def per_ml(folds, feats=ml.FEATURES):
    return [session_metrics(ml.run_fold(data, f, BEST, 0, feats)[0]) for f in folds]


def folds_of(scenario, **opts):
    return [evaluate.fold(data, i, scenario, **opts) for i in evaluate.test_indices(data, scenario)]


def mean(per):
    return float(np.mean([p["eta_mae"] for p in per]))


def fmt(pv):
    return f"{pv['wins']}/{pv['n']}，{pv['mean_diff']:+.2f} [{pv['ci_lo']:+.2f}, {pv['ci_hi']:+.2f}]，{pv['verdict']}"


def by_id(per):
    return {p["id"]: p["eta_mae"] for p in per}


def short(sid):
    return sid.split("_")[0]


# ---------------------------------------------------------------------------
# B2 量乾重的價值
# ---------------------------------------------------------------------------
if "B2" in ONLY:
    print("\n==== B2 量乾重的價值 ====")
    tests = evaluate.test_indices(data, "N1")
    r = {}
    r[("EKF", "N0")] = per_ekf("N0", tests=tests)
    r[("EKF", "N1")] = per_ekf("N1")
    r[(BEST, "N0")] = per_ml([evaluate.fold(data, i, "N0") for i in tests])
    r[(BEST, "N1")] = per_ml(folds_of("N1"))
    print("(a) 新衣物：N1（有量乾重）vs N0（沒量），8 場")
    rows = []
    for m in ("EKF", BEST):
        pv = paired_vs(r[(m, "N1")], r[(m, "N0")])
        print(f"  {m:6} N0 {mean(r[(m, 'N0')]):5.2f} → N1 {mean(r[(m, 'N1')]):5.2f}   N1 − N0：{fmt(pv)}")
        rows.append(dict(part="a", method=m, base="N0", variant="N1", base_mae=mean(r[(m, "N0")]),
                         variant_mae=mean(r[(m, "N1")]), **pv))
    print("(b) 有紀錄（H）：乾重先驗來源，8 場（對照 = 歷史乾平台）")
    for src in ("history", "measured", "none"):
        r[("EKF", "H", src)] = per_ekf("H", fold_opts=dict(wd_source=src))
        r[(BEST, "H", src)] = per_ml(folds_of("H", wd_source=src))
    label = {"history": "歷史乾平台", "measured": "實測乾重", "none": "不用乾重"}
    for m in ("EKF", BEST):
        base = r[(m, "H", "history")]
        print(f"  {m:6} 歷史乾平台 {mean(base):5.2f}", end="")
        for src in ("measured", "none"):
            pv = paired_vs(r[(m, "H", src)], base)
            print(f"   {label[src]} {mean(r[(m, 'H', src)]):5.2f}（{fmt(pv)}）", end="")
            rows.append(dict(part="b", method=m, base="history", variant=src, base_mae=mean(base),
                             variant_mae=mean(r[(m, "H", src)]), **pv))
        print()
    pd.DataFrame(rows).to_csv(CSV_DIR / "B2_dry_weight.csv", index=False)

    # 圖：(1)(2) 每場「沒量 → 有量」的啞鈴圖，EKF、ML 各一格；(3) 有紀錄時三種乾重來源
    fig, axes = plt.subplots(1, 3, figsize=(16, 5), gridspec_kw=dict(width_ratios=[1, 1, 1.1]))
    ids = [data[i][0]["id"] for i in tests]
    for ax, (m, c) in zip(axes[:2], (("EKF", ps.EKF), (BEST, ps.ML))):
        n0, n1 = by_id(r[(m, "N0")]), by_id(r[(m, "N1")])
        for y, sid in enumerate(ids[::-1]):
            ax.plot([n0[sid], n1[sid]], [y, y], color="#d0d0d0", lw=2.5, zorder=1, solid_capstyle="round")
            ax.scatter(n0[sid], y, s=55, facecolor="white", edgecolor=c, lw=1.8, zorder=2)
            ax.scatter(n1[sid], y, s=55, color=c, zorder=3)
        ax.set_yticks(range(len(ids)), [f"{short(s)} {data[ID[s]][0]['garment']}" for s in ids[::-1]])
        ax.set_xlim(0, 18.5)
        ax.grid(axis="y", visible=False)
        pv = paired_vs(r[(m, "N1")], r[(m, "N0")])
        ax.set_title(f"新衣物：{m}\n平均 {mean(r[(m, 'N0')]):.2f} → {mean(r[(m, 'N1')]):.2f} h（{pv['verdict']}）")
        ax.set_xlabel("ETA 誤差（小時）")
        ax.scatter([], [], s=55, facecolor="white", edgecolor=c, lw=1.8, label="沒量乾重")
        ax.scatter([], [], s=55, color=c, label="掛之前先秤乾重")
        ax.legend(loc="lower right")
    ax = axes[2]
    srcs, YMAX = ["history", "measured", "none"], 8
    for k, (m, c) in enumerate((("EKF", ps.EKF), (BEST, ps.ML))):
        xs = np.arange(3) + (k - 0.5) * 0.38
        means = [mean(r[(m, "H", s)]) for s in srcs]
        ax.bar(xs, means, 0.36, color=c, label=m)
        for xi, s, mu in zip(xs, srcs, means):
            v = np.array([p["eta_mae"] for p in r[(m, "H", s)]])
            ax.scatter(np.full(len(v), xi), np.minimum(v, YMAX), s=10, color=ps.TEXT, zorder=3, lw=0, alpha=0.7)
            ax.text(xi, min(mu, YMAX) + 0.15, f"{mu:.2f}", ha="center", fontsize=8.5, zorder=4,
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.85))
            for big in v[v > YMAX]:
                ax.annotate(f"{big:.0f} h ↑", (xi, YMAX), xytext=(4, -2), textcoords="offset points", fontsize=8)
    ax.set_xticks(np.arange(3), [label[s] for s in srcs])
    ax.set_ylim(0, YMAX + 0.4)
    ax.set_ylabel("ETA 誤差（小時；長條 = 平均，點 = 每場）")
    ax.grid(axis="x", visible=False)
    ax.set_title("有紀錄的衣物：乾重先驗從哪來\n（8 場）")
    ax.legend(loc="upper left")
    ps.titles(fig, "B2 掛之前先秤乾重有沒有用？",
              "新衣物：EKF 8 場全部改善（空心 → 實心），隨機森林本來就不太依賴乾重。\n"
              "有紀錄的衣物：用過去的乾平台和實測乾重一樣好，不需要再秤；但 EKF 完全不用乾重就會壞掉（S9 22 h）。")
    ps.save(fig, OUT_DIR / "B2_dry_weight.png")

# ---------------------------------------------------------------------------
# B3 乾重輸入誤差
# ---------------------------------------------------------------------------
if "B3" in ONLY:
    print("\n==== B3 乾重輸入誤差（N1，8 場）====")
    print("實測推估乾重 − 實際平台（g）：", end="")
    gaps = {}
    for i in evaluate.test_indices(data, "N1"):
        p = evaluate.fold(data, i, "N1")["profile"]
        gaps[data[i][0]["id"]] = p["wd"] - data[i][2]["w_end"]
    print("  ".join(f"{short(k)} {v:+.1f}" for k, v in gaps.items()))
    print(f"  平均 {np.mean(list(gaps.values())):+.1f} g，標準差 {np.std(list(gaps.values())):.1f} g（profile 用 sd = 6 g）")
    shifts = [-10, -5, 0, 5, 10]
    base_folds = folds_of("N1")
    models = [ml.train_fold(data, f, BEST, 0) for f in base_folds]   # 訓練資料不受偏移影響，每折訓練一次
    rows = []
    res = {"EKF": {}, BEST: {}}
    for sh in shifts:
        res["EKF"][sh] = per_ekf("N1", fold_opts=dict(wd_shift=sh))
        per = []
        for f0, model in zip(base_folds, models):
            f = evaluate.fold(data, f0["test"], "N1", wd_shift=sh)
            X, ks = ml.test_rows(data, f)
            per.append(session_metrics(ml.result_from_pred(data, f, ks, model.predict(X))))
        res[BEST][sh] = per
    for m in ("EKF", BEST):
        print(f"  {m:6} " + "  ".join(f"{sh:+d} g：{mean(res[m][sh]):5.2f}" for sh in shifts))
        for sh in shifts:
            pv = paired_vs(res[m][sh], res[m][0]) if sh else None
            rows.append(dict(method=m, shift_g=sh, eta_mae=mean(res[m][sh]),
                             **({f"vs0_{k}": v for k, v in pv.items()} if pv else {})))
            if sh:
                print(f"         {sh:+d} g vs 0：{fmt(pv)}")
    pd.DataFrame(rows).to_csv(CSV_DIR / "B3_dry_error.csv", index=False)
    pd.DataFrame([dict(id=k, gap_g=v) for k, v in gaps.items()]).to_csv(CSV_DIR / "B3_dry_gap.csv", index=False)

    # 圖：(1) 故意把乾重偏移後的平均誤差；(2) 實際的輸入誤差
    fig, axes = plt.subplots(1, 2, figsize=(14, 4.8), gridspec_kw=dict(width_ratios=[1.2, 1]))
    ax = axes[0]
    ax.axvspan(-6, 6, color="#f3f3f3", zorder=0)
    ax.text(0, 0.15, "實際輸入誤差的範圍（±6 g）", ha="center", fontsize=8.5, color=ps.TEXT2)
    sig = {(row["method"], row["shift_g"]): row.get("vs0_verdict") for row in rows}
    curves = {m: [mean(res[m][sh]) for sh in shifts] for m in ("EKF", BEST)}
    for m, c in (("EKF", ps.EKF), (BEST, ps.ML)):
        ys = curves[m]
        other = curves[BEST if m == "EKF" else "EKF"]
        ax.plot(shifts, ys, color=c, lw=2.2, marker="o", ms=7, label=m)
        for sh, yv, ov in zip(shifts, ys, other):
            mark = " *" if sig.get((m, sh)) in ("較好", "較差") else ""
            above = yv >= ov       # 兩條線靠近時，高的標上面、低的標下面
            ax.text(sh, yv + (0.08 if above else -0.1), f"{yv:.2f}{mark}", ha="center",
                    va="bottom" if above else "top", fontsize=8.5, color=c)
    ax.set_xticks(shifts, ["偏輕 10 g", "偏輕 5 g", "正確", "偏重 5 g", "偏重 10 g"])
    ax.set_ylim(0, 3)
    ax.set_ylabel("ETA 誤差（小時，8 場平均）")
    ax.set_title("故意把輸入的乾重偏移（* = 和「正確」相比有顯著差異）")
    ax.legend(loc="upper right")
    ax = axes[1]
    ax.axhspan(-6, 6, color="#f3f3f3", zorder=0)
    ax.bar([f"{short(k)}\n{data[ID[k]][0]['garment']}" for k in gaps], list(gaps.values()), 0.6, color=ps.OTHER_DARK)
    for i, v in enumerate(gaps.values()):
        ax.text(i, v + (0.4 if v >= 0 else -0.9), f"{v:+.1f}", ha="center", fontsize=8.5)
    ax.axhline(0, color=ps.TEXT2, lw=0.8)
    ax.set_ylabel("推估乾重 − 實際乾平台（g）")
    ax.grid(axis="x", visible=False)
    ax.set_title("實際的輸入誤差：夾子重量用另一件衣物的值 + 空勾漂移")
    ps.titles(fig, "B3 乾重秤不準會怎樣？",
              "EKF 怕乾重偏輕（以為水比較多 → 預測太晚），偏輕 5 g 就顯著變差；偏重 10 g 以內沒影響。隨機森林幾乎不受影響。\n"
              "實際誤差多在 ±6 g 內，只有 S7 偏重 11 g（偏重那側 EKF 不怕）→ 實務上寧可秤偏重，例如連夾子一起秤。")
    ps.save(fig, OUT_DIR / "B3_dry_error.png")

# ---------------------------------------------------------------------------
# B4 紀錄筆數
# ---------------------------------------------------------------------------
if "B4" in ONLY:
    print("\n==== B4 紀錄筆數 k（H 只給 k 場同衣物紀錄，所有組合取平均）====")
    rows = []
    for i in evaluate.test_indices(data, "H"):
        s = data[i][0]
        same = [j for j, d in enumerate(data) if j != i and d[0]["garment"] == s["garment"]]
        for k in range(1, len(same) + 1):
            for hist in itertools.combinations(same, k):
                f = evaluate.fold(data, i, "H", history=list(hist))
                e = session_metrics(evaluate.replay(ekf(), data, "H", tests=[i], fold_opts=dict(history=list(hist)))[0])
                mm = session_metrics(ml.run_fold(data, f, BEST, 0)[0])
                rows.append(dict(id=s["id"], garment=s["garment"], k=k, hist="+".join(short(data[j][0]["id"]) for j in hist),
                                 ekf=e["eta_mae"], ml=mm["eta_mae"]))
    for sc in ("N0", "N1"):     # k = 0
        e = by_id(per_ekf(sc, tests=evaluate.test_indices(data, "H")))
        mm = by_id(per_ml([evaluate.fold(data, i, sc) for i in evaluate.test_indices(data, "H")]))
        for sid in e:
            rows.append(dict(id=sid, garment=data[ID[sid]][0]["garment"], k=0, hist=sc, ekf=e[sid], ml=mm[sid]))
    df = pd.DataFrame(rows)
    df.to_csv(CSV_DIR / "B4_history.csv", index=False)
    # 每場先對組合取平均，再對場次平均
    df["src"] = df["hist"].where(df.k == 0, "H")
    agg = df.groupby(["garment", "k", "src", "id"])[["ekf", "ml"]].mean().reset_index()
    agg = agg.groupby(["garment", "k", "src"])[["ekf", "ml"]].mean().reset_index()
    agg["label"] = np.where(agg.k == 0, agg.src, agg.k.astype(str))
    print(agg[["garment", "label", "ekf", "ml"]].rename(columns=dict(label="k", ml=BEST)).round(2).to_string(index=False))

    # 圖：每件衣物一格，x 軸是「這件衣物知道多少」：新衣物沒量 → 有量乾重 → 有 1、2… 筆紀錄
    YMAX = 6
    fig, axes = plt.subplots(1, 2, figsize=(15, 5), gridspec_kw=dict(width_ratios=[6, 4]), sharey=True)
    for ax, g in zip(axes, ["抹布", "運動衫"]):
        a = agg[agg.garment == g]
        cats = [("N0", "新衣物\n沒量"), ("N1", "新衣物\n有量乾重")] + [(str(k), f"{k} 筆紀錄") for k in sorted(a[a.k > 0].k)]
        x = np.arange(len(cats))
        for j, (col, m, c) in enumerate((("ekf", "EKF", ps.EKF), ("ml", BEST, ps.ML))):
            vals = [float(a[a.label == key][col].iloc[0]) for key, _ in cats]
            xs = x + (j - 0.5) * 0.38
            ax.bar(xs, np.minimum(vals, YMAX), 0.36, color=c, label=m)
            for xi, v in zip(xs, vals):
                ax.text(xi, min(v, YMAX) + 0.08, f"{v:.1f}" + (" ↑" if v > YMAX else ""), ha="center", fontsize=8.5)
        ax.axvline(1.5, color="#cccccc", lw=1, ls="--")
        ax.text(0.5, YMAX + 0.05, "新衣物", ha="center", fontsize=9, color=ps.TEXT2)
        ax.text((len(cats) + 1.5) / 2, YMAX + 0.05, "有同一件衣物的紀錄", ha="center", fontsize=9, color=ps.TEXT2)
        ax.set_xticks(x, [c for _, c in cats])
        ax.set_ylim(0, YMAX + 0.4)
        ax.grid(axis="x", visible=False)
        n_sess = sum(d[0]["garment"] == g for d in data)
        ax.set_title(f"{g}（{n_sess} 場輪流當測試場；k 筆紀錄的所有組合取平均）")
    axes[0].set_ylabel("ETA 誤差（小時）")
    axes[0].legend(loc="upper right")
    ps.titles(fig, "B4 要晾過幾次，預測才會準？",
              "EKF：有乾重（先秤，或晾過 1 次）就準，之後再多紀錄也沒有改善；沒量又沒紀錄時誤差很大（抹布 13.9 h）。\n"
              "隨機森林：運動衫隨紀錄變好，抹布反而變差（多了開風扇的 S4 等特殊場次），場次太少看不出規律。")
    ps.save(fig, OUT_DIR / "B4_history.png")

# ---------------------------------------------------------------------------
# B5 特徵重要度與特徵組消融
# ---------------------------------------------------------------------------
if "B5" in ONLY:
    print(f"\n==== B5 特徵（{BEST}）====")
    imp_rows = []
    for sc in SCENARIOS:
        for f in folds_of(sc):
            _, model, X, ks = ml.run_fold(data, f, BEST, 0)
            imp = ml.permutation_importance(data, f, model, X, ks)
            imp_rows.append(dict(scenario=sc, id=f["profile"]["id"], **imp))
    imp = pd.DataFrame(imp_rows)
    imp.to_csv(CSV_DIR / "B5_importance.csv", index=False)
    mean_imp = imp.groupby("scenario")[ml.FEATURES].mean().T[list(SCENARIOS)]
    mean_imp["平均"] = mean_imp.mean(axis=1)
    mean_imp = mean_imp.sort_values("平均", ascending=False)
    print("(a) permutation importance：打亂該特徵後 ETA MAE 增加多少（小時，各場平均）")
    print(mean_imp.round(3).to_string())

    print("(b) 依組累加特徵（每一步和上一步配對比較）")
    grp_rows, grp_per = [], {}
    for sc in ("H", "N1"):
        folds = folds_of(sc)
        feats, prev = [], None
        for g in ml.GROUP_ORDER:
            feats = feats + ml.GROUPS[g]
            per = per_ml(folds, feats)
            grp_per[(sc, g)] = per
            pv = paired_vs(per, prev) if prev else None
            print(f"  {sc} +{g:5} {mean(per):5.2f}" + (f"   vs 上一步：{fmt(pv)}" if pv else ""))
            grp_rows.append(dict(scenario=sc, group=g, n_features=len(feats), eta_mae=mean(per),
                                 **({f"vs_prev_{k}": v for k, v in pv.items()} if pv else {})))
            prev = per
        # 排除 S1（沒有溫濕度）時溫濕度那一步
        a = [p for p in grp_per[(sc, "溫濕度")] if p["id"] != "S1_1114"]
        b = [p for p in grp_per[(sc, "電容")] if p["id"] != "S1_1114"]
        pv = paired_vs(a, b)
        print(f"  {sc} +溫濕度（排除 S1）：{mean(b):5.2f} → {mean(a):5.2f}   {fmt(pv)}")
        grp_rows.append(dict(scenario=sc, group="溫濕度（排除 S1）", eta_mae=mean(a), **{f"vs_prev_{k}": v for k, v in pv.items()}))
    pd.DataFrame(grp_rows).to_csv(CSV_DIR / "B5_feature_groups.csv", index=False)

    # 圖：(1)(2)(3) 每個情境一格的 permutation importance；(4) 依組累加特徵
    show = [f for f in mean_imp.index if mean_imp.loc[f, list(SCENARIOS)].abs().max() >= 0.01 or f in ml.GROUPS["溫濕度"]]
    show = show[::-1]
    group_of = {f: g for g, fs in ml.GROUPS.items() for f in fs}
    fig, axes = plt.subplots(1, 4, figsize=(18, 6), gridspec_kw=dict(width_ratios=[1, 1, 1, 1.25]))
    lo = min(-0.07, float(mean_imp.loc[show, list(SCENARIOS)].min().min()) - 0.02)
    hi = float(mean_imp.loc[show, list(SCENARIOS)].max().max()) + 0.05
    for k, (ax, sc) in enumerate(zip(axes[:3], SCENARIOS)):
        vals = mean_imp.loc[show, sc]
        colors = [CLIMATE_C if group_of[f] == "溫濕度" else ps.OTHER_DARK for f in show]
        ax.barh(range(len(show)), vals, 0.65, color=colors)
        ax.axvline(0, color=ps.TEXT2, lw=0.8)
        ax.set_yticks(range(len(show)), [FEATURE_LABEL.get(f, f) for f in show] if k == 0 else [])
        ax.set_xlim(lo, hi)
        ax.grid(axis="y", visible=False)
        ax.set_title(f"{sc} {SCENARIO_NAMES[sc]}")
        ax.set_xlabel("打亂後誤差增加（小時）")
    from matplotlib.patches import Patch
    axes[0].legend(handles=[Patch(color=CLIMATE_C, label="溫濕度"), Patch(color=ps.OTHER_DARK, label="其他特徵")],
                   loc="lower right")
    ax = axes[3]
    steps = ["只有重量"] + [f"+{g}" for g in ml.GROUP_ORDER[1:]]
    curves = {sc: [mean(grp_per[(sc, g)]) for g in ml.GROUP_ORDER] for sc in ("H", "N1")}
    for sc in ("H", "N1"):
        ys, other, c = curves[sc], curves["N1" if sc == "H" else "H"], SC_C[sc]
        ax.plot(range(len(steps)), ys, color=c, lw=2.2, marker="o", ms=7, label=f"{sc} {SCENARIO_NAMES[sc]}")
        for i, (yv, ov) in enumerate(zip(ys, other)):
            above = yv >= ov
            ax.text(i, yv + (0.07 if above else -0.08), f"{yv:.2f}", ha="center", va="bottom" if above else "top",
                    fontsize=8.5, color=c)
    ax.set_xticks(range(len(steps)), steps)
    ax.set_ylim(0, 3)
    ax.set_ylabel("ETA 誤差（小時）")
    ax.set_title("依組累加特徵（每一步和上一步都差異不明顯）")
    ax.legend(loc="lower left")
    ps.titles(fig, f"B5 {BEST} 靠哪些資訊預測？溫濕度有沒有用？",
              "左三格：把某個特徵在測試場打亂，誤差增加越多代表越依賴它。最重要的是「目前重量離乾重還差多少」；沒有乾重（N0）時改靠電阻。\n"
              "溫濕度（紅）的重要度都 ≈ 0；右圖加入溫濕度後誤差反而略升約 0.1 h（不顯著）。只有 8–10 場，特徵越多越容易學到雜訊。")
    ps.save(fig, OUT_DIR / "B5_features.png")

# ---------------------------------------------------------------------------
# B6 溫濕度
# ---------------------------------------------------------------------------
if "B6" in ONLY:
    print("\n==== B6 溫濕度 ====")
    rows = []
    for s, m, tr in data:
        same = [d[2]["rate"] for d in data if d[0]["garment"] == s["garment"]]
        rows.append(dict(id=s["id"], garment=s["garment"], rate=tr["rate"], vpd=tr["vpd"],
                         rate_rel=tr["rate"] / np.mean(same), n_same=len(same)))
    rv = pd.DataFrame(rows)
    rv.to_csv(CSV_DIR / "B6_rate_vpd.csv", index=False)
    sel = rv[(rv.n_same >= 2) & np.isfinite(rv.vpd)]
    sel = sel.assign(vpd_rel=sel.vpd / sel.groupby("garment").vpd.transform("mean"))
    corr = float(np.corrcoef(np.log(sel.vpd_rel), np.log(sel.rate_rel))[0, 1])
    slope = float(np.polyfit(np.log(sel.vpd_rel), np.log(sel.rate_rel), 1)[0])
    print(f"(a) 同衣物內：log(速率比) 對 log(VPD 比)，{len(sel)} 場（排除 S1、只有 1 場的衣物）："
          f"相關係數 {corr:+.2f}，斜率 {slope:+.2f}（Dalton 定律預期 +1）")
    print("    " + "  ".join(f"{short(r.id)} 速率比 {r.rate_rel:.2f} VPD {r.vpd:.2f}" for r in sel.itertuples()))

    print("(b) EKF 速率初值：global（固定 7.6 g/h）vs hist（過去速率）vs hist_vpd（過去速率 × VPD 比）")
    ek = {}
    res_rows = []
    for sc in SCENARIOS:
        for rate in ("global", "hist", "hist_vpd"):
            ek[(sc, rate)] = per_ekf(sc, rate)
        base = ek[(sc, "global")]
        line = f"  {sc:3} global {mean(base):5.2f}"
        for rate in ("hist", "hist_vpd"):
            pv = paired_vs(ek[(sc, rate)], base)
            line += f"   {rate} {mean(ek[(sc, rate)]):5.2f}（{fmt(pv)}）"
            res_rows.append(dict(scenario=sc, variant=rate, base_mae=mean(base), eta_mae=mean(ek[(sc, rate)]),
                                 **{f"vs_global_{k}": v for k, v in pv.items()}))
        pv = paired_vs(ek[(sc, "hist_vpd")], ek[(sc, "hist")])
        line += f"   hist_vpd vs hist：{fmt(pv)}"
        res_rows.append(dict(scenario=sc, variant="hist_vpd vs hist", **{f"vs_global_{k}": v for k, v in pv.items()}))
        print(line)
        # (d) 排除 S1
        a = [p for p in ek[(sc, "hist_vpd")] if p["id"] != "S1_1114"]
        b = [p for p in ek[(sc, "hist")] if p["id"] != "S1_1114"]
        pv = paired_vs(a, b)
        print(f"      排除 S1：hist {mean(b):5.2f} → hist_vpd {mean(a):5.2f}（{fmt(pv)}）")
        res_rows.append(dict(scenario=sc, variant="hist_vpd vs hist（排除 S1）", **{f"vs_global_{k}": v for k, v in pv.items()}))
    pd.DataFrame(res_rows).to_csv(CSV_DIR / "B6_ekf_rate.csv", index=False)
    print("(c) ML 加溫濕度：見 B5(b) 最後一步")

    # 圖：(1) 速率比 vs VPD 比；(2) EKF 加入速率先驗後的誤差變化（和固定速率比，含 95% CI）
    fig, axes = plt.subplots(1, 2, figsize=(15, 5.2), gridspec_kw=dict(width_ratios=[1.1, 1]))
    ax = axes[0]
    for g, mk, c in (("抹布", "o", SC_C["H"]), ("運動衫", "s", SC_C["N1"])):
        a = sel[sel.garment == g]
        ax.scatter(a.vpd_rel, a.rate_rel, marker=mk, s=70, color=c, label=g, zorder=3, edgecolor="white", lw=1.5)
        for rr in a.itertuples():
            ax.annotate(short(rr.id), (rr.vpd_rel, rr.rate_rel), fontsize=9, xytext=(6, 2), textcoords="offset points")
    xs = np.linspace(0.8, 1.22, 10)
    ax.plot(xs, xs, color=ps.TEXT2, lw=1, ls="--", label="理論：速率和 VPD 成正比")
    ax.set_xlabel("這場的 VPD ÷ 同一件衣物的平均 VPD（越大 = 空氣越乾）")
    ax.set_ylabel("這場的等速期速率 ÷ 同一件衣物的平均速率")
    ax.set_title(f"同一件衣物：空氣越乾，乾得越快嗎？（{len(sel)} 場，相關係數 {corr:+.2f}，斜率 {slope:+.2f}）")
    ax.legend(loc="upper left")
    ax = axes[1]
    variants = [("hist", "過去速率"), ("hist_vpd", "過去速率 × VPD 比")]
    cols = {"hist": "#9a9a9a", "hist_vpd": CLIMATE_C}
    df6 = pd.DataFrame(res_rows)
    for j, (v, lab) in enumerate(variants):
        sub = df6[df6.variant == v].set_index("scenario").loc[list(SCENARIOS)]
        x = np.arange(3) + (j - 0.5) * 0.25
        ax.errorbar(x, sub.vs_global_mean_diff, yerr=[sub.vs_global_mean_diff - sub.vs_global_ci_lo,
                                                     sub.vs_global_ci_hi - sub.vs_global_mean_diff],
                    fmt="o", ms=8, color=cols[v], capsize=4, lw=1.5, label=lab)
    ax.axhline(0, color=ps.TEXT2, lw=1)
    ax.set_xticks(range(3), [f"{sc} {SCENARIO_NAMES[sc]}" for sc in SCENARIOS])
    ax.set_ylim(-0.5, 0.5)
    ax.set_ylabel("和「固定速率 7.6 g/h」相比的誤差變化（小時）")
    ax.set_title("EKF 的速率初值改用過去速率／再乘 VPD 比（點 = 平均，線 = 95% CI）")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper right")
    ps.titles(fig, "B6 溫濕度能讓預測更準嗎？",
              "左：同一件衣物，空氣越乾確實乾得越快（趨勢接近理論），但 S9 例外，而且只有 7 場。\n"
              "右：EKF 加入溫濕度後誤差完全沒變（都貼著 0）。EKF 掛上幾十分鐘就從重量學到速率，誤差主要來自乾重。這批溫濕度範圍很窄（27.7–29.4 °C）。")
    ps.save(fig, OUT_DIR / "B6_climate.png")

print("\n圖：" + "、".join(str(OUT_DIR / f"{b}.png") for b in
                          ["B2_dry_weight", "B3_dry_error", "B4_history", "B5_features", "B6_climate"]
                          if b.split("_")[0] in ONLY))
