"""Paced, verified HTTP with immutable compressed response receipts."""
import contextvars
import gzip
import hashlib
import importlib
import io
import json
import os
import ssl
import uuid
from pathlib import Path
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.request import urlopen
from urllib.error import HTTPError
from shared_pacing import SharedPacer

task_context = contextvars.ContextVar('task_context', default={})


def install_transport(directory, interval=0.25):
    directory.mkdir(parents=True, exist_ok=True)
    shared_path = os.environ.get('PLAY_STORE_RATE_DB')
    # Standalone runs use the same recovery algorithm with a run-local schedule.
    local_path = Path(__file__).resolve().parents[2] / 'data/interim/play_store' / directory.parent.name / 'request_pacing.sqlite'
    shared = SharedPacer(shared_path or local_path)
    ssl._create_default_https_context = ssl.create_default_context

    def paced_open(request):
        is_search = task_context.get().get('stage') == 'search'
        shared.wait(is_search)
        uid = uuid.uuid4().hex
        receipt = dict(task_context.get(), requested_at=datetime.now(timezone.utc).isoformat(),
                       url=getattr(request, 'full_url', request))
        request_body = getattr(request, 'data', None)
        if request_body:
            with gzip.open(directory / (uid + '.request.gz'), 'wb') as handle:
                handle.write(request_body)
        try:
            with urlopen(request, timeout=40, context=ssl.create_default_context()) as response:
                body = response.read()
                receipt.update(http_status=response.status, sha256=hashlib.sha256(body).hexdigest(),
                               bytes=len(body))
            with gzip.open(directory / (uid + '.response.gz'), 'wb') as handle:
                handle.write(body)
            shared.success()
            return io.BytesIO(body)
        except Exception as error:
            receipt['error'] = str(error)
            if isinstance(error, HTTPError):
                receipt['http_status'] = error.code
                if error.code in (429, 503):
                    retry_after = error.headers.get('Retry-After', '120')
                    receipt['retry_after'] = retry_after
                    try:
                        cooldown = max(120, float(retry_after))
                    except ValueError:
                        try:
                            cooldown = max(120, (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds())
                        except (ValueError, TypeError):
                            cooldown = 120
                    shared.cooldown(cooldown)
            raise
        finally:
            (directory / (uid + '.json')).write_text(json.dumps(receipt), encoding='utf-8')

    module = importlib.import_module('google_play_scraper.utils.request')
    module.urlopen = paced_open
    # The collection driver supplies retries. Avoid multiplying three outer
    # retries by three hidden library retries for each slow RPC request.
    module.MAX_RETRIES = 1
    return shared

