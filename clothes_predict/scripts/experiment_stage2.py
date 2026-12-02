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
from predict_kalman import EKF  # noqa: E402

from clothes_predict import evaluate  # noqa: E402
from clothes_predict.data import CSV_DIR, OUT_DIR, setup_font  # noqa: E402
from clothes_predict.evaluate import SCENARIO_NAMES, SCENARIOS, paired_vs, session_metrics  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--only", default="B2,B3,B4,B5,B6")
ONLY = set(ap.parse_args().only.split(","))

setup_font()
CSV_DIR.mkdir(parents=True, exist_ok=True)
data = evaluate.all_sessions()
BEST = json.loads((CSV_DIR / "best_ml.json").read_text())["best"]
ID = {d[0]["id"]: i for i, d in enumerate(data)}
EKF_C, ML_C = "#2a6fdb", "#e07b39"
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

    fig, axes = plt.subplots(1, 2, figsize=(15, 5), gridspec_kw=dict(width_ratios=[1.6, 1]))
    ax = axes[0]
    ids = [data[i][0]["id"] for i in tests]
    x = np.arange(len(ids))
    for k, (m, c) in enumerate((("EKF", EKF_C), (BEST, ML_C))):
        n0, n1 = by_id(r[(m, "N0")]), by_id(r[(m, "N1")])
        off = (k - 0.5) * 0.4
        ax.bar(x + off, [n0[i] for i in ids], 0.38, color=c, alpha=0.3, label=f"{m}：沒量（N0）")
        ax.bar(x + off, [n1[i] for i in ids], 0.2, color=c, label=f"{m}：有量乾重（N1）")
    ax.set_xticks(x, [f"{short(i)}\n{data[ID[i]][0]['garment']}" for i in ids])
    ax.set_ylabel("ETA MAE（小時）")
    ax.set_title("(a) 新衣物：掛之前先秤乾重 vs 沒秤（逐場）")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3, axis="y")
    ax = axes[1]
    srcs = ["history", "measured", "none"]
    for k, (m, c) in enumerate((("EKF", EKF_C), (BEST, ML_C))):
        xs = np.arange(3) + (k - 0.5) * 0.36
        ax.bar(xs, [mean(r[(m, "H", s)]) for s in srcs], 0.34, color=c, label=m)
        for xi, s in zip(xs, srcs):
            ax.scatter([xi] * len(r[(m, "H", s)]), [p["eta_mae"] for p in r[(m, "H", s)]], s=10, color="k", zorder=3)
    ax.set_xticks(np.arange(3), [label[s] for s in srcs])
    ax.set_ylabel("ETA MAE（小時；長條 = 平均，點 = 每場）")
    ax.set_title("(b) 有紀錄的衣物：乾重先驗從哪來")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3, axis="y")
    fig.suptitle("B2 量乾重的價值")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "B2_dry_weight.png", dpi=110)
    plt.close(fig)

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

    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    ax = axes[0]
    for m, c in (("EKF", EKF_C), (BEST, ML_C)):
        ax.plot(shifts, [mean(res[m][sh]) for sh in shifts], marker="o", color=c, lw=2, label=m)
        for sid in by_id(res[m][0]):
            ax.plot(shifts, [by_id(res[m][sh])[sid] for sh in shifts], color=c, lw=0.6, alpha=0.3)
    ax.axvspan(-6, 6, color="k", alpha=0.06, label="profile 假設的 ±1 sd（6 g）")
    ax.set_xlabel("輸入的乾重故意偏多少（g）")
    ax.set_ylabel("ETA MAE（小時；粗線 = 平均，細線 = 每場）")
    ax.set_title("(a) 秤不準時的誤差")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    ax = axes[1]
    ax.bar([short(k) for k in gaps], list(gaps.values()), color="#888")
    ax.axhspan(-6, 6, color="k", alpha=0.06)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_ylabel("實測推估乾重 − 實際乾平台（g）")
    ax.set_title("(b) 實際的輸入誤差（夾子偏移猜測 + 空勾漂移）")
    ax.grid(alpha=0.3, axis="y")
    fig.suptitle("B3 乾重輸入誤差")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "B3_dry_error.png", dpi=110)
    plt.close(fig)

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

    YMAX = 6
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8), sharey=True)
    for ax, g in zip(axes, ["抹布", "運動衫"]):
        a = agg[agg.garment == g]
        ks = a[a.k > 0]
        for col, m, c in (("ekf", "EKF", EKF_C), ("ml", BEST, ML_C)):
            ax.plot(ks.k, ks[col], marker="o", color=c, lw=2, label=f"{m}（有 k 筆紀錄）")
            for sc, mk in (("N0", "x"), ("N1", "s")):
                v = float(a[(a.k == 0) & (a.src == sc)][col].iloc[0])
                ax.scatter([0], [min(v, YMAX - 0.2)], marker=mk, s=60, color=c, zorder=3,
                           label=f"{m}：新衣物{'沒量' if sc == 'N0' else '有量乾重'}（k = 0）")
                if v > YMAX:     # 超出圖外的點畫在上緣並標數字
                    ax.annotate(f"{m} {v:.1f} h ↑", (0, YMAX - 0.2), xytext=(8, -4), textcoords="offset points",
                                fontsize=8, color=c)
        ax.set_xticks(range(0, int(a.k.max()) + 1))
        ax.set_xlabel("同一件衣物過去晾過幾次（k）")
        ax.set_title(f"{g}（{len(a[a.k > 0].k)} 種 k，所有組合平均）")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("ETA MAE（小時）")
    axes[1].legend(fontsize=7)
    fig.suptitle("B4 紀錄筆數：晾幾次之後預測才穩")
    for ax in axes:
        ax.set_ylim(0, YMAX)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "B4_history.png", dpi=110)
    plt.close(fig)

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

    fig, axes = plt.subplots(1, 2, figsize=(15, 6.5), gridspec_kw=dict(width_ratios=[1.3, 1]))
    ax = axes[0]
    order = mean_imp.index[::-1]
    y = np.arange(len(order))
    group_of = {f: g for g, fs in ml.GROUPS.items() for f in fs}
    colors = {"H": "#2a9d8f", "N0": "#e9c46a", "N1": "#e76f51"}
    for k, sc in enumerate(SCENARIOS):
        ax.barh(y + (k - 1) * 0.27, mean_imp.loc[order, sc], 0.27, color=colors[sc], label=f"{sc} {SCENARIO_NAMES[sc]}")
    ax.set_yticks(y, [f"{f}（{group_of[f]}）" for f in order], fontsize=8)
    for lbl in ax.get_yticklabels():
        if group_of[lbl.get_text().split("（")[0]] == "溫濕度":
            lbl.set_color("#c0392b")
    ax.axvline(0, color="k", lw=0.8)
    ax.set_xlabel("打亂後 ETA MAE 增加（小時）")
    ax.set_title(f"(a) {BEST} 的 permutation importance（溫濕度標紅）")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3, axis="x")
    ax = axes[1]
    for sc in ("H", "N1"):
        ax.plot(range(len(ml.GROUP_ORDER)), [mean(grp_per[(sc, g)]) for g in ml.GROUP_ORDER], marker="o", lw=2,
                color=colors[sc], label=f"{sc} {SCENARIO_NAMES[sc]}")
    ax.set_xticks(range(len(ml.GROUP_ORDER)), ["重量"] + [f"+{g}" for g in ml.GROUP_ORDER[1:]])
    ax.set_ylabel("ETA MAE（小時）")
    ax.set_ylim(0, None)
    ax.set_title("(b) 依組累加特徵")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.suptitle("B5 特徵重要度與特徵組消融")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "B5_features.png", dpi=110)
    plt.close(fig)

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

    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    ax = axes[0]
    for g, mk in (("抹布", "o"), ("運動衫", "s")):
        a = sel[sel.garment == g]
        ax.scatter(a.vpd_rel, a.rate_rel, marker=mk, s=60, label=g)
        for r in a.itertuples():
            ax.annotate(short(r.id), (r.vpd_rel, r.rate_rel), fontsize=8, xytext=(4, 3), textcoords="offset points")
    xs = np.linspace(sel.vpd_rel.min() * 0.95, sel.vpd_rel.max() * 1.05, 10)
    ax.plot(xs, xs, "k--", lw=1, label="Dalton 定律：速率 ∝ VPD")
    ax.set_xlabel("VPD ÷ 同衣物平均 VPD")
    ax.set_ylabel("等速期速率 ÷ 同衣物平均速率")
    ax.set_title(f"(a) 同一件衣物，空氣越乾越快乾嗎？（r = {corr:+.2f}）")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    ax = axes[1]
    labels = {"global": "固定速率", "hist": "過去速率", "hist_vpd": "過去速率 × VPD 比"}
    x = np.arange(3)
    for k, rate in enumerate(("global", "hist", "hist_vpd")):
        vals = [mean(ek[(sc, rate)]) for sc in SCENARIOS]
        ax.bar(x + (k - 1) * 0.27, vals, 0.27, label=labels[rate])
    ax.set_xticks(x, [f"{sc} {SCENARIO_NAMES[sc]}" for sc in SCENARIOS])
    ax.set_ylabel("EKF 的 ETA MAE（小時）")
    ax.set_title("(b) EKF 的速率初值加入溫濕度")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3, axis="y")
    fig.suptitle("B6 溫濕度（溫度 27.7–29.4 °C、濕度 46–67%，範圍很窄）")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "B6_climate.png", dpi=110)
    plt.close(fig)

print("\n圖：" + "、".join(str(OUT_DIR / f"{b}.png") for b in
                          ["B2_dry_weight", "B3_dry_error", "B4_history", "B5_features", "B6_climate"]
                          if b.split("_")[0] in ONLY))
