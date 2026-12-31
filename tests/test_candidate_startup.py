"""Check the served workspace in a fresh data directory with no simulator connection."""
from html.parser import HTMLParser
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib import request

import server


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag=='script' and 'src' in attrs:
            self.paths.append((attrs['src'],'text/javascript'))
        elif tag=='link' and attrs.get('rel')=='stylesheet':
            self.paths.append((attrs['href'],'text/css'))


class StartupTests(unittest.TestCase):
    def test_empty_library_and_local_assets(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(setattr,server,'DATA',server.DATA)
        server.DATA = Path(folder.name)/'data'
        http = server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler,remote_port=0)
        self.addCleanup(http.server_close)
        thread = threading.Thread(target=http.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(thread.join,3)
        self.addCleanup(http.shutdown)
        base = f'http://127.0.0.1:{http.server_port}'

        def get(path,mime):
            self.assertTrue(path.startswith('/') and not path.startswith('//'))
            with request.urlopen(base+path,timeout=10) as res:
                self.assertEqual(res.headers.get_content_type(),mime)
                self.assertEqual(res.geturl(),base+path)
                return res.read()

        self.assertEqual(json.loads(get('/api/runs','application/json')),[])
        self.assertEqual(json.loads(get('/api/experiments','application/json')),dict(items=[],issues=0))
        page = get('/','text/html')
        self.assertEqual(page,get('/spotter','text/html'))
        for panel in ('LIVE_PANEL','LAP_COMPARISON_PANEL','SPOTTER_PANEL'):
            self.assertNotIn(('{{'+panel+'}}').encode(),page)
        assets = Assets()
        assets.feed(page.decode('utf8'))
        paths = [path for path,_ in assets.paths]
        self.assertIn('/experiment-library.js',paths)
        self.assertIn('/style.css',paths)
        self.assertEqual(len(paths),len(set(paths)))
        for path,mime in assets.paths:
            with self.subTest(asset=path):
                self.assertEqual(get(path,mime),(server.ROOT/'web'/path[1:]).read_bytes())
