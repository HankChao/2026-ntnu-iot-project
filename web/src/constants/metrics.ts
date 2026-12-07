// ==============================================================================
// Metric Definitions & Configurations for MAPS 6.0 (23 Total Items)
// ==============================================================================

export type MetricGroup = 'weather' | 'pm' | 'gas' | 'light' | 'system';

// How a value is shown on the air box detail page: one decimal, a whole number, or a CO2 reading
// (whole number; out of the sensor's range = still warming up → 「暖機中」).
export type MetricFormat = 'decimal' | 'integer' | 'co2';

export interface MetricDefinition {
  key: string;
  label: string;
  shortLabel: string;
  unit: string;
  color: string;
  group: MetricGroup;
  chip: string;
  // The live card on the air box detail page (components/airbox/SensorMetricsGrid.vue).
  card: { label: string; unit?: string; format: MetricFormat; highlight?: boolean };
}

// label: history page selector; card*: the group cards on the detail page.
export const METRIC_GROUPS: Array<{ id: MetricGroup; label: string; cardTitle: string; cardChip: string; columns: 2 | 3 | 4 }> = [
  { id: 'weather', label: '氣候溫濕度 (SHT3x)', cardTitle: '氣候溫濕度', cardChip: 'SHT3x', columns: 2 },
  { id: 'pm', label: '懸浮微粒 (PMS7003)', cardTitle: '懸浮微粒 (大氣環境 AE / 標準顆粒 SP)', cardChip: 'PMS7003 (6項)', columns: 3 },
  { id: 'gas', label: '氣體與空氣品質 (S8 / SGP30)', cardTitle: '氣體與空氣品質指標', cardChip: 'Senseair S8 / SGP30 (8項)', columns: 4 },
  { id: 'light', label: '光學照度色彩 (TCS34725)', cardTitle: '光學色彩與照度', cardChip: 'TCS34725 (6項)', columns: 3 },
  { id: 'system', label: '主機狀態 (Raspberry Pi)', cardTitle: '主機系統監控', cardChip: 'Raspberry Pi', columns: 2 },
];

// A CO2 reading outside 0–10000 ppm means the S8 is still warming up.
export const co2Valid = (value: number | null | undefined) => value != null && value >= 0 && value <= 10000;

export function formatMetric(value: number | null | undefined, format: MetricFormat): string {
  if (format === 'co2') return co2Valid(value) ? String(Math.round(value!)) : '暖機中';
  if (value === undefined || value === null) return '-';
  return format === 'decimal' ? Number(value).toFixed(1) : String(Math.round(value));
}

export const METRIC_DEFINITIONS: Record<string, MetricDefinition> = {
  // 1. Weather (SHT3x)
  temp: { key: 'temp', label: '環境溫度 (°C)', shortLabel: '溫度', unit: '°C', color: '#e11d48', group: 'weather', chip: 'SHT3x', card: { label: '環境溫度', format: 'decimal' } },
  humi: { key: 'humi', label: '相對濕度 (%)', shortLabel: '濕度', unit: '%', color: '#0284c7', group: 'weather', chip: 'SHT3x', card: { label: '相對濕度', unit: '%RH', format: 'decimal' } },

  // 2. Particulate Matter (PMS7003)
  pm1_ae: { key: 'pm1_ae', label: 'PM1.0 大氣 (µg/m³)', shortLabel: 'PM1.0 AE', unit: 'µg/m³', color: '#64748b', group: 'pm', chip: 'PMS7003', card: { label: 'PM1.0 (大氣 AE)', format: 'integer' } },
  pm25_ae: { key: 'pm25_ae', label: 'PM2.5 大氣 (µg/m³)', shortLabel: 'PM2.5 AE', unit: 'µg/m³', color: '#d97706', group: 'pm', chip: 'PMS7003', card: { label: 'PM2.5 (大氣 AE)', format: 'integer', highlight: true } },
  pm10_ae: { key: 'pm10_ae', label: 'PM10 大氣 (µg/m³)', shortLabel: 'PM10 AE', unit: 'µg/m³', color: '#ca8a04', group: 'pm', chip: 'PMS7003', card: { label: 'PM10 (大氣 AE)', format: 'integer' } },
  pm1_sp: { key: 'pm1_sp', label: 'PM1.0 標準 (µg/m³)', shortLabel: 'PM1.0 SP', unit: 'µg/m³', color: '#78716c', group: 'pm', chip: 'PMS7003', card: { label: 'PM1.0 (標準 SP)', format: 'integer' } },
  pm25_sp: { key: 'pm25_sp', label: 'PM2.5 標準 (µg/m³)', shortLabel: 'PM2.5 SP', unit: 'µg/m³', color: '#b45309', group: 'pm', chip: 'PMS7003', card: { label: 'PM2.5 (標準 SP)', format: 'integer' } },
  pm10_sp: { key: 'pm10_sp', label: 'PM10 標準 (µg/m³)', shortLabel: 'PM10 SP', unit: 'µg/m³', color: '#a16207', group: 'pm', chip: 'PMS7003', card: { label: 'PM10 (標準 SP)', format: 'integer' } },

  // 3. Gases (Senseair S8 & Sensirion SGP30)
  co2: { key: 'co2', label: 'CO2 即時 (ppm)', shortLabel: 'CO2', unit: 'ppm', color: '#16a34a', group: 'gas', chip: 'Senseair S8', card: { label: '即時 CO2', format: 'co2', highlight: true } },
  ave_co2: { key: 'ave_co2', label: 'CO2 平均 (ppm)', shortLabel: 'Ave CO2', unit: 'ppm', color: '#059669', group: 'gas', chip: 'Senseair S8', card: { label: '滾動平均 CO2', format: 'integer' } },
  tvoc: { key: 'tvoc', label: 'TVOC 揮發有機物 (ppb)', shortLabel: 'TVOC', unit: 'ppb', color: '#9333ea', group: 'gas', chip: 'SGP30', card: { label: 'TVOC 揮發有機物', format: 'integer', highlight: true } },
  eco2: { key: 'eco2', label: 'eCO2 等效二氧化碳 (ppm)', shortLabel: 'eCO2', unit: 'ppm', color: '#7c3aed', group: 'gas', chip: 'SGP30', card: { label: 'eCO2 等效 CO2', format: 'integer' } },
  s_h2: { key: 's_h2', label: 'H2 氫氣訊號 (Raw)', shortLabel: 'Raw H2', unit: 'Raw', color: '#8b5cf6', group: 'gas', chip: 'SGP30', card: { label: 'H2 氫氣訊號 (Raw)', format: 'integer' } },
  s_ethanol: { key: 's_ethanol', label: 'Ethanol 乙醇訊號 (Raw)', shortLabel: 'Raw Ethanol', unit: 'Raw', color: '#a855f7', group: 'gas', chip: 'SGP30', card: { label: 'Ethanol 乙醇 (Raw)', format: 'integer' } },
  baseline_tvoc: { key: 'baseline_tvoc', label: 'TVOC 基線 (Raw)', shortLabel: 'TVOC Base', unit: 'Raw', color: '#c084fc', group: 'gas', chip: 'SGP30', card: { label: 'TVOC 基線 (Raw)', format: 'integer' } },
  baseline_eco2: { key: 'baseline_eco2', label: 'eCO2 基線 (Raw)', shortLabel: 'eCO2 Base', unit: 'Raw', color: '#d8b4fe', group: 'gas', chip: 'SGP30', card: { label: 'eCO2 基線 (Raw)', format: 'integer' } },

  // 4. Optical (TCS34725)
  illuminance: { key: 'illuminance', label: '環境照度 (Lux)', shortLabel: '照度', unit: 'Lux', color: '#2563eb', group: 'light', chip: 'TCS34725', card: { label: '環境照度', format: 'integer', highlight: true } },
  color_temp: { key: 'color_temp', label: '相關色溫 (K)', shortLabel: '色溫', unit: 'K', color: '#0d9488', group: 'light', chip: 'TCS34725', card: { label: '相關色溫', format: 'integer' } },
  ch_r: { key: 'ch_r', label: '紅光通道 (Raw)', shortLabel: 'Red', unit: 'Raw', color: '#dc2626', group: 'light', chip: 'TCS34725', card: { label: '紅光 Red 通道', format: 'integer' } },
  ch_g: { key: 'ch_g', label: '綠光通道 (Raw)', shortLabel: 'Green', unit: 'Raw', color: '#16a34a', group: 'light', chip: 'TCS34725', card: { label: '綠光 Green 通道', format: 'integer' } },
  ch_b: { key: 'ch_b', label: '藍光通道 (Raw)', shortLabel: 'Blue', unit: 'Raw', color: '#2563eb', group: 'light', chip: 'TCS34725', card: { label: '藍光 Blue 通道', format: 'integer' } },
  ch_c: { key: 'ch_c', label: '全光通道 (Raw)', shortLabel: 'Clear', unit: 'Raw', color: '#475569', group: 'light', chip: 'TCS34725', card: { label: '全光 Clear 通道', format: 'integer' } },

  // 5. System (Host Pi)
  cpu_temp: { key: 'cpu_temp', label: '主機 CPU 溫度 (°C)', shortLabel: 'CPU 溫', unit: '°C', color: '#ea580c', group: 'system', chip: 'Host Pi', card: { label: '樹莓派 CPU 溫度', format: 'decimal' } },
};
