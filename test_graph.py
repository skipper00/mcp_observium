import json
import base64
import unittest
from io import BytesIO
from unittest.mock import patch
import httpx
from PIL import Image
import os

with patch.dict(os.environ, OBSERVIUM_URL="https://example.invalid/api/v0", OBSERVIUM_USER="example-user", OBSERVIUM_TOKEN="test"):
    import server


class ListenerTests(unittest.TestCase):
    def test_defaults(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = server.create_server().settings
        self.assertEqual((settings.host, settings.port, settings.streamable_http_path),
                         ("127.0.0.1", 8000, "/mcp/"))

    def test_custom_listener(self):
        with patch.dict(os.environ, MCP_HOST="0.0.0.0", MCP_PORT="8112", MCP_PATH="/custom"):
            app = server.create_server()
        self.assertEqual((app.settings.host, app.settings.port), ("0.0.0.0", 8112))
        self.assertIn("/custom", [route.path for route in app.streamable_http_app().routes])


class GraphTests(unittest.TestCase):
    def fetch(self, response):
        client = httpx.Client(transport=httpx.MockTransport(lambda request: response))
        with patch.object(server, 'query', return_value={'ports': {'42': {'port_id': 42, 'ifName': 'Ethernet1'}}}), patch.object(server.httpx, 'Client', return_value=client):
            return server.get_port_graph(42)

    def test_image_and_metadata(self):
        data = BytesIO()
        img = Image.new('RGBA', (32, 32), (0, 0, 0, 0))
        img.putpixel((1, 1), (0, 0, 0, 255))
        img.save(data, format='PNG')
        content = self.fetch(httpx.Response(200, headers={'content-type': 'image/png'}, content=data.getvalue()))
        self.assertEqual(content[1].type, 'image')
        self.assertEqual(json.loads(content[0].text)['port_id'], 42)
        with Image.open(BytesIO(base64.b64decode(content[1].data))) as result:
            self.assertEqual(result.mode, 'RGB')
            self.assertEqual(result.getpixel((0, 0)), (255, 255, 255))
            self.assertEqual(result.getpixel((1, 1)), (0, 0, 0))

    def test_html_login_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, 'invalid image'):
            self.fetch(httpx.Response(200, headers={'content-type': 'text/html'}, text='login'))

    def test_corrupt_png_is_rejected(self):
        with self.assertRaises(RuntimeError):
            self.fetch(httpx.Response(200, headers={'content-type': 'image/png'}, content=b'bad'))

    def test_invalid_ranges_never_make_requests(self):
        with patch.object(server, 'query') as query:
            for args in ({'period_seconds': 0}, {'start': 1}, {'start': 1, 'end': 2, 'period_seconds': 3}, {'period_seconds': 400*86400}):
                with self.assertRaises(ValueError):
                    server.get_port_graph(42, **args)
            query.assert_not_called()

if __name__ == '__main__':
    unittest.main()
