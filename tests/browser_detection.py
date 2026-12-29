"""Exercise the real folder polling interval with a temporary telemetry directory."""
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
import server
from test_workspace import make_log


def stable(path):
    stamp = time.time()-30
    os.utime(path, (stamp, stamp))


def check(browser, url, root):
    page = browser.new_page(viewport={'width': 1440, 'height': 900})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(url)
    page.wait_for_selector('#tab-live:visible')
    page.click('#import-button')
    page.wait_for_selector('.local-file:enabled')
    assert page.inner_text('#stint-version') == 'Stint v'+server.VERSION
    assert not page.is_checked('#watch-files')
    assert page.locator('.local-file:disabled').count() == 1
    page.check('#watch-files')
    page.click('#import-dialog .close-dialog')
    assert page.locator('#watch-count').is_hidden()
    new = root/'Corvette Z06 GT3.R - Indy Road Course - rear wing B.ibt'
    make_log(new, arb=3)
    source = new.read_bytes()
    page.wait_for_selector('#watch-count:visible', timeout=24000)
    assert '1' in page.inner_text('#watch-count')
    assert page.locator('#tab-live').is_visible() and page.evaluate('!state.run && state.runs.length===0')
    assert not list((server.DATA/'runs').glob('*.gz'))
    page.click('#import-button')
    page.wait_for_selector('.local-file[data-new]')
    assert page.locator('.local-file[data-new]').count() == 1
    for w, h in [(1440,900),(390,844)]:
        page.set_viewport_size({'width':w,'height':h})
        assert page.locator('#import-dialog').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=f'test-results/detection-{w}.png')
    page.click('.local-file[data-new]')
    page.wait_for_function("name => state.run?.filename === name", arg=new.name)
    page.wait_for_selector('#tab-telemetry:visible')
    assert page.locator('#watch-count').is_hidden()
    assert len(list((server.DATA/'runs').glob('*.gz'))) == 1 and source == new.read_bytes()
    page.click('#import-button')
    old = root/'Unfinished.ibt'
    make_log(old, arb=2)
    stable(old)
    page.click('#refresh-files')
    page.wait_for_selector('.local-file[data-new]')
    page.click('#watch-dismiss')
    assert page.locator('#watch-count').is_hidden()
    assert not page.locator('.local-file[data-new]').count()
    page.uncheck('#watch-files')
    assert page.locator('#watch-dismiss').is_hidden()
    assert not errors, errors
    page.close()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        server.DATA = root/'data'
        server.telemetry_dirs = lambda: [root]
        server.API_KEY = ''
        server.AI_PROVIDER = 'api'
        class OfflineConnection:
            def status(self, force=False):
                return dict(available=False, connected=False, login_pending=False)
        server.CODEX = OfflineConnection()
        existing = root/'Corvette Z06 GT3.R - Indy Road Course - baseline.ibt'
        make_log(existing)
        stable(existing)
        pending = root/'Unfinished.ibt'
        pending.write_bytes(existing.read_bytes()[:144])
        stable(pending)
        Path('test-results').mkdir(exist_ok=True)
        with server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler) as http:
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        check(browser, f'http://127.0.0.1:{http.server_port}', root)
                    finally:
                        browser.close()
            finally:
                http.shutdown()
    print('Passed new file detection, deliberate import, incomplete file, dismissal and mobile layout.')


if __name__ == '__main__':
    main()
