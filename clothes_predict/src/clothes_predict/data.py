"""讀取 data/*.csv 的共用函式。"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(os.environ.get("CLOTHES_DATA_DIR") or Path(__file__).resolve().parents[2] / "data")
OUT_DIR = Path(__file__).resolve().parents[2] / "out"       # 說明實驗結果的圖（A_*.png、B*_*.png）
CSV_DIR = OUT_DIR / "csv"                                   # 實驗的數字
DEBUG_DIR = OUT_DIR / "debug"                               # 除錯用的圖（原始資料、單一方法的回放）


def setup_font() -> None:
    """讓 matplotlib 顯示中文（macOS 內建字型）。matplotlib 只有畫圖時才載入（正式服務不裝）。"""
    import matplotlib
    matplotlib.rcParams["font.sans-serif"] = ["PingFang TC", "Heiti TC", "Hiragino Sans GB", "Arial Unicode MS", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False


def list_files() -> list[Path]:
    return sorted(DATA_DIR.glob("*.csv"))


# 伺服器 CSV 匯出的戶外欄位（中央氣象署測站，見 iot_server README「戶外觀測」）。
# 舊的 CSV 沒有這些欄位，讀進來是 NaN。
OUTDOOR_COLUMNS = [
    "out_temp_c", "out_humi_pct", "out_wind_ms", "out_wind_dir_deg", "out_gust_ms", "out_pressure_hpa",
    "out_rain_10min_mm", "out_rain_1h_mm", "out_rain_day_mm", "out_sunshine_h", "out_sunshine_1h_h",
    "out_radiation_1h_mj", "out_uv",
]
COLUMNS = ["hx711_raw", "ads1115_raw", "touch_raw", "air_temp_c", "air_humi_pct", *OUTDOOR_COLUMNS]


def load(path: Path) -> pd.DataFrame:
    """回傳以台北時間為 index 的 DataFrame，欄位統一為 COLUMNS（感測值、空氣盒子溫濕度、戶外 out_*）。"""
    df = pd.read_csv(path, encoding="utf-8-sig")
    df["time"] = pd.to_datetime(df["time_taipei"])
    df = df.set_index("time").sort_index()
    for col in COLUMNS:
        if col not in df:
            df[col] = float("nan")
    return df[COLUMNS]


# ---------------------------------------------------------------------------
# 感測值換算（和伺服器 app/src/services/clothes/weight.ts、resistance.ts 同一套公式，
# 說明與校正數值見 iot_server/docs/SENSOR-FORMULAS.md）。
# 分析與預測一律用換算後的值：重量用公克（w），電阻用 log10(Ω)（log_ohm）。
# ---------------------------------------------------------------------------
TARE_COUNT = 105_836        # 衣夾-01 空勾讀值（2026-11-25 校正；12-01 02:17 實測空勾 105.4k）
COUNTS_PER_GRAM = 393.2
ADS_INPUT_OHM = 6_600_000   # ADS1115 自己的輸入阻抗
OPEN_FRACTION = 0.97        # 讀值超過開路讀值的 97% 算開路
# 分壓電阻設定（生效時間，分壓電阻 Ω，開路讀值）。11-20 到 11-23 之間從 100 kΩ 換成 1 MΩ。
# 100 kΩ 的開路讀值取舊 5 場到頂平台（25.7k～25.85k）；1 MΩ 是伺服器設定的 22740。
DIVIDERS = [
    ("2026-01-01", 100_000, 25_800),
    ("2026-11-21", 1_000_000, 22_740),
]


def to_grams(counts):
    return (counts - TARE_COUNT) / COUNTS_PER_GRAM


def counts_per_g(delta_counts):
    """讀值的「差」換成公克（不扣空勾）。"""
    return delta_counts / COUNTS_PER_GRAM


def divider_at(time) -> tuple[int, int]:
    t = pd.Timestamp(time)
    found = DIVIDERS[0]
    for d in DIVIDERS:
        if pd.Timestamp(d[0]) <= t:
            found = d
    return found[1], found[2]


def ohm_max(divider_ohm: float) -> float:
    """分壓電阻還分辨得出的最大電阻，超過就算開路。100 kΩ 約 3.18 MΩ，1 MΩ 約 28.1 MΩ。"""
    par = divider_ohm * ADS_INPUT_OHM / (divider_ohm + ADS_INPUT_OHM)
    return par * OPEN_FRACTION / (1 - OPEN_FRACTION)


def ads_ohm(raw, divider_ohm: float, open_count: float, clip: bool = True):
    """ADS1115 讀值 → 布料電阻（Ω）。沒有讀值回 NaN。

    clip=True（和伺服器一致）：超過開路讀值 97% 回 inf。
    clip=False：一直算到開路讀值才回 inf；接近開路時很吵，只給 EKF 的「快乾了」判斷用。
    """
    raw = np.asarray(raw, dtype=float)
    par = divider_ohm * ADS_INPUT_OHM / (divider_ohm + ADS_INPUT_OHM)
    with np.errstate(divide="ignore", invalid="ignore"):
        ohm = par * raw / (open_count - raw)
    ohm = np.where(raw >= open_count * (OPEN_FRACTION if clip else 1.0), np.inf, ohm)
    ohm = np.where(raw <= 0, 0.0, ohm)
    return np.where(np.isnan(raw), np.nan, ohm)


# EKF 的「ADS 到頂 = 快乾了」門檻。舊版用 100 kΩ 電路的讀值 > 25,500 判斷，換成電阻約 8.4 MΩ；
# 改用電阻後兩種電路共用同一個門檻，物理意義不變，新電路不用另外調參數。
ADS_DRY_OHM = float(ads_ohm(25_500, 100_000, 25_800, clip=False))
# 兩種電路都分辨得出的最大電阻（100 kΩ 電路的上限，約 3.18 MΩ）。給 ML 的 log_ohm 截在這裡，
# 同一個數字在兩種電路上意思才相同；超過的部分用 ohm_high、ads_dry 兩個旗標表示。
OHM_COMMON_MAX = float(ohm_max(100_000))


def vpd_kpa(temp_c, humi_pct):
    """水氣壓差（kPa）：飽和水氣壓（Tetens 公式）×（1 − 相對濕度）。"""
    temp_c, humi_pct = np.asarray(temp_c, dtype=float), np.asarray(humi_pct, dtype=float)
    return 0.6108 * np.exp(17.27 * temp_c / (temp_c + 237.3)) * (1 - humi_pct / 100)


# 每分鐘一筆觀測 obs 的欄位（估計器 update(obs) 收到的就是這些，全部是換算後的值）
OBS_COLUMNS = ["t_h", "w", "ohm", "log_ohm", "ohm_high", "ads_dry", "touch", "temp", "humi", "vpd", "wind"]


def obs_frame(m: pd.DataFrame) -> pd.DataFrame:
    """load_session 的結果 → 每分鐘的觀測 obs（欄位見 OBS_COLUMNS）。

    ohm     ：不截斷的電阻（Ω），到開路讀值才是 inf（= load_session 的 ohm_full）
    log_ohm ：log10(min(ohm, OHM_COMMON_MAX))，沒有缺值
    ohm_high：ohm ≥ OHM_COMMON_MAX；ads_dry：ohm ≥ ADS_DRY_OHM（EKF 的「快乾了」門檻）
    temp/humi：場內短暫缺值用前一筆補（S2 缺 17 分鐘）；整場沒有（S1）就留 NaN，由使用的模型處理
    """
    ohm = m["ohm_full"].to_numpy(dtype=float)
    temp = m["air_temp_c"].ffill().bfill()
    humi = m["air_humi_pct"].ffill().bfill()
    return pd.DataFrame(dict(
        t_h=m["t_h"].to_numpy(),
        w=m["w"].to_numpy(),
        ohm=ohm,
        log_ohm=np.log10(np.clip(np.nan_to_num(ohm, nan=OHM_COMMON_MAX), 1.0, OHM_COMMON_MAX)),
        ohm_high=(ohm >= OHM_COMMON_MAX).astype(float),
        ads_dry=(ohm >= ADS_DRY_OHM).astype(float),
        touch=m["touch_raw"].to_numpy(dtype=float),
        temp=temp.to_numpy(dtype=float),
        humi=humi.to_numpy(dtype=float),
        vpd=vpd_kpa(temp, humi),
        wind=m["wind"].to_numpy(dtype=float),
    ), index=m.index)

# ---------------------------------------------------------------------------
# 衣物的乾燥基準（使用者在乾了以後實測，讀值含空勾）：
#   dry_with_clip：乾衣＋電阻夾（晾衣時夾子一直在，所以這是「乾」的重量）
#   dry_cloth    ：只有乾衣，不含電阻夾 → 布本身乾重 = dry_cloth − 空勾，用來算含水率
# 沒有實測的衣物用每場最後 30 分鐘的平台當乾燥基準，不算含水率。
# 夾子偏移各衣物不同（抹布 8000、運動衫 6000），所以不共用常數。
# ---------------------------------------------------------------------------
GARMENTS = {
    "抹布": dict(dry_with_clip=145_000, dry_cloth=137_000),     # 1130 乾了以後量
    "運動衫": dict(dry_with_clip=186_000, dry_cloth=180_000),   # 1202 乾了以後量
}

# ---------------------------------------------------------------------------
# 晾衣區段：從原始圖判讀「掛上濕衣」與「結束」時間（台北時間），S6 以後用 detect_sessions.py 確認。
# 重疊的檔案（0101-0811 是 0101-1225 的一部分）只取較長的那份。
# garment：同一件衣物用同一個名稱，先驗只從同一件衣物的其他場次來。
# fan：使用者記錄有開電風扇的場次（實際時段由 wind 指標自動判斷）。
# ---------------------------------------------------------------------------
SESSIONS = [
    dict(id="S1_1114", garment="抹布", file="clothes_rag_drying_20261114.csv",
         start="2026-11-14 01:44", end="2026-11-14 15:20"),
    dict(id="S2_1115", garment="運動長褲", file="clothes_raw_20261115-0101_20261115-1225.csv",
         start="2026-11-15 01:06", end="2026-11-15 12:19"),
    # 18:50 使用者先拆下 ADS 電阻夾（抹布還掛著），之後的重量下降是拆夾子造成的；此時已差不多乾了
    dict(id="S3_1117a", garment="抹布", file="clothes_raw_20261117-0119_20261117-2030.csv",
         start="2026-11-17 01:34", end="2026-11-17 18:49", note="18:50 拆電阻夾，已差不多乾"),
    dict(id="S4_1117b", garment="抹布", fan=True, file="clothes_raw_20261117-2025_20261118-0523.csv",
         start="2026-11-17 20:40", end="2026-11-18 05:23"),
    dict(id="S5_1119", garment="短褲", file="clothes_raw_20261119-2303_20261120-0257.csv",
         start="2026-11-19 23:10", end="2026-11-20 02:57"),
    # 以下是 1 MΩ 分壓、每分鐘一筆（正式環境格式）
    dict(id="S6_1123", garment="抹布", file="clothes_raw_20261123-0007_20261123-1043.csv",
         start="2026-11-23 00:10", end="2026-11-23 10:43"),
    # 14:14 空勾 104.8k（比校正低 1k），14:15 掛上
    dict(id="S7_1126", garment="運動衫", file="clothes_raw_20261126-1405_20261127-0751.csv",
         start="2026-11-26 14:15", end="2026-11-27 07:51"),
    # 檔案開頭就已經掛著，沒錄到掛上那一刻
    dict(id="S8_1130", garment="抹布", file="clothes_raw_20261130-0157_20261130-1320.csv",
         start="2026-11-30 01:58", end="2026-11-30 13:20"),
    # 02:11 掛著乾抹布（不含夾 137.2k），02:17 拿下（空勾 105.4k），02:18 掛上運動衫；這次比較不濕
    dict(id="S9_1201a", garment="運動衫", file="clothes_raw_20261201-0210_20261201-2154.csv",
         start="2026-12-01 02:18", end="2026-12-01 21:54"),
    dict(id="S10_1201b", garment="運動衫", file="clothes_raw_20261201-2158_20261202-1709.csv",
         start="2026-12-01 22:09", end="2026-12-02 17:09"),
]

HX711_FAIL_BELOW = 50_000  # 偶發讀值掉到 0 附近，是讀取失敗不是重量


def session_divider(sess: dict) -> tuple[int, int]:
    return divider_at(sess["start"])


def load_session(sess: dict, period: str = "1min") -> pd.DataFrame:
    """取出一段晾衣資料，濾掉 HX711 失敗值，並依 period 取中位數。

    正式環境 ESP32 約每分鐘回報一筆（10 次中位數），所以預設 1min 來模擬。
    回傳欄位另外有：
        t_h     ：從掛上開始經過的小時數
        w       ：重量（公克，含空勾以外的夾子與衣物）
        ohm     ：布料電阻（Ω，開路 inf）；log_ohm = log10(ohm)，開路為 NaN
        ohm_full：不截斷的電阻（EKF 判斷到頂用，見 ads_ohm）
        ads_open：是否開路
        wind    ：同一個 period 內 hx711 的 IQR（公克），有風吹時會變大（平常 ~0.4 g，電風扇 > 2.5 g）。
                  只有 1 Hz 的舊資料算得出來；正式環境每分鐘一筆，算出來是 0。
    """
    df = load(DATA_DIR / sess["file"])
    df = df.loc[sess["start"]:sess["end"]]
    return frame_from_raw(df, TARE_COUNT, COUNTS_PER_GRAM, *session_divider(sess), period=period)


def frame_from_raw(df: pd.DataFrame, tare_count: float, counts_per_gram: float, divider_ohm: float,
                   open_count: float, period: str = "1min") -> pd.DataFrame:
    """原始讀值 → load_session 格式（實驗 CSV 和正式預測服務的資料庫讀值共用這一份）。

    df：以時間為 index（排序好），欄位 hx711_raw、ads1115_raw、touch_raw、air_temp_c、air_humi_pct（沒有的補 NaN）。
    換算：重量 g = (hx711_raw − tare_count) / counts_per_gram；電阻見 ads_ohm（divider_ohm、open_count）。
    每個 period 先取原始讀值的中位數再換算（電阻是非線性的，先換算再取中位數會不一樣）。
    """
    df = df.copy()
    for col in ("hx711_raw", "ads1115_raw", "touch_raw", "air_temp_c", "air_humi_pct"):
        if col not in df:
            df[col] = float("nan")
        df[col] = df[col].astype(float)
    df.loc[df["hx711_raw"] < HX711_FAIL_BELOW, "hx711_raw"] = float("nan")
    r = df["hx711_raw"].resample(period)
    m = df.resample(period).median(numeric_only=True)
    m["wind"] = (r.quantile(0.75) - r.quantile(0.25)) / counts_per_gram
    m = m.dropna(subset=["hx711_raw"])
    m["t_h"] = (m.index - m.index[0]).total_seconds() / 3600
    m["w"] = (m["hx711_raw"] - tare_count) / counts_per_gram
    m["ohm"] = ads_ohm(m["ads1115_raw"], divider_ohm, open_count)
    m["ohm_full"] = ads_ohm(m["ads1115_raw"], divider_ohm, open_count, clip=False)
    m["ads_open"] = np.isinf(m["ohm"])
    with np.errstate(divide="ignore"):
        m["log_ohm"] = np.where(np.isfinite(m["ohm"]) & (m["ohm"] > 0), np.log10(m["ohm"].where(m["ohm"] > 0)), np.nan)
    return m
