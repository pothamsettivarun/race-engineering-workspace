"""Check reanalysis and one-tick peaks in Edge, with isolated recordings only."""
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
import server
from analysis import analyze
from test_recording_quality import timed_log


def main():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        server.DATA = root/'data'
        server.API_KEY = ''
        class OfflineConnection:
            def status(self, force=False): return dict(available=False, connected=False, login_pending=False)
        server.CODEX = OfflineConnection()
        server.AI_PROVIDER = 'api'
        path = root/'timing.ibt'
        timed_log(path, rate=60)
        old = server.import_run(path)
        old.update(analyze(path, legacy_attachment=True))
        old.pop('analysis')
        old['notes'].update(feedback='Check platform', verdict='keep', verdict_notes='Saved decision')
        old['ai_history'] = []
        server.save_run(old)
        original = server.run_path(old['id'])
        saved = original.read_bytes()
        shots = Path(__file__).resolve().parents[1]/'test-results'
        shots.mkdir(exist_ok=True)
        http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel='msedge', headless=True)
                desktop = {'width':1440, 'height':900}
                mobile = {'width':390, 'height':844}
                page = browser.new_page(viewport=desktop)
                page.set_default_timeout(9000)
                errors = []
                page.on('pageerror', lambda e:errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{http.server_port}')
                page.wait_for_selector('#workspace:visible')
                page.click('[data-tab=telemetry]')
                page.click('#info-button')
                assert 'unrecorded' in page.inner_text('#analysis-version')
                page.click('#analysis-preview')
                page.wait_for_selector('#analysis-changes:visible')
                assert '1, 2' in page.inner_text('#analysis-diff')
                assert 'Fuel used to the line' in page.inner_text('#analysis-diff')
                assert 'largest change 10.00 mL' in page.inner_text('#analysis-diff')
                assert 'ibt-3' in page.inner_text('#analysis-diff')
                assert 'keep' in page.inner_text('#analysis-message')
                assert original.read_bytes()==saved and list(original.parent.iterdir())==[original]
                for size in (desktop, mobile):
                    page.set_viewport_size(size)
                    page.wait_for_function('''() => {
                        const dialog = document.querySelector('#info-dialog');
                        return dialog.scrollWidth<=dialog.clientWidth+1 && document.documentElement.scrollWidth<=innerWidth;
                    }''')
                    page.screenshot(path=shots/f"recordings-{size['width']}.png")
                page.click('#analysis-copy')
                page.wait_for_function('() => state.run?.analysis?.previous?.source_id === '+repr(old['id']))
                new = page.evaluate('state.run.id')
                assert page.evaluate('state.run.notes.verdict')=='untested'
                assert page.evaluate('state.run.notes.feedback')=='Check platform'
                assert original.read_bytes()==saved
                page.set_viewport_size(desktop)
                page.click('#catalog-open')
                page.wait_for_selector('#catalog-search:enabled')
                assert page.locator('#catalog-list button').count() >= 20
                page.select_option('#catalog-group', 'Motion')
                assert page.locator('#catalog-list button[data-name="Speed"]').count()==1
                page.fill('#catalog-search','no-such-signal')
                assert 'No matching channel' in page.inner_text('#catalog-list')
                page.select_option('#catalog-group','')
                page.fill('#catalog-search','front left ride height')
                assert page.locator('#catalog-list button[data-name="LFrideHeight"]').count()==1
                page.fill('#catalog-search','driver brake')
                assert page.locator('#catalog-list button').count()==1
                page.click('#catalog-list button')
                page.wait_for_selector('#catalog-values svg')
                assert '#37' in page.inner_text('#catalog-values') and '#3637' in page.inner_text('#catalog-values')
                page.fill('#catalog-search','')
                page.click('#catalog-list button[data-name="Speed"]')
                page.wait_for_selector('#catalog-values svg')
                assert 'km/h' in page.inner_text('#catalog-detail')
                for size in (desktop,mobile):
                    page.set_viewport_size(size)
                    page.wait_for_function("""() => ['channel-catalog','catalog-detail','catalog-list'].every(id=>{
                        const el=document.getElementById(id); return el.scrollWidth<=el.clientWidth+1;
                    })""")
                    page.screenshot(path=shots/f"catalog21-{size['width']}.png")
                page.keyboard.press('Escape')
                page.set_viewport_size(desktop)
                page.click('[data-browser-tab=channels]')
                page.select_option('#channel-select', 'rideHeight')
                peak = '#charts [data-channel="LFrideHeight"] button.stat-min[data-sample="37"]'
                page.wait_for_selector(peak)
                assert '60 Hz · Min/max' in page.inner_text('#trace-quality')
                assert 'sample 37' in page.locator(peak).get_attribute('aria-label')
                page.click(peak)
                page.wait_for_function("() => document.querySelector('#trace-quality').textContent.includes('Native')")
                assert '#37' in page.locator('#charts .readout').nth(3).inner_text()
                assert page.evaluate('state.zoom[1]<3')
                page.screenshot(path=shots/'recorded-peak-1440.png')
                page.click('#catalog-browser-open')
                page.wait_for_selector('#catalog-search:enabled')
                page.fill('#catalog-search','brake')
                page.click('#catalog-list button[data-name="Brake"]')
                page.wait_for_selector('#catalog-values svg')
                assert '#37' in page.inner_text('#catalog-values')
                assert 'Native samples' in page.inner_text('#catalog-values')
                page.click('#catalog-close')
                page.set_viewport_size(mobile)
                page.wait_for_function("() => $('charts').dataset.renderSize===chartSize($('charts'))")
                page.wait_for_selector(peak)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                assert '#37' in page.locator('#charts .readout').nth(3).inner_text()
                assert '0.005' in page.locator('#charts svg').last.text_content()
                page.screenshot(path=shots/'recorded-peak-390.png')
                page.set_viewport_size(desktop)
                page.click('#reset-zoom')
                page.click('#lap-select-picker')
                page.click('#lap-select-option-2')
                page.wait_for_selector('#charts [data-channel="LFrideHeight"] button.stat-min[data-sample="7237"]')
                assert page.evaluate('!state.run.laps[2].traces.distance')
                page.click('[data-tab=lap-comparison]')
                page.select_option('#lc-run-selected', new)
                page.wait_for_selector('#lc-lap-selected:enabled')
                page.select_option('#lc-run-reference', new)
                page.wait_for_selector('#lc-lap-reference:enabled')
                page.select_option('#lc-lap-reference', '1')
                page.wait_for_selector('#lc-charts [data-channel="Brake"] button.stat-max[data-sample="3637"]')
                page.click('#lc-charts [data-channel="Brake"] button.stat-max[data-sample="37"]')
                page.wait_for_function("() => $('lc-trace-quality').textContent.includes('Native')")
                assert float(page.input_value('#lc-to'))<3
                page.click('#lc-full')
                page.wait_for_function("() => $('lc-trace-quality').textContent.includes('Min/max')")
                assert float(page.input_value('#lc-to'))==100
                page.click('[data-tab=telemetry]')
                assert page.evaluate('state.lap===2 && state.zoom[1]===100')
                page.click('#info-button')
                page.click('#analysis-previous')
                page.wait_for_function('() => state.run.id === '+repr(old['id']))
                assert page.input_value('#verdict')=='keep'
                assert original.read_bytes()==saved
                # An older session with an unmatchable excluded span must require consent.
                old['notes']['excluded_laps'] = [2]
                old['laps'][2]['sample_start'] += 1
                server.save_run(old)
                saved = original.read_bytes()
                page.reload()
                page.click('#info-button:enabled')
                page.click('#analysis-preview')
                page.wait_for_selector('#analysis-accept:visible')
                assert page.is_disabled('#analysis-copy')
                page.check('#analysis-accept')
                assert page.is_enabled('#analysis-copy')
                page.click('#analysis-copy')
                page.wait_for_function("() => state.run?.analysis?.previous?.unmatched_exclusions?.length===1")
                assert original.read_bytes()==saved
                assert not errors, errors
                browser.close()
                print('Passed recording review, independent copies, unmatched exclusions, native extrema, '
                      'lazy laps, linked comparison, desktop and phone layouts.')
        finally:
            http.shutdown()
            http.server_close()


if __name__=='__main__':
    main()
