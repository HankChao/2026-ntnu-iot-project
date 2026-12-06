// The SD card CSV a MAPS box uploads to backfill readings it could not send. Pure.
import type { SensorData } from '../../types';

// null when the file has no data rows.
export function parseBackfillCsv(text: string): { records: Array<{ timestamp: string; sensor: SensorData }>; totalRows: number } | null {
  const lines = text.split(/\r?\n/).filter(line => line.trim().length > 0);
  if (lines.length < 2) return null;

  const header = lines[0].split(',').map(h => h.trim().replace(/^"|"$/g, ''));
  const colIdx = new Map<string, number>();
  header.forEach((h, idx) => colIdx.set(h, idx));

  const records: Array<{ timestamp: string; sensor: SensorData }> = [];
  for (let i = 1; i < lines.length; i++) {
    const cols = lines[i].split(',').map(c => c.trim().replace(/^"|"$/g, ''));
    if (cols.length < header.length) continue;

    const dateStr = cols[colIdx.get('Date') ?? 1] || '';
    const timeStr = cols[colIdx.get('Time') ?? 2] || '';
    const timestamp = `${dateStr}T${timeStr}+08:00`;

    const sensor: SensorData = {};
    const getNum = (name: string) => {
      const idx = colIdx.get(name);
      if (idx !== undefined && cols[idx] !== undefined && cols[idx] !== '') {
        const val = parseFloat(cols[idx]);
        return isNaN(val) ? undefined : val;
      }
      return undefined;
    };

    sensor.temp = getNum('Temperature');
    sensor.humi = getNum('Humidity');
    sensor.pm25_ae = getNum('PM2.5_AE');
    sensor.pm1_ae = getNum('PM1.0_AE');
    sensor.pm10_ae = getNum('PM10.0_AE');
    sensor.illuminance = getNum('Illuminance');
    sensor.co2 = getNum('CO2');
    sensor.tvoc = getNum('TVOC');

    records.push({ timestamp, sensor });
  }
  return { records, totalRows: lines.length - 1 };
}
