import os
import httpx
from mcp.server.fastmcp import FastMCP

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

if __name__ == '__main__':
    server.run(transport='streamable-http')
