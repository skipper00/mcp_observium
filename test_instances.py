"""Exercise Streamable HTTP in process. All Observium requests use MockTransport."""
import base64
import importlib.util
import json
import os
import unittest
from types import SimpleNamespace
from contextlib import AsyncExitStack
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import httpx
from PIL import Image

from check_gateway import verify
from test_traffic import fixture


def load_instance(name='', description='', site='legacy'):
    settings = {
        'MCP_HOST': '0.0.0.0',
        'MCP_INSTANCE_NAME': name,
        'MCP_INSTANCE_DESCRIPTION': description,
        'OBSERVIUM_URL': f'https://{site}.invalid/api/v0',
        'OBSERVIUM_USER': site,
        'OBSERVIUM_TOKEN': f'test-{site}',
    }
    spec = importlib.util.spec_from_file_location('example_server', Path(__file__).with_name('server.py'))
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, settings, clear=True):
        spec.loader.exec_module(module)
    return module.server


async def connect(stack, server):
    app = server.streamable_http_app()
    await stack.enter_async_context(app.router.lifespan_context(app))
    return await stack.enter_async_context(httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url='http://localhost',
        headers={'Accept': 'application/json, text/event-stream'},
    ))


async def rpc(client, method, **params):
    response = await client.post('/mcp/', json={
        'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params,
    })
    response.raise_for_status()
    return response.json()['result']


CALLS = {
    'search_devices': {'hostname': 'example'},
    'get_device': {'hostname_or_id': '42'},
    'get_device_ports': {'device_id': 42},
    'search_ports_by_alias': {'alias': 'example'},
    'get_port_graph': {'port_id': 42, 'start': 0, 'end': 6000},
    'get_port_traffic_history': {'port_id': 42, 'start': 0, 'end': 6000},
    'calculate_port_traffic_percentile': {'port_id': 42, 'start': 0, 'end': 6000},
}


class InstanceTests(unittest.IsolatedAsyncioTestCase):
    def test_invalid_identity(self):
        for name, description in [('a/b', ''), ('x'*64, ''), ('', 'scope'),
                                  ('ok', 'one\ntwo'), ('ok', 'x'*257)]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                load_instance(name, description)

    async def test_isolated_tools_and_legacy_contract(self):
        image = BytesIO()
        Image.new('RGB', (2, 2), 'white').save(image, 'PNG')
        requests = []

        def observe(request):
            requests.append(request)
            if request.url.path == '/graph.php':
                if request.url.params.get('format') == 'json':
                    return httpx.Response(200, json=fixture())
                return httpx.Response(200, content=image.getvalue(), headers={'Content-Type': 'image/png'})
            return httpx.Response(200, json={'ports': {'42': {'port_id': 42}}, 'token': 'redact'})

        real_client = httpx.Client

        def offline(**kwargs):
            return real_client(transport=httpx.MockTransport(observe), **kwargs)

        async with AsyncExitStack() as stack:
            stack.enter_context(patch.object(httpx, 'Client', side_effect=offline))
            clients = {'legacy': await connect(stack, load_instance())}
            for site in ('alpha', 'beta'):
                clients[site] = await connect(stack, load_instance(site, f'Inventory {site}', site))
            baseline = {}
            for site, client in clients.items():
                info = await rpc(client, 'initialize', protocolVersion='2025-03-26',
                                 capabilities={}, clientInfo={'name': 'test', 'version': '1'})
                self.assertEqual(info['serverInfo']['name'], 'Observium' if site == 'legacy' else site)
                tools = (await rpc(client, 'tools/list'))['tools']
                self.assertCountEqual([tool['name'] for tool in tools], CALLS)
                for tool in tools:
                    name = tool['name']
                    if site == 'legacy':
                        baseline[name] = tool
                        self.assertNotIn('Observium instance:', tool['description'])
                    else:
                        self.assertIn(f'Inventory {site}', tool['description'])
                        self.assertEqual(tool['inputSchema'], baseline[name]['inputSchema'])
                        self.assertEqual(tool.get('outputSchema'), baseline[name].get('outputSchema'))

            for name, arguments in CALLS.items():
                for site, client in clients.items():
                    with self.subTest(site=site, tool=name):
                        requests.clear()
                        result = await rpc(client, 'tools/call', name=name, arguments=arguments)
                        self.assertFalse(result.get('isError'), result)
                        self.assertNotIn('redact', json.dumps(result))
                        data = json.loads(result['content'][0]['text'])
                        if site == 'legacy':
                            self.assertNotIn('mcp_instance', data)
                        else:
                            self.assertEqual(data['mcp_instance'], site)
                        if name == 'get_port_graph':
                            self.assertEqual(result['content'][1]['type'], 'image')
                        if name == 'calculate_port_traffic_percentile':
                            self.assertEqual(data['value_bps'], 19)
                        self.assertTrue(requests)
                        for request in requests:
                            self.assertEqual(request.method, 'GET')
                            self.assertEqual(request.url.host, f'{site}.invalid')
                            encoded = base64.b64encode(f'{site}:test-{site}'.encode()).decode()
                            self.assertEqual(request.headers['authorization'], 'Basic ' + encoded)


class GatewayTests(unittest.TestCase):
    def test_inventory(self):
        instances = {'first': 'alpha', 'second': 'beta'}
        tools = [SimpleNamespace(name=f'{alias}-{name}', description=f'Observium instance: {site}.')
                 for alias, site in instances.items() for name in CALLS]
        verify(tools, instances)
        with self.assertRaises(ValueError):
            verify(tools[:-1], instances)
        with self.assertRaises(ValueError):
            verify(tools + tools[:1], instances)
        with self.assertRaises(ValueError):
            verify(tools, {'first': 'beta', 'second': 'alpha'})
