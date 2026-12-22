"""Check the two LiteLLM catalogs without calling any Observium tool."""
import argparse
import asyncio
import logging
import os
from urllib.parse import urlsplit

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


TOOLS = ('search_devices', 'get_device', 'get_device_ports', 'search_ports_by_alias',
         'get_port_graph', 'get_port_traffic_history', 'calculate_port_traffic_percentile')


def verify(tools, instances):
    if len(set(instances)) != 2 or len(set(instances.values())) != 2:
        raise ValueError('Use distinct aliases and instance names')
    for alias, instance in instances.items():
        for name in TOOLS:
            matches = [t for t in tools if t.name in (f'{alias}-{name}', f'{alias}_{name}')]
            if len(matches) != 1:
                raise ValueError(f'Missing or duplicate tool for {alias}: {name}')
            if not (matches[0].description or '').startswith(f'Observium instance: {instance}.'):
                raise ValueError(f'Unexpected instance for {alias}: {name}')


async def inventory(url, key):
    headers = {'x-litellm-api-key': f'Bearer {key}'}
    async with streamablehttp_client(url, headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools, cursor = [], None
            while True:
                page = await session.list_tools(cursor=cursor)
                tools.extend(page.tools)
                cursor = page.nextCursor
                if not cursor:
                    return tools


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pairs', nargs=2, metavar='ALIAS=INSTANCE')
    args = parser.parse_args()
    url = os.getenv('LITELLM_MCP_URL', '')
    key = os.getenv('LITELLM_API_KEY')
    if urlsplit(url).scheme != 'https' or not key:
        parser.error('Set LITELLM_MCP_URL (HTTPS) and LITELLM_API_KEY')
    logging.disable(logging.CRITICAL)
    try:
        catalog = asyncio.run(asyncio.wait_for(inventory(url, key), timeout=45))
    except Exception:
        raise SystemExit('Gateway discovery failed. Check URL, TLS, access and connectivity.') from None
    try:
        verify(catalog, dict(pair.split('=', 1) for pair in args.pairs))
    except ValueError as exc:
        parser.error(str(exc))
    print('OK: 14 distinct tools with matching instance descriptions')
