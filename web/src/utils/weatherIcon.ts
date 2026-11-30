// Weather → one of 7 icons (web/src/assets/weather/*.svg). The full code table is in docs/WEATHER-CODES.md.
//   Forecast (township, F-D0047): CWA WeatherCode 01–42 → category by the table below.
//   Observation (O-A0003 `Weather`): text only → OBSERVED_TEXT; unknown text → the forecast slot's code.
// Codes or texts not in the tables fall back to textCategory(): 雷 → 雨/雪 → 霧/靄/霾 → 陰 → 多雲 → 晴.
export type WeatherCategory = 'sunny' | 'partly-cloudy' | 'cloudy' | 'overcast' | 'rain' | 'thunder' | 'fog';

export const CATEGORY_LABEL: Record<WeatherCategory, string> = {
  sunny: '晴', 'partly-cloudy': '晴時多雲', cloudy: '多雲', overcast: '陰', rain: '雨', thunder: '雷雨', fog: '霧',
};

const ranges: Array<[number[], WeatherCategory]> = [
  [[1], 'sunny'],
  [[2, 3], 'partly-cloudy'],
  [[4], 'cloudy'],
  [[5, 6, 7], 'overcast'],
  [[8, 9, 10, 11, 12, 13, 14, 19, 20, 23, 29, 30, 31, 32, 37, 38, 39, 42], 'rain'],
  [[15, 16, 17, 18, 21, 22, 33, 34, 35, 36, 40, 41], 'thunder'],
  [[24, 25, 26, 27, 28], 'fog'],
];
export const CODE_CATEGORY: Record<number, WeatherCategory> = Object.fromEntries(
  ranges.flatMap(([codes, category]) => codes.map((code) => [code, category])),
);

// What O-A0003 stations report in `Weather` (seen on the live API: 晴, 晴有靄, 多雲, 陰, -99 → null).
export const OBSERVED_TEXT: Record<string, WeatherCategory> = {
  晴: 'sunny', 晴有靄: 'fog', 晴有霾: 'fog', 晴有霧: 'fog',
  多雲: 'cloudy', 多雲有靄: 'fog', 多雲有霾: 'fog', 多雲有霧: 'fog',
  陰: 'overcast', 陰有靄: 'fog', 陰有霾: 'fog', 陰有霧: 'fog',
  有靄: 'fog', 有霾: 'fog', 有霧: 'fog',
  有雨: 'rain', 陣雨: 'rain', 毛毛雨: 'rain', 陰有雨: 'rain', 多雲有雨: 'rain', 晴有雨: 'rain', 陰有陣雨: 'rain', 多雲有陣雨: 'rain',
  雷雨: 'thunder', 有雷: 'thunder', 陰有雷雨: 'thunder', 多雲有雷雨: 'thunder', 有雷雨: 'thunder',
};

export function textCategory(text: string): WeatherCategory {
  if (text.includes('雷')) return 'thunder';
  if (text.includes('雨') || text.includes('雪') || text.includes('冰')) return 'rain';
  if (/[霧靄霾]/.test(text)) return 'fog';
  if (text.includes('陰')) return 'overcast';
  if (text.includes('晴') && text.includes('多雲')) return 'partly-cloudy';
  if (text.includes('多雲')) return 'cloudy';
  return 'sunny';
}

/** A forecast slot: by code, else by its text. */
export function forecastCategory(code: number | null | undefined, text: string | null | undefined): WeatherCategory | null {
  if (code != null && CODE_CATEGORY[code]) return CODE_CATEGORY[code];
  return text ? textCategory(text) : null;
}

/** The current observation: its text by the table, else the forecast slot running now. */
export function observedCategory(text: string | null | undefined, nowSlot?: { weather_code: number | null; weather: string | null } | null): WeatherCategory | null {
  if (text && OBSERVED_TEXT[text]) return OBSERVED_TEXT[text];
  return nowSlot ? forecastCategory(nowSlot.weather_code, nowSlot.weather) : null;
}
