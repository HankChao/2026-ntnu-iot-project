// `make seed`: writes the demo data (free clips 衣夾-02～06, garments, past records; all is_demo = true)
// once. If demo clips already exist it does nothing; rebuild them with 重設示範資料 instead.
import { dbClient } from '../src/db/client';
import { ensureClothesSchema, ensureDetectionSchema, ensureDryingSchema } from '../src/db/schema';
import { seedDemoData } from '../src/services/clothes/demo.service';

if (!(await dbClient.connect(3, 1000))) {
  console.error('無法連線到資料庫，示範資料沒有寫入。');
  process.exit(1);
}
try {
  await ensureClothesSchema();
  await ensureDryingSchema();
  await ensureDetectionSchema();
  if (await seedDemoData()) console.log('已寫入示範資料：衣夾-02～06（都空著）、8 件衣物、14 筆過去的紀錄（is_demo = true）。');
  else console.log('示範資料已經存在，略過。要重來請到晾衣紀錄頁按「重設示範資料」。');
} catch (error) {
  console.error('示範資料沒有寫入：', (error as Error).message);
  process.exitCode = 1;
} finally {
  await dbClient.close();
}
