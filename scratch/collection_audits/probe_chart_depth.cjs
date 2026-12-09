// Diagnostic requests only; preserve the original collection snapshots.
const fs = require('node:fs');
const path = require('node:path');

async function main() {
  const { default: gplay } = await import('../../collection/play_store/chart/node_modules/google-play-scraper/index.js');
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const output = path.join('scratch/outputs/chart_depth', stamp);
  fs.mkdirSync(output, { recursive: true });
  const summary = [];
  for (const category of ['BEAUTY', 'COMICS', 'EVENTS', 'LIBRARIES_AND_DEMO', 'PARENTING', 'ART_AND_DESIGN']) {
    for (const num of [200, 500]) {
      const prefix = path.join(output, `${category}_${num}`);
      const receipts = [];
      try {
        const apps = await gplay.list({ category, num, country: 'us', lang: 'en',
          collection: gplay.collection.TOP_FREE, fullDetail: false,
          requestOptions: { timeout: { request: 30000 }, retry: { limit: 0 },
            hooks: { afterResponse: [response => {
              fs.writeFileSync(`${prefix}_response_${receipts.length + 1}.txt`, response.body);
              const envelope = JSON.parse(response.body.split('\n')[3]);
              const data = JSON.parse(envelope[0][2]);
              const rows = data?.[0]?.[1]?.[0]?.[28]?.[0];
              receipts.push({ status: response.statusCode, url: response.url,
                response_chart_rows: Array.isArray(rows) ? rows.length : null });
              return response;
            }] }
          }
        });
        const record = { checked_at: new Date().toISOString(), category, requested: num,
          returned: apps.length, unique_ids: new Set(apps.map(app => app.appId)).size, receipts };
        fs.writeFileSync(`${prefix}.json`, JSON.stringify({ ...record, apps }, null, 2));
        summary.push(record);
        console.log(JSON.stringify(record));
      } catch (error) {
        const record = { category, requested: num, error: error.message, receipts };
        summary.push(record);
        console.log(JSON.stringify(record));
        if (error.status === 429 || error.status === 503) break;
      }
      await new Promise(resolve => setTimeout(resolve, 1500));
    }
  }
  fs.writeFileSync(path.join(output, 'summary.json'), JSON.stringify(summary, null, 2));
  console.log(`Saved diagnostic responses to ${output}`);
}
main().catch(error => { console.error(error); process.exitCode = 1; });
