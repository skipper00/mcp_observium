import os
import json
import time
from io import BytesIO
from urllib.parse import urlsplit, urlunsplit
import httpx
from PIL import Image as PILImage
from mcp.server.fastmcp import FastMCP
from mcp.types import ImageContent, TextContent, ToolAnnotations
import base64

server = FastMCP('Observium', host='0.0.0.0', port=8000, stateless_http=True, json_response=True)
BASE = os.environ['OBSERVIUM_URL'].rstrip('/')
AUTH = (os.environ['OBSERVIUM_USER'], os.environ['OBSERVIUM_TOKEN'])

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

@server.tool()
def search_devices(hostname: str = '') -> dict:
    """Search Observium devices by hostname; empty hostname lists devices."""
    return safe(query('/devices/', {'hostname': hostname} if hostname else None))

@server.tool()
def get_device(hostname_or_id: str) -> dict:
    """Get details of a device by its exact hostname or Observium ID."""
    from urllib.parse import quote
    return safe(query('/devices/' + quote(hostname_or_id, safe='') + '/'))

@server.tool()
def get_device_ports(device_id: int) -> dict:
    """List interfaces and their status for an Observium device ID."""
    return safe(query('/ports/', {'device_id': device_id}))

@server.tool()
def search_ports_by_alias(alias: str) -> dict:
    """Find interfaces by their description (ifAlias)."""
    return safe(query('/ports/', {'ifAlias': alias}))

@server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True))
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
    return [TextContent(type='text', text=json.dumps(metadata)),
            ImageContent(type='image', data=base64.b64encode(data).decode('ascii'), mimeType='image/png')]

if __name__ == '__main__':
    server.run(transport='streamable-http')
