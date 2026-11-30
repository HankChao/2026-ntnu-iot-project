import { describe, expect, it } from 'bun:test';
// Pure front-end module (no Vue), tested here because the web app has no test runner.
import { CODE_CATEGORY, forecastCategory, observedCategory, textCategory } from '../../web/src/utils/weatherIcon';

describe('Weather icon categories', () => {
  it('maps every CWA weather code 01–42 to one of the 7 categories', () => {
    for (let code = 1; code <= 42; code++) expect(CODE_CATEGORY[code]).toBeDefined();
    const count = (category: string) => Object.values(CODE_CATEGORY).filter((c) => c === category).length;
    expect([count('sunny'), count('partly-cloudy'), count('cloudy'), count('overcast'), count('fog'), count('rain'), count('thunder')])
      .toEqual([1, 2, 1, 3, 5, 18, 12]);
  });

  it('uses the code for forecasts, and the text when the code is unknown', () => {
    expect(forecastCategory(1, '晴')).toBe('sunny');
    expect(forecastCategory(8, '短暫陣雨')).toBe('rain');
    expect(forecastCategory(99, '多雲時陰短暫雷陣雨')).toBe('thunder');
    expect(forecastCategory(null, null)).toBeNull();
  });

  it('reads observation text by the table, then falls back to the forecast running now', () => {
    expect(observedCategory('晴')).toBe('sunny');
    expect(observedCategory('晴有靄')).toBe('fog');
    expect(observedCategory('陰')).toBe('overcast');
    expect(observedCategory(null, { weather_code: 4, weather: '多雲' })).toBe('cloudy');
    expect(observedCategory('看不懂', { weather_code: 15, weather: null })).toBe('thunder');
    expect(observedCategory(null, null)).toBeNull();
  });

  it('orders the text rule thunder, rain, fog, overcast, cloud, sun', () => {
    expect(textCategory('陰有雷陣雨有霧')).toBe('thunder');
    expect(textCategory('多雲局部雨或雪有霧')).toBe('rain');
    expect(textCategory('陰有霾')).toBe('fog');
    expect(textCategory('多雲時陰')).toBe('overcast');
    expect(textCategory('晴時多雲')).toBe('partly-cloudy');
    expect(textCategory('多雲')).toBe('cloudy');
    expect(textCategory('晴')).toBe('sunny');
  });
});
