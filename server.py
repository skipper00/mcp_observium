import base64
import json
import os
import re
import time
from inspect import cleandoc
from io import BytesIO
from urllib.parse import urlsplit, urlunsplit
import httpx
from PIL import Image as PILImage
from mcp.server.fastmcp import FastMCP
from mcp.types import ImageContent, TextContent, ToolAnnotations

import traffic


INSTANCE = os.getenv('MCP_INSTANCE_NAME', '').strip()
DESCRIPTION = os.getenv('MCP_INSTANCE_DESCRIPTION', '').strip()
if INSTANCE and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,62}', INSTANCE):
    raise ValueError('Invalid MCP_INSTANCE_NAME')
if DESCRIPTION and (not INSTANCE or len(DESCRIPTION) > 256 or not DESCRIPTION.isprintable()):
    raise ValueError('MCP_INSTANCE_DESCRIPTION requires a name and up to 256 printable characters')


def with_instance(payload):
    if not INSTANCE:
        return payload
    return {**payload, 'mcp_instance': INSTANCE}


def create_server():
    return FastMCP(
        INSTANCE or 'Observium',
        host=os.getenv('MCP_HOST', '127.0.0.1'),
        port=int(os.getenv('MCP_PORT', '8000')),
        streamable_http_path=os.getenv('MCP_PATH', '/mcp/'),
        stateless_http=True,
        json_response=True,
    )


server = create_server()
BASE = os.environ['OBSERVIUM_URL'].rstrip('/')
AUTH = (os.environ['OBSERVIUM_USER'], os.environ['OBSERVIUM_TOKEN'])


def instance_tool(**options):
    """Preserve native tool names. LiteLLM owns the gateway prefix."""
    def register(func):
        if INSTANCE:
            context = f'Observium instance: {INSTANCE}.'
            if DESCRIPTION:
                context += f' {DESCRIPTION}'
            options['description'] = f'{context}\n{cleandoc(func.__doc__)}'
        return server.tool(**options)(func)
    return register


def query(path, params=None):
    try:
        with httpx.Client(auth=AUTH, timeout=20, verify=True) as client:
            response = client.get(BASE + path, params=params)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError('Observium request failed') from exc

def safe(value):
    if isinstance(value, list):
        return [safe(v) for v in value]
    if isinstance(value, dict):
        return {k: safe(v) for k, v in value.items() if not any(s in k.lower() for s in ('password', 'passwd', 'token', 'community', 'authpass', 'cryptopass', 'secret'))}
    return value

@instance_tool()
def search_devices(hostname: str = '') -> dict:
    """Search Observium devices by hostname; empty hostname lists devices."""
    return with_instance(safe(query('/devices/', {'hostname': hostname} if hostname else None)))

@instance_tool()
def get_device(hostname_or_id: str) -> dict:
    """Get details of a device by its exact hostname or Observium ID."""
    from urllib.parse import quote
    return with_instance(safe(query('/devices/' + quote(hostname_or_id, safe='') + '/')))

@instance_tool()
def get_device_ports(device_id: int) -> dict:
    """List interfaces and their status for an Observium device ID."""
    return with_instance(safe(query('/ports/', {'device_id': device_id})))

@instance_tool()
def search_ports_by_alias(alias: str) -> dict:
    """Find interfaces by their description (ifAlias)."""
    return with_instance(safe(query('/ports/', {'ifAlias': alias})))

@instance_tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True))
def get_port_graph(port_id: int, period_seconds: int | None = None,
                   start: int | None = None, end: int | None = None) -> list[TextContent | ImageContent]:
    """Return the traffic graph as an MCP image for visual analysis (IN/OUT, bits/s).

    Use Observium port_id, NOT SNMP ifIndex. Default: last 24 hours.
    Specify period_seconds OR both start/end Unix UTC seconds (max 366 days).
    Inspect the returned image for trends, peaks, gaps and possible saturation.
    Visual estimates are approximate; this tool does not supply historical samples
    or exact averages/percentiles. Missing data must not be interpreted as zero.
    """
    now = int(time.time())
    if isinstance(port_id, bool) or port_id <= 0:
        raise ValueError('port_id must be a positive Observium port ID')
    if start is not None or end is not None:
        if start is None or end is None or period_seconds is not None:
            raise ValueError('Use period_seconds OR both start and end')
    else:
        duration = 86400 if period_seconds is None else period_seconds
        if duration <= 0:
            raise ValueError('period_seconds must be positive')
        start, end = now - duration, now
    if start < 0 or end <= start or end > now or end - start > 366 * 86400:
        raise ValueError('Invalid time range; maximum 366 days, no future timestamps')
    # Resolve identity first: prevents mistaking ifIndex for an Observium port ID.
    payload = query('/ports/' + str(port_id) + '/')
    rows = payload.get('ports', payload.get('port'))
    if isinstance(rows, dict) and 'port_id' in rows:
        port = rows
    else:
        candidates = rows.values() if isinstance(rows, dict) else rows or []
        port = next((p for p in candidates if str(p.get('port_id')) == str(port_id)), None)
    if not port or str(port.get('port_id')) != str(port_id):
        raise RuntimeError('Port not found or not permitted')
    u = urlsplit(BASE)
    endpoint = urlunsplit((u.scheme, u.netloc, '/graph.php', '', ''))
    params = {'type': 'port_bits', 'id': port_id, 'from': start, 'to': end,
              'width': 1200, 'height': 400, 'legend': 'yes', 'title': 'yes'}
    try:
        with httpx.Client(auth=AUTH, timeout=30, verify=True) as client:
            with client.stream('GET', endpoint, params=params) as response:
                response.raise_for_status()
                if response.headers.get('content-type', '').split(';')[0].strip() != 'image/png':
                    raise ValueError('Expected PNG')
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > 5 * 1024 * 1024:
                        raise ValueError('Graph too large')
        with PILImage.open(BytesIO(data)) as img:
            if img.format != 'PNG' or img.width > 4096 or img.height > 4096:
                raise ValueError('Invalid graph dimensions or format')
            img.verify()
        # Observium may return transparent PNGs with black labels. Composite
        # against white before MCP delivery so dark clients retain readable text.
        with PILImage.open(BytesIO(data)) as img:
            rgba = img.convert('RGBA')
            background = PILImage.new('RGBA', rgba.size, 'white')
            background.alpha_composite(rgba)
            output = BytesIO()
            background.convert('RGB').save(output, format='PNG')
            data = output.getvalue()
    except (httpx.HTTPError, ValueError, OSError, PILImage.DecompressionBombError):
        raise RuntimeError('Observium graph request failed or returned an invalid image') from None
    metadata = {'port_id': port_id, 'device_id': port.get('device_id'),
                'ifName': port.get('ifName'), 'ifAlias': port.get('ifAlias'),
                'interface_speed_bps': port.get('ifSpeed'), 'start': start, 'end': end,
                'timezone': 'UTC', 'unit': 'bits/s', 'graph_type': 'port_bits',
                'analysis': 'Visual interpretation only. Exact historical statistics unavailable. Gaps are not zero.'}
    return [TextContent(type='text', text=json.dumps(with_instance(metadata))),
            ImageContent(type='image', data=base64.b64encode(data).decode('ascii'), mimeType='image/png')]

@instance_tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True))
def get_port_traffic_history(port_id: int, start: int | None = None, end: int | None = None) -> dict:
    """Get numeric IN/OUT graph samples in bits/s. Default last month = last 30 days.
    Optional start/end are paired Unix UTC seconds. Returns actual resolution,
    coverage, missing values and Observium statistics. Consolidated, not billing data.
    """
    return with_instance(traffic.fetch_history(BASE, AUTH, query, port_id, start, end))

@instance_tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True))
def calculate_port_traffic_percentile(port_id: int, direction: str = 'in',
                                      start: int | None = None, end: int | None = None,
                                      percentile: float = 95, minimum_coverage: float = 0.95) -> dict:
    """Compute nearest-rank percentile of numeric graph samples, default IN last 30 days.
    Missing data excluded, default minimum coverage 95%. Includes Observium 95th
    comparison from the SAME JSON response. Result is on consolidated samples,
    not a contractual billing percentile. Never average daily percentiles.
    """
    # Reject invalid calculation parameters before making network requests.
    import math
    if direction not in ('in', 'out') or not math.isfinite(percentile) or not 0 < percentile <= 100 or not math.isfinite(minimum_coverage) or not 0 <= minimum_coverage <= 1:
        raise ValueError('Invalid direction, percentile or minimum_coverage')
    return traffic.calculate(get_port_traffic_history(port_id, start, end), direction, percentile, minimum_coverage)

if __name__ == '__main__':
    server.run(transport='streamable-http')
