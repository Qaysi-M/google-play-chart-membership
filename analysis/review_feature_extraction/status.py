"""Read-only status for the unattended extraction run."""
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
log = ROOT / 'scratch/outputs/review_feature_extraction'
progress = json.loads((log / 'run/progress.json').read_text(encoding='utf-8'))
db = sqlite3.connect(f'file:{(ROOT / "data/interim/review_feature_extraction/v1/labels.sqlite").as_posix()}?mode=ro', uri=True)
progress['failed_batches'] = db.execute('SELECT COUNT(*) FROM batch_tasks WHERE status="failed"').fetchone()[0]
error_bytes = (log / 'batch_run_errors.log').read_bytes()
error_encoding = 'utf-16' if error_bytes.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
progress['batch_errors'] = error_bytes.decode(error_encoding, errors='replace')[-2000:]
manifest = ROOT / 'data/processed/play_store_review_features/v1/manifest.json'
progress['final_release_complete'] = manifest.exists() and json.loads(manifest.read_text(encoding='utf-8')).get('complete', False)
db.close()
print(json.dumps(progress))
