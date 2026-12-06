import { describe, expect, it } from 'bun:test';
import { mount } from './helpers';
import { currentValues, stationOptions, weatherRoute } from '../src/routes/weather.route';
import { parseObservationStations, parseRainfallStations } from '../src/services/weather/cwa.client';
import { findTown, parseTownshipLocation, TOWNSHIP_DATASETS } from '../src/services/weather/forecast.client';
import { observationRow, rainRow } from '../src/services/weather/poller';
import { attachOutdoor, rowsOfHistory, stationAt } from '../src/services/weather/observations';
import { WEATHER_FIELDS, type StationSetting } from '../src/db/repositories/weather.repo';
import { codisValue, parseCodisCsv } from '../src/services/weather/codis';

// Shaped like the CWA responses (records.Station[]); checked against the live API on 2026-11-30.
const stationA0003 = {
  StationName: '臺北', StationId: '466920', ObsTime: { DateTime: '2026-11-25T14:00:00+08:00' },
  GeoInfo: { CountyName: '臺北市', TownName: '中正區' },
  WeatherElement: {
    Weather: '晴有靄', VisibilityDescription: '>30', SunshineDuration: '3.4', Now: { Precipitation: '1.5' },
    WindDirection: '60.0', WindSpeed: '2.8', AirTemperature: '22.1', RelativeHumidity: '74', AirPressure: '1015.2', UVIndex: '2',
    GustInfo: { PeakGustSpeed: '6.5', Occurred_at: { WindDirection: '70.0', DateTime: '2026-11-25T13:41:00+08:00' } },
  },
};
const gaugeA0002 = {
  StationName: '臺北', StationId: '466920', ObsTime: { DateTime: '2026-11-25T14:00:00+08:00' },
  GeoInfo: { CountyName: '臺北市', TownName: '中正區' },
  RainfallElement: { Now: { Precipitation: 1.5 }, Past10Min: { Precipitation: 0 }, Past1hr: { Precipitation: 0.5 }, Past24hr: { Precipitation: 1.5 } },
};

describe('CWA observation parsing', () => {
  it('reads only the fields used for drying from O-A0003', () => {
    const [station] = parseObservationStations({ records: { Station: [stationA0003] } }, 'O-A0003-001');
    expect(station).toEqual({
      dataset: 'O-A0003-001', id: '466920', name: '臺北', county: '臺北市', town: '中正區', observed_at: '2026-11-25T14:00:00+08:00',
      weather: '晴有靄', temp: 22.1, hum: 74, rain_mm: 1.5, wind_speed: 2.8, sunshine_h: 3.4,
    });
  });

  it('turns CWA missing-value codes into null instead of numbers', () => {
    const faulty = { ...stationA0003, WeatherElement: { ...stationA0003.WeatherElement, AirTemperature: -99, SunshineDuration: -990, Weather: '-99' } };
    const [station] = parseObservationStations({ records: { Station: [faulty] } }, 'O-A0003-001');
    expect(station).toMatchObject({ temp: null, sunshine_h: null, weather: null });
  });

  it('reads the 1-hour and daily rain from the O-A0002 gauges', () => {
    const [gauge] = parseRainfallStations({ records: { Station: [gaugeA0002] } });
    expect(gauge).toEqual({
      dataset: 'O-A0002-001', id: '466920', name: '臺北', county: '臺北市', town: '中正區', observed_at: '2026-11-25T14:00:00+08:00',
      rain_day_mm: 1.5, rain_1h_mm: 0.5,
    });
  });

  it('maps parsed stations to weather_obs rows', () => {
    const [station] = parseObservationStations({ records: { Station: [stationA0003] } }, 'O-A0003-001');
    expect(observationRow(station!)).toEqual({
      dataset: 'O-A0003-001', station_id: '466920', station_name: '臺北', observed_at: '2026-11-25T14:00:00+08:00',
      temp: 22.1, hum: 74, wind_speed: 2.8, rain_day_mm: 1.5, sunshine_h: 3.4, weather: '晴有靄',
    });
    const [gauge] = parseRainfallStations({ records: { Station: [gaugeA0002] } });
    expect(rainRow(gauge!)).toMatchObject({ dataset: 'O-A0002-001', rain_day_mm: 1.5, rain_1h_mm: 0.5 });
  });

  it('no longer keeps wind direction, pressure, gust, UV or 10-minute rain', () => {
    expect([...WEATHER_FIELDS]).toEqual(['temp', 'hum', 'wind_speed', 'rain_1h_mm', 'rain_day_mm', 'sunshine_h', 'sunshine_1h_h', 'radiation_1h_mj']);
  });
});

describe('Fixed station', () => {
  const [station] = parseObservationStations({ records: { Station: [stationA0003] } }, 'O-A0003-001');
  const [gauge] = parseRainfallStations({ records: { Station: [gaugeA0002] } });

  it('lists stations with a temperature for the picker, sorted by county and town', () => {
    const auto = { ...station!, dataset: 'O-A0001-001', id: 'C0A9C0', name: '社子', town: '士林區', weather: null, sunshine_h: null };
    const broken = { ...station!, id: 'X', temp: null };
    const other = { ...station!, id: '466880', name: '板橋', county: '新北市', town: '板橋區' };
    expect(stationOptions([other, broken, auto, station!], [gauge!])).toEqual([
      { id: '466920', name: '臺北', county: '臺北市', town: '中正區', has_weather: true, has_sunshine: true, has_rain: true },
      { id: 'C0A9C0', name: '社子', county: '臺北市', town: '士林區', has_weather: false, has_sunshine: false, has_rain: false },
      { id: '466880', name: '板橋', county: '新北市', town: '板橋區', has_weather: true, has_sunshine: true, has_rain: false },
    ].sort((a, b) => a.county.localeCompare(b.county, 'zh-Hant') || a.town.localeCompare(b.town, 'zh-Hant')));
  });

  it('shows the station values with the rain of its own gauge', () => {
    expect(currentValues(station, gauge)).toEqual({
      observed_at: '2026-11-25T14:00:00+08:00', weather: '晴有靄', temp: 22.1, hum: 74, wind_speed: 2.8,
      rain_1h_mm: 0.5, rain_day_mm: 1.5, sunshine_h: 3.4,
    });
    expect(currentValues(station, undefined)).toMatchObject({ rain_1h_mm: null, rain_day_mm: 1.5 });
    expect(currentValues(undefined, undefined)).toBeNull();
  });

  const history: StationSetting[] = [
    { station_id: '466920', station_name: '臺北', county: '臺北市', town: '中正區', since: '2026-11-20T00:00:00Z' },
    { station_id: '466880', station_name: '板橋', county: '新北市', town: '板橋區', since: '2026-11-26T00:00:00Z' },
  ];

  it('uses the station in force at each time, and the first one before any setting', () => {
    expect(stationAt(history, Date.parse('2026-11-01T00:00:00Z'))?.station_id).toBe('466920');
    expect(stationAt(history, Date.parse('2026-11-25T23:59:59Z'))?.station_id).toBe('466920');
    expect(stationAt(history, Date.parse('2026-11-26T00:00:00Z'))?.station_id).toBe('466880');
    expect(stationAt([], Date.now())).toBeNull();
  });

  it('keeps only the rows of the station in force when they were observed', () => {
    const rows = [
      { station_id: '466920', observed_at: '2026-11-25T12:00:00Z' },
      { station_id: '466880', observed_at: '2026-11-25T12:00:00Z' }, // polled before the change? not ours yet
      { station_id: '466920', observed_at: '2026-11-26T12:00:00Z' }, // old station after the change
      { station_id: '466880', observed_at: '2026-11-26T12:00:00Z' },
    ];
    expect(rowsOfHistory(rows, history)).toEqual([rows[0], rows[3]]);
  });
});

describe('Township forecast', () => {
  const slot = (start: string, end: string, value: Record<string, string>) => ({ StartTime: start, EndTime: end, ElementValue: [value] });
  const hour = (time: string, value: Record<string, string>) => ({ DataTime: time, ElementValue: [value] });
  // Shape of F-D0047-061 (臺北市), checked against the live API on 2026-11-30.
  const location = {
    LocationName: '中正區',
    WeatherElement: [
      { ElementName: '溫度', Time: [hour('2026-11-30T18:00:00+08:00', { Temperature: '21' }), hour('2026-11-30T21:00:00+08:00', { Temperature: '20' })] },
      { ElementName: '舒適度指數', Time: [hour('2026-11-30T18:00:00+08:00', { ComfortIndex: '20', ComfortIndexDescription: '舒適' })] },
      { ElementName: '3小時降雨機率', Time: [
        slot('2026-11-30T18:00:00+08:00', '2026-11-30T21:00:00+08:00', { ProbabilityOfPrecipitation: '10' }),
        slot('2026-11-30T21:00:00+08:00', '2026-12-01T00:00:00+08:00', { ProbabilityOfPrecipitation: '60' }),
      ] },
      { ElementName: '天氣現象', Time: [
        slot('2026-11-30T21:00:00+08:00', '2026-12-01T00:00:00+08:00', { Weather: '短暫陣雨', WeatherCode: '08' }),
        slot('2026-11-30T18:00:00+08:00', '2026-11-30T21:00:00+08:00', { Weather: '晴', WeatherCode: '01' }),
      ] },
    ],
  };

  it('joins weather, 3-hour rain probability and the temperature at the start of each slot', () => {
    expect(parseTownshipLocation(location)).toEqual([
      { start: '2026-11-30T18:00:00+08:00', end: '2026-11-30T21:00:00+08:00', weather: '晴', weather_code: 1, rain_probability: 10, temp: 21, comfort: '舒適' },
      { start: '2026-11-30T21:00:00+08:00', end: '2026-12-01T00:00:00+08:00', weather: '短暫陣雨', weather_code: 8, rain_probability: 60, temp: 20, comfort: null },
    ]);
  });

  it('finds the town in the response and knows every county dataset', () => {
    expect(findTown({ records: { Locations: [{ Location: [{ LocationName: '大安區' }, location] }] } }, '中正區')).toBe(location);
    expect(findTown({ records: { Locations: [] } }, '中正區')).toBeUndefined();
    expect(Object.keys(TOWNSHIP_DATASETS)).toHaveLength(22);
    expect(TOWNSHIP_DATASETS['臺北市']).toBe('F-D0047-061');
  });
});

describe('Outdoor columns for the clip CSV', () => {
  const t = (minutes: number) => new Date(Date.UTC(2026, 10, 25, 0, 0) + minutes * 60000).toISOString();
  const reading = (minutes: number) => ({ timestamp: t(minutes) }) as { timestamp: string; outdoor?: Record<string, number | null> };

  it('takes each value from the latest observation that has it, within its dataset interval', () => {
    const rows = attachOutdoor([reading(-5), reading(0), reading(5), reading(15), reading(25), reading(65)], [
      { dataset: 'O-A0003-001', observed_at: t(0), temp: 22.456, hum: 70 },
      { dataset: 'O-A0002-001', observed_at: t(0), rain_1h_mm: 0.5 },
      { dataset: 'O-A0003-001', observed_at: t(10), temp: 22.6, hum: null },
    ]);
    expect(rows.map((row) => [row.outdoor!.temp, row.outdoor!.hum, row.outdoor!.rain_1h_mm])).toEqual([
      [null, null, null], // before any observation
      [22.46, 70, 0.5],
      [22.46, 70, 0.5],
      [22.6, 70, 0.5],   // hum missing at 10 min, the 0-min value is still within 20 min
      [22.6, null, null], // 0-min values are now older than 20 min
      [null, null, null], // and the 10-min temperature too
    ]);
  });

  it('keeps hourly CODiS rows valid for the whole following hour', () => {
    const rows = attachOutdoor([reading(30), reading(69), reading(71)], [
      { dataset: 'CODiS', observed_at: t(0), temp: 20, sunshine_1h_h: 0.6, radiation_1h_mj: 1.2 },
    ]);
    expect(rows.map((row) => [row.outdoor!.temp, row.outdoor!.sunshine_1h_h])).toEqual([[20, 0.6], [20, 0.6], [null, null]]);
  });
});

describe('Weather API without a database', () => {
  const app = mount('/weather', weatherRoute);
  const post = (body: unknown) => app.request('/weather/station', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

  it('reports 503 instead of an empty list when the database is not available', async () => {
    const response = await app.request('/weather/stored');
    expect(response.status).toBe(503);
    expect(((await response.json()) as { poller?: unknown }).poller).toBeDefined();
    expect((await app.request('/weather/station')).status).toBe(503);
    expect((await app.request('/weather/current')).status).toBe(503);
  });

  it('rejects ranges over 7 days', async () => {
    expect((await app.request('/weather/stored?start=2026-11-01T00:00:00Z&end=2026-11-20T00:00:00Z')).status).toBe(400);
  });

  it('checks the station id first, then answers 503', async () => {
    expect((await post({})).status).toBe(400);
    expect((await post({ station_id: '臺北' })).status).toBe(400);
    expect((await post({ station_id: '466920' })).status).toBe(503);
  });
});

describe('CODiS hourly CSV import', () => {
  const station = { id: '466920', name: '臺北' };
  const chinese = [
    '測站,臺北',
    '觀測時間(hour),測站氣壓(hPa),氣溫(℃),相對溼度(%),風速(m/s),風向(360degree),最大瞬間風(m/s),最大瞬間風風向(360degree),降水量(mm),日照時數(hour),全天空日射量(MJ/㎡),紫外線指數',
    'ObsTime,StnPres,Temperature,RH,WS,WD,WSGust,WDGust,Precp,SunShine,GloblRad,UVI',
    '13,1013.0,25.5,55,3.1,100,7.8,110,T,0.8,1.85,4',
    '24,1014.8,20.2,82,X,V,5.0,/,0.5,,0.00,0',
  ].join('\r\n');

  it('maps Chinese titles, stores hour H as the end of the hour and rolls 24 over to the next day', () => {
    const { rows, skipped } = parseCodisCsv(chinese, station, '2026-11-14');
    expect(skipped).toBe(0);
    expect(rows.map((row) => new Date(row.observed_at).toISOString())).toEqual(['2026-11-14T05:00:00.000Z', '2026-11-14T16:00:00.000Z']);
    expect(rows[0]).toEqual({ dataset: 'CODiS', station_id: '466920', station_name: '臺北', observed_at: rows[0]!.observed_at,
      temp: 25.5, hum: 55, wind_speed: 3.1, rain_1h_mm: 0, sunshine_1h_h: 0.8, radiation_1h_mj: 1.85 });
    // Pressure, wind direction, gust and UV columns are skipped; X (fault) is missing, not zero.
    expect(rows[1]).toMatchObject({ wind_speed: null, rain_1h_mm: 0.5, sunshine_1h_h: null });
  });

  it('reads files with English codes and full date-times, and needs --date for hour-only files', () => {
    const english = 'ObsTime,Temperature,RH,Precp\n2026-11-14 01:00,21.4,76,0.0\n"2026/11/14 02:00",21.0,79,T\n';
    expect(parseCodisCsv(english, station).rows.map((row) => [new Date(row.observed_at).toISOString(), row.temp, row.rain_1h_mm]))
      .toEqual([['2026-11-13T17:00:00.000Z', 21.4, 0], ['2026-11-13T18:00:00.000Z', 21, 0]]);
    expect(parseCodisCsv(chinese, station).rows).toHaveLength(0);
  });

  it('refuses files that are not hourly observations', () => {
    expect(() => parseCodisCsv('a,b\n1,2\n', station)).toThrow('標題列');
    expect(() => parseCodisCsv('觀測時間,降水量\n2026-11-14 01:00,0\n', station)).toThrow('氣溫');
  });

  it('treats trace and missing-value codes by field', () => {
    expect(codisValue('T', 'rain_1h_mm')).toBe(0);
    expect(codisValue('T', 'temp')).toBeNull();
    expect(codisValue('-9.8', 'rain_1h_mm')).toBeNull();
    expect(codisValue('-3.5', 'temp')).toBe(-3.5);
    expect(codisValue('-99.5', 'temp')).toBeNull();
    expect(codisValue('&', 'rain_1h_mm')).toBeNull();
  });
});
