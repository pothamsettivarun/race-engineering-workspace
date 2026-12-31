"""Save, import and score a local experiment through the browser on synthetic recordings."""
from pathlib import Path
import json
import sys
import tempfile
import threading

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright

import server
from controlled_setup import checked_plan
from test_experiment_library import fixtures, document


def check(browser,url,root):
    page=browser.new_page(viewport={'width':1440,'height':900})
    page.set_default_timeout(15000)
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    a,b=fixtures(root,0,2)
    page.goto(url)
    page.locator(f'.run-button[data-run="{b}"]').click()
    page.wait_for_function('id => state.run?.id===id',arg=b)
    page.click('[data-tab=compare]')
    page.select_option('#baseline-select',a)
    panel=page.locator('.test-plan')
    panel.locator('.plan-min').fill('2')
    panel.locator('.plan-build').click()
    with page.expect_download() as event:
        panel.locator('.plan-save').click()
    path=event.value.path()
    checked_plan(json.loads(path.read_text(encoding='utf8')))
    panel.locator('.test-name').fill('Front ARB · synthetic crossover')
    panel.locator('.keep-plan').click()
    lib=page.locator('#experiment-library')
    lib.get_by_text('No scored sessions yet.',exact=True).wait_for()
    assert lib.locator('.score-test').is_disabled()
    ids=fixtures(root,2,6)
    page.reload()
    page.click('[data-tab=compare]')
    lib.locator(':scope > summary').click()
    lib.locator('.experiment-detail').get_by_text('Score four new recordings').wait_for()
    lib.locator('input[type=file]').set_input_files(path)
    lib.locator('.test-files input').nth(3).wait_for()
    assert lib.locator('.saved-plans option').count()==1
    def score():
        for i in range(4):
            lib.locator('.test-files input').nth(i).check()
        lib.locator('.score-test').click()
    score()
    lib.locator('.test-analysis .reverse').first.wait_for()
    assert 'Insufficient evidence' in lib.inner_text()
    document(ids)
    lib.locator('.choose-test summary').click()
    score()
    lib.locator('.test-history option').nth(1).wait_for(state='attached')
    assert lib.locator('.test-analysis .reverse').count()==2
    with page.expect_download() as event:
        lib.locator('.export-result').click()
    result=json.loads(event.value.path().read_text(encoding='utf8'))['evidence']['result']
    assert result['documented']['sign_reversal']
    lib.locator('.test-history').select_option(index=1)
    assert 'Insufficient evidence' in lib.inner_text()
    lib.locator('.test-history').select_option(index=0)
    lib.locator('.test-analysis details summary').first.click()
    assert 'Morning A.ibt' in lib.inner_text()
    for w,h in [(1440,900),(390,844)]:
        page.set_viewport_size({'width':w,'height':h})
        lib.evaluate("el=>el.scrollIntoView({block:'start'})")
        page.evaluate("window.scrollBy(0,-"+str(85 if w>400 else 165)+")")
        assert lib.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=f'test-results/library-v14-{w}.png')
        page.set_viewport_size({'width':w,'height':max(h, int(lib.bounding_box()['height'])+230)})
        lib.evaluate("el=>el.scrollIntoView({block:'center'})")
        lib.screenshot(path=f'test-results/library-full-{w}.png')
    assert not errors,errors
    page.close()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        server.DATA=root/'data'
        class Offline:
            def status(self,force=False):
                return dict(available=False,connected=False,login_pending=False)
        server.CODEX=Offline()
        server.API_KEY=''
        server.AI_PROVIDER='api'
        with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
            threading.Thread(target=http.serve_forever,daemon=True).start()
            try:
                with sync_playwright() as p:
                    browser=p.chromium.launch(channel='msedge',headless=True)
                    try:
                        check(browser,f'http://127.0.0.1:{http.server_port}',root)
                    finally:
                        browser.close()
            finally:
                http.shutdown()
    print('Passed frozen plan, library, import, scoring, history, export, desktop and phone.')


if __name__=='__main__':
    main()
