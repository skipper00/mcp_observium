"""Read-only traffic exports. No filesystem/DB access to Observium."""
import math
import re
import time
from urllib.parse import urlsplit, urlunsplit
import httpx

WIDTH = 3000  # Fixed export policy: never silently change consolidation by caller.
SCALE = {'': 1, 'k': 1e3, 'K': 1e3, 'M': 1e6, 'G': 1e9, 'T': 1e12, 'm': 1e-3, 'u': 1e-6, 'n': 1e-9}

def time_range(start, end):
    now = int(time.time())
    if start is None and end is None:
        return now - 30 * 86400, now
    if start is None or end is None or not 0 <= start < end <= now or end - start > 366 * 86400:
        raise ValueError('Provide both Unix UTC start/end, past range, maximum 366 days')
    return start, end

def display_value(raw):
    m = re.fullmatch(r'\s*([+-]?\d+(?:\.\d+)?)\s*([kKMGTmun]?)\s*', raw)
    if not m:
        return {'raw': raw, 'bps': None, 'rounding_tolerance_bps': None}
    number, suffix = m.groups()
    decimals = len(number.split('.')[1]) if '.' in number else 0
    return {'raw': raw, 'bps': float(number) * SCALE[suffix],
            'rounding_tolerance_bps': .5 * 10 ** (-decimals) * SCALE[suffix]}

def legend_stats(meta):
    items = meta.get('gprints', [])
    headers = [v.get('comment', '') for v in items if isinstance(v, dict)]
    if not any(re.search(r'Bits/s\s+Last\s+Avg\s+Max\s+95th', h) for h in headers):
        raise ValueError('Unsupported legend units or layout')
    result = {}
    for i, item in enumerate(items):
        label = str(item.get('line', '')).strip().lower()
        if label not in ('in', 'out'):
            continue
        values = []
        for following in items[i+1:]:
            if 'gprint' not in following:
                break
            values.append(display_value(following['gprint']))
        if len(values) != 4 or label in result:
            raise ValueError('Ambiguous traffic statistics legend')
        result[label] = dict(zip(('last', 'average', 'maximum', 'percentile95'), values))
    if set(result) != {'in', 'out'}:
        raise ValueError('Traffic legend missing IN/OUT')
    return result

def normalize(payload, start, end):
    meta, data = payload['meta'], payload['data']
    step, first, last = meta['step'], meta['start'], meta['end']
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (step, first, last)) or step <= 0 or last <= first:
        raise ValueError('Invalid export time axis')
    if not isinstance(data, list) or len(data) > 100000 or len(data) not in ((last-first)//step, (last-first)//step+1) or (last-first) % step:
        raise ValueError('Inconsistent export rows/time axis')
    labels = [str(v).strip().lower() for v in meta['legend']]
    if labels.count('in') != 1 or labels.count('out') != 1:
        raise ValueError('Ambiguous traffic series')
    stats = legend_stats(meta)
    indices = [labels.index('in'), labels.index('out')]
    samples = []
    for i, row in enumerate(data):
        if not isinstance(row, list) or len(row) != len(labels):
            raise ValueError('Invalid export row shape')
        timestamp = first + i * step  # Same labels as graph.php CSV export.
        if not start <= timestamp < end:
            continue
        values = []
        for direction, idx in enumerate(indices):
            value = row[idx]
            if value is None or (isinstance(value, (float, int)) and not math.isfinite(value)):
                values.append(None)
                continue
            if isinstance(value, bool) or not isinstance(value, (float, int)) or (direction == 0 and value < 0) or (direction == 1 and value > 0):
                raise ValueError('Unexpected traffic value/sign convention')
            values.append(float(value) if direction == 0 else -float(value))
        samples.append({'timestamp': timestamp, 'in_bps': values[0], 'out_bps': values[1]})
    expected = (end - start + step - 1) // step
    quality = {}
    for direction in ('in', 'out'):
        valid = sum(s[direction+'_bps'] is not None for s in samples)
        quality[direction] = {'valid_samples': valid, 'missing_samples': len(samples)-valid,
                              'coverage_fraction': min(1.0, valid / expected)}
    return {'requested_start': start, 'requested_end': end, 'export_start': first,
            'export_end': last, 'step_seconds': step, 'unit': 'bits/s', 'timezone': 'UTC',
            'timestamp_convention': 'export_start + row_index * step; selected [start,end)',
            'export_width': WIDTH, 'source': 'Observium graph.php JSON port_bits',
            'quality': quality, 'expected_samples': expected, 'samples': samples,
            'observium_statistics': stats,
            'limitations': ['Consolidated graph data, not original accounting samples.',
                            'Observium legend uses its aligned export range; MCP uses requested [start,end).',
                            'Statistics may differ by consolidation, missing data, boundaries and percentile method.']}

def fetch_history(base, auth, query, port_id, start=None, end=None):
    start, end = time_range(start, end)
    if port_id <= 0:
        raise ValueError('port_id must be positive')
    payload = query('/ports/' + str(port_id) + '/')
    rows = payload.get('ports', payload.get('port'))
    candidates = [rows] if isinstance(rows, dict) and 'port_id' in rows else rows.values() if isinstance(rows, dict) else rows or []
    port = next((p for p in candidates if str(p.get('port_id')) == str(port_id)), None)
    if not port:
        raise RuntimeError('Port not found or not permitted')
    u = urlsplit(base)
    url = urlunsplit((u.scheme, u.netloc, '/graph.php', '', ''))
    params = {'type': 'port_bits', 'id': port_id, 'from': start, 'to': end,
              'width': WIDTH, 'height': 400, 'legend': 'yes', 'format': 'json'}
    try:
        with httpx.Client(auth=auth, timeout=40, verify=True) as client:
            with client.stream('GET', url, params=params) as response:
                response.raise_for_status()
                if response.headers.get('content-type', '').split(';')[0] != 'application/json':
                    raise ValueError('Expected JSON')
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > 5 * 1024 * 1024:
                        raise ValueError('Export too large')
        import json
        history = normalize(json.loads(content), start, end)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        raise RuntimeError('Observium traffic export unavailable or unsupported') from None
    history['port'] = {k: port.get(k) for k in ('port_id', 'device_id', 'ifName', 'ifAlias', 'ifSpeed')}
    return history

def calculate(history, direction, percentile, minimum_coverage):
    if direction not in ('in', 'out') or not math.isfinite(percentile) or not 0 < percentile <= 100:
        raise ValueError('direction must be in/out and percentile in (0,100]')
    if not math.isfinite(minimum_coverage) or not 0 <= minimum_coverage <= 1:
        raise ValueError('minimum_coverage must be in [0,1]')
    quality = history['quality'][direction]
    values = sorted(s[direction+'_bps'] for s in history['samples'] if s[direction+'_bps'] is not None)
    summary = {k: v for k, v in history.items() if k != 'samples'}
    summary.update(direction=direction, percentile=percentile, method='nearest_rank: sorted[ceil(p/100*n)-1]; missing excluded', minimum_coverage=minimum_coverage)
    if not values or quality['coverage_fraction'] < minimum_coverage:
        summary.update(status='insufficient_data', value_bps=None, value_mbps=None)
        return summary
    value = values[math.ceil(percentile / 100 * len(values))-1]
    summary.update(status='ok', value_bps=value, value_mbps=value/1e6)
    if percentile == 95:
        reference = history['observium_statistics'][direction]['percentile95']
        ref = reference['bps']
        summary['comparison'] = {'observium_95_bps': ref, 'observium_95_display': reference['raw'],
                                 'difference_bps': value-ref if ref is not None else None,
                                 'within_display_rounding': abs(value-ref) <= reference['rounding_tolerance_bps'] if ref is not None else None}
    return summary
