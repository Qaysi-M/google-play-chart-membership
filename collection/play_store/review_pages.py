"""Parse review RPCs without conflating empty pages with request/parser failures."""
import json
from google_play_scraper import Sort
from google_play_scraper.constants.regex import Regex
from google_play_scraper.constants.request import Formats
from google_play_scraper.utils import request


def decode_page(body):
    matches = Regex.REVIEWS.findall(body)
    if not matches:
        raise ValueError('Review response is missing its RPC envelope')
    envelope = json.loads(matches[0])
    rpc = envelope[0]
    if rpc[0] != 'wrb.fr' or rpc[1] != 'oCPfdb' or not isinstance(rpc[2], str):
        raise ValueError('Unexpected review RPC result')
    result = json.loads(rpc[2])
    if not isinstance(result, list) or len(result) < 3:
        raise ValueError('Unexpected review payload shape')
    items, cursor_field = result[0], result[-2]
    if cursor_field is None or cursor_field == []:
        token = None
    elif isinstance(cursor_field, list) and isinstance(cursor_field[-1], str):
        token = cursor_field[-1]
    else:
        raise ValueError('Unexpected review cursor shape')
    # Observed valid empty result: [null, null, server_metadata]. Do not
    # convert a missing RPC, a null whole payload, or malformed JSON to empty.
    if items is None and token is None:
        items = []
    if not isinstance(items, list):
        raise ValueError('Unexpected review rows')
    return items, token


def fetch_page(app_id, cursor, count):
    url = Formats.Reviews.build(lang='en', country='us')
    body = Formats.Reviews.build_body(app_id, Sort.NEWEST.value, count, 'null', 'null', cursor)
    response = request.post(url, body, {'content-type': 'application/x-www-form-urlencoded'})
    return decode_page(response)
