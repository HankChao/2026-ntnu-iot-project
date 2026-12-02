"""在每個 data/*.csv 補上換算後的 hx711_g、ads1115_ohm 兩欄（欄名和伺服器 CSV 匯出一致）。

    uv run python scripts/convert_csv.py

- 原始欄位保留，可以重複執行（換算欄每次重算）。
- 公式與參數在 clothes_predict/data.py（和伺服器 weight.ts、resistance.ts 同一套）。
- 分壓電阻依每筆的時間選（11-21 之前 100 kΩ，之後 1 MΩ）。
- 檔案已有 ads1115_ohm（伺服器匯出的）時，先和自算值比對，不一致就停下來不覆蓋。
- hx711_g 取一位小數；讀取失敗（< 50,000）留空。ads1115_ohm 開路或沒有讀值時留空。
- 分析程式不讀這兩欄，一律從原始值重算（load_session），這兩欄是給人看、給其他工具用的。
"""
import sys

import numpy as np
import pandas as pd

from clothes_predict.data import DIVIDERS, HX711_FAIL_BELOW, ads_ohm, list_files, to_grams

bad = False
for path in list_files():
    # 全部以字串讀，原有欄位原樣寫回（不會把整數變成 148814.0）
    df = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    num = lambda c: pd.to_numeric(df[c], errors="coerce")
    t = pd.to_datetime(df["time_taipei"])
    ohm = np.full(len(df), np.nan)
    for i, (since, div, open_count) in enumerate(DIVIDERS):
        until = pd.Timestamp(DIVIDERS[i + 1][0]) if i + 1 < len(DIVIDERS) else pd.Timestamp.max
        sel = ((t >= pd.Timestamp(since)) & (t < until)).to_numpy()
        ohm[sel] = ads_ohm(num("ads1115_raw")[sel].to_numpy(dtype=float), div, open_count)
    ohm[~np.isfinite(ohm)] = np.nan
    ohm = np.round(ohm)
    if "ads1115_ohm" in df:
        old = num("ads1115_ohm").to_numpy(dtype=float)
        both = ~np.isnan(old) & ~np.isnan(ohm)
        rel = np.abs(ohm[both] / old[both] - 1)
        mismatch_nan = int((np.isnan(old) != np.isnan(ohm)).sum())
        worst = rel.max() if both.any() else 0.0
        print(f"{path.name}: 原有 ads1115_ohm 比對 {both.sum()} 筆，最大相對差 {worst:.1e}，空值不一致 {mismatch_nan} 筆")
        if worst > 1e-3 or mismatch_nan > 0:
            print("  ↑ 和伺服器的換算不一致，不覆蓋這個檔案")
            bad = True
            continue
    raw = num("hx711_raw")
    g = to_grams(raw).round(1).where(raw >= HX711_FAIL_BELOW)
    g_txt = g.map(lambda v: "" if pd.isna(v) else f"{v:.1f}")
    ohm_txt = ["" if np.isnan(v) else str(int(v)) for v in ohm]
    # 欄位放在原始值旁邊，順序和伺服器匯出相同
    for col in ("hx711_g", "ads1115_ohm"):
        if col in df:
            df = df.drop(columns=col)
    df.insert(df.columns.get_loc("hx711_raw") + 1, "hx711_g", g_txt)
    df.insert(df.columns.get_loc("ads1115_raw") + 1, "ads1115_ohm", ohm_txt)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    print(f"{path.name}: 寫入 {len(df)} 筆（hx711_g 有值 {g.notna().sum()}，ads1115_ohm 有值 {np.isfinite(ohm).sum()}）")
sys.exit(1 if bad else 0)
