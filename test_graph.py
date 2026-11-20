import json
import base64
import unittest
from io import BytesIO
from unittest.mock import patch
import httpx
from PIL import Image
import server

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
