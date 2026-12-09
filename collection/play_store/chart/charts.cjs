// Optional chart adapter: npm ci --prefix collection/play_store/chart
// Python remains the collection driver. This library supports chart pagination.
async function main() {
  const { default: gplay } = await import('google-play-scraper');
  const [category, country, lang] = process.argv.slice(2);
  if (!category || !country || !lang) throw new Error('category country language required');
  const apps = await gplay.list({category, country, lang,
    collection: gplay.collection.TOP_FREE, num: 200, fullDetail: false});
  if (!Array.isArray(apps) || !apps.length) throw new Error('No chart entries returned');
  process.stdout.write(JSON.stringify(apps));
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
