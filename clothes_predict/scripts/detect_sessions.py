"""自動偵測「什麼時候掛上濕衣服」「什麼時候收下」，和人工標的 SESSIONS 比對。

    uv run python scripts/detect_sessions.py
    uv run python scripts/detect_sessions.py --expected   # 後端對照測試的標準答案（JSON）

只用正式環境也拿得到的資料：每分鐘一筆的 hx711（換成公克）、touch（中位數）。
規則（都在 1 分鐘中位數上）：
    比較「前 5 分鐘中位數」和「跳過 SETTLE 分鐘後的 5 分鐘中位數」（剛掛上會晃好幾分鐘）
    掛上：高出 HANG_JUMP 以上，而且後面那 5 分鐘的 IQR 很小（穩定了，不是手還抓著）
    收下：低了 HANG_JUMP 以上，同樣要穩定
    同一個 EVENT_GAP（15）分鐘內的多個候選只留跳幅最大的
    碰觸：touch 比前 5 分鐘中位數高出 TOUCH_JUMP 以上（掛衣、收衣時手會碰到）
    跳階之後用 30 分鐘斜率分類（跳階方向不重要：換衣服時淨重可能變輕，例如 S3 長褲換成濕抹布）：
        斜率 < WET_SLOPE → 開始晾（濕衣服）；起點回溯到跳階那一分鐘
        否則跳階向下 → 收下；向上 → 掛上乾衣服／不確定
    斜率要等約 40 分鐘才確定，所以正式環境是「先暫定、40 分鐘後確認」
"""
import json
import sys

import numpy as np
import pandas as pd

from clothes_predict.data import HX711_FAIL_BELOW, SESSIONS, list_files, load, to_grams

HANG_JUMP = 25.0        # g（舊版 10,000 counts）；濕抹布約 +65 g，手碰約 ±13 g
HOLD_MIN = 5
SETTLE = 3
STABLE_IQR = 12.7       # g
EVENT_GAP = 15         # 分鐘（以每分鐘一筆的位置算）
TOUCH_JUMP = 8_000
WET_SLOPE = -2.5        # g/h，掛上後 30 分鐘斜率比這個更負 → 濕衣服


def minute_frame(path):
    df = load(path)
    df.loc[df["hx711_raw"] < HX711_FAIL_BELOW, "hx711_raw"] = np.nan
    return df.resample("1min").median().dropna(subset=["hx711_raw"])


def step_events(w):
    """每分鐘重量（公克）→ 跳階事件 [(k, jump, slope)]；slope 是 k+10～k+40 分鐘的斜率（g/h），資料不夠是 nan。
    後端 app/src/services/clothes/dryDetection.ts 的 stepEvents 要算出一樣的結果。"""
    cands = []
    for k in range(2, len(w) - SETTLE - HOLD_MIN):  # 檔案開頭不足 5 分鐘也比
        before = np.median(w[max(0, k - HOLD_MIN):k])
        after = w[k + SETTLE:k + SETTLE + HOLD_MIN]
        jump = np.median(after) - before
        q75, q25 = np.percentile(after, [75, 25])
        if abs(jump) > HANG_JUMP and q75 - q25 < STABLE_IQR:
            cands.append((k, jump))
    events = []
    for k, jump in cands:   # 同一群只留最大的
        if events and k - events[-1][0] <= EVENT_GAP:
            if abs(jump) > abs(events[-1][1]):
                events[-1] = (k, jump)
        else:
            events.append((k, jump))
    out = []
    for k, jump in events:
        seg = w[k + 10:k + 40]
        slope = np.polyfit(np.arange(len(seg)) / 60, seg, 1)[0] if len(seg) > 10 else np.nan
        out.append((k, float(jump), float(slope)))
    return out


def kind_of(jump, slope):
    if slope < WET_SLOPE:
        return "開始晾"
    return "收下" if jump < 0 else "掛上乾衣/不確定"


def expected():
    """後端對照測試的標準答案：每個檔案的跳階事件（台北時間、跳幅、斜率）。"""
    out = {}
    for path in files:
        m = minute_frame(path)
        w = to_grams(m["hx711_raw"]).to_numpy()
        out[path.name] = [[f"{m.index[k]:%Y-%m-%d %H:%M}", round(jump, 3), None if np.isnan(slope) else round(slope, 3)]
                          for k, jump, slope in step_events(w)]
    print(json.dumps(out, indent=1, ensure_ascii=False))


def main():
    for path in files:
        m = minute_frame(path)
        w, touch = to_grams(m["hx711_raw"]).to_numpy(), m["touch_raw"].to_numpy()
        print(f"== {path.name}")
        events = []
        for k, jump, slope in step_events(w):
            touched = np.nanmax(touch[max(0, k - 3):k + SETTLE + 1]) - np.median(touch[max(0, k - HOLD_MIN):k]) > TOUCH_JUMP
            kind = kind_of(jump, slope)
            events.append((m.index[k], kind, jump))
            print(f"   {m.index[k]:%m-%d %H:%M} {kind:8} {jump:+7.1f} g  碰觸={'是' if touched else '否'} 30分斜率 {slope:+.1f} g/h")
        for s in [s for s in SESSIONS if s["file"] == path.name]:
            hangs = [e for e in events if e[1] == "開始晾"]
            if hangs:
                dt = min((abs((e[0] - pd.Timestamp(s["start"])).total_seconds()) / 60, e[0]) for e in hangs)
                print(f"   人工 {s['id']} start {s['start'][5:]} → 最近的偵測差 {dt[0]:.0f} 分鐘")


files = [p for p in list_files() if "0101_20261115-0811" not in p.name]  # 重疊的檔案跳過

if __name__ == "__main__":
    expected() if sys.argv[1:] == ["--expected"] else main()
