// 用真的 CWA_API_KEY 抓一次，印出測站解析後的值和原始欄位，確認解析路徑沒有落空。
// 用法：docker compose exec -T app bun scripts/check-weather.ts [--station 466920]
//   沒帶 --station 就用網頁上設定的固定測站（weather_stations）。
// 不寫資料庫。值是 null 但原始欄位有數字 → 解析路徑要改（src/weather/cwa.ts、forecast.ts）。
import { dbClient } from '../src/db/client';
import {
  fetchDataset, OBSERVATION_DATASETS, parseObservationStations, parseRainfallStations, RAIN_DATASET,
} from '../src/services/weather/cwa.client';
import { findTown, parseTownshipLocation, TOWNSHIP_DATASETS } from '../src/services/weather/forecast.client';
import { ensureWeatherSchema } from '../src/db/schema';
import { currentStation } from '../src/db/repositories/weather.repo';

const args = process.argv.slice(2);
const flag = args.indexOf('--station');
let stationId = flag >= 0 ? args[flag + 1] ?? '' : '';
if (!stationId) {
  if (await dbClient.connect()) {
    await ensureWeatherSchema();
    stationId = (await currentStation())?.station_id ?? '';
    await dbClient.close();
  }
}
if (!stationId) {
  console.error('沒有測站：用 --station <站號>，或先在網頁的戶外天氣頁設定測站');
  process.exit(2);
}

const rawStation = (json: any) => (json?.records?.Station ?? []).find((item: any) => (item.StationId ?? item.StationID) === stationId);
let problems = 0;
let place: { county: string; town: string } | null = null;
for (const dataset of OBSERVATION_DATASETS) {
  const json = await fetchDataset(dataset).catch((error) => { console.error(`${dataset}: ${error.message}`); problems += 1; return null; });
  if (!json) continue;
  const station = parseObservationStations(json, dataset).find((item) => item.id === stationId);
  if (!station) { console.log(`${dataset}: 沒有測站 ${stationId}`); continue; }
  place = { county: station.county, town: station.town };
  console.log(`\n=== ${dataset} ${station.name}（${station.id}）===`);
  console.log('解析結果：', station);
  console.log('原始 WeatherElement：', JSON.stringify(rawStation(json)?.WeatherElement, null, 1));
}
const json = await fetchDataset(RAIN_DATASET).catch((error) => { console.error(`${RAIN_DATASET}: ${error.message}`); problems += 1; return null; });
if (json) {
  const gauge = parseRainfallStations(json).find((item) => item.id === stationId);
  if (!gauge) console.log(`${RAIN_DATASET}: 這個站號沒有雨量計，雨量欄會是空的`);
  else {
    console.log(`\n=== ${RAIN_DATASET} ${gauge.name}（${gauge.id}）===`);
    console.log('解析結果：', gauge);
    console.log('原始 RainfallElement：', JSON.stringify(rawStation(json)?.RainfallElement, null, 1));
  }
}
if (place && TOWNSHIP_DATASETS[place.county]) {
  const dataset = TOWNSHIP_DATASETS[place.county]!;
  const forecastJson = await fetchDataset(dataset, undefined, { LocationName: place.town })
    .catch((error) => { console.error(`${dataset}: ${error.message}`); problems += 1; return null; });
  const location = forecastJson && findTown(forecastJson, place.town);
  if (!location) console.log(`${dataset}: 找不到${place.county}${place.town}`);
  else {
    console.log(`\n=== ${dataset} ${place.county}${place.town}（前 3 段）===`);
    console.log(parseTownshipLocation(location).slice(0, 3));
  }
}
process.exit(problems ? 1 : 0);
