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
from test_experiment_library import fixtures, document, repeat_fixture


def check(browser,url,root):
    page=browser.new_page(viewport={'width':1440,'height':900})
    page.set_default_timeout(15000)
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    a,b=fixtures(root,0,2)
    repeat=server.check_repeatability(server.load_run(b),server.load_run(a),dict(minimum=2))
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
    prep=lib.locator('.preflight')
    prep.locator('summary').click()
    prep.locator('.prep-source').wait_for()
    assert prep.locator('.prep-source').input_value()==a
    assert 'Chassis / Front / ArbSetting' in prep.inner_text()
    prep.locator('.prep-list input').first.check()
    prep.locator('.prep-check').click()
    prep.get_by_text('Insufficient tire records.',exact=False).wait_for()
    with page.expect_download() as event:
        prep.locator('.prep-export').click()
    sheet=json.loads(event.value.path().read_text(encoding='utf8'))
    assert sheet['rehearsal']['usable']==3 and sheet['rehearsal']['documented']==0
    assert [r['confirmed'] for r in sheet['confirmations']]==[True,False,False,False]
    assert [r['setup'] for r in sheet['sheet']['schedule']]==list('ABBA')
    for w,h in [(1440,900),(390,844)]:
        page.set_viewport_size({'width':w,'height':h})
        page.set_viewport_size({'width':w,'height':max(h,int(prep.bounding_box()['height'])+310)})
        prep.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert prep.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        if w>400:
            assert abs(prep.locator('.prep-source').bounding_box()['y']-prep.locator('.prep-check').bounding_box()['y'])<2
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        prep.screenshot(path=f'test-results/library-prep-{w}.png')
    page.set_viewport_size({'width':1440,'height':900})
    prep.locator('.prep-source').select_option(b)
    assert not prep.locator('.prep-report').text_content()
    document([b])
    prep.locator('.prep-check').click()
    prep.get_by_text('Historical checks passed.').wait_for()
    ids=fixtures(root,2,6)
    page.reload()
    page.click('[data-tab=compare]')
    lib.locator(':scope > summary').click()
    lib.locator('.experiment-detail').get_by_text('Score four new recordings').wait_for()
    lib.locator('input[type=file]').set_input_files(path)
    lib.locator('.test-files input').nth(3).wait_for()
    assert lib.locator('.saved-plans option').count()==1
    # Verify an incomplete session, resume the saved prefix after reload, then complete both sessions.
    files=lib.locator('.test-files input')
    progress=lib.locator('.run-progress')
    files.nth(1).check()
    lib.locator('.verify-runs').click()
    lib.get_by_text('requires setup A',exact=False).wait_for()
    files.nth(0).check()
    lib.locator('.verify-runs').click()
    progress.get_by_text('Next · Session 2',exact=False).wait_for()
    assert '3 usable pairs' in progress.inner_text()
    # Reimport the same original under another run ID. Resume by content.
    replacement=server.import_run(root/'Morning A.ibt')['id']
    server.remove_run(ids[0])
    ids[0]=replacement
    page.reload()
    page.click('[data-tab=compare]')
    lib.locator(':scope > summary').click()
    progress.locator('.resume-runs').click()
    assert files.nth(0).get_attribute('value')==replacement
    assert files.nth(0).is_checked() and files.nth(1).is_checked()
    files.nth(2).check()
    lib.locator('.verify-runs').click()
    progress.get_by_text('Next · Session 2 · Run 2',exact=False).wait_for()
    with page.expect_download() as event:
        progress.locator('.export-check').click()
    saved=json.loads(event.value.path().read_text(encoding='utf8'))
    assert len(saved['check']['runs'])==3 and 'delta_s' not in json.dumps(saved)
    for w,h in [(1440,900),(390,844)]:
        page.set_viewport_size({'width':w,'height':h})
        box=lib.locator('.choose-test')
        page.set_viewport_size({'width':w,'height':max(h,int(box.bounding_box()['height'])+310)})
        box.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert box.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        box.screenshot(path=f'test-results/library-progress-{w}.png')
    page.set_viewport_size({'width':1440,'height':900})
    files.nth(3).check()
    lib.locator('.verify-runs').click()
    progress.get_by_text('All four runs checked',exact=False).wait_for()
    assert 'Telemetry minimum met' in progress.inner_text()
    assert 'No scored sessions yet.' in lib.inner_text()
    progress.locator('.progress-revision').select_option(index=2)
    progress.get_by_text('Next · Session 2 · Run 1',exact=False).wait_for()
    assert lib.locator('.test-files input:checked').count()==0
    assert lib.locator('.verify-runs').is_disabled() and lib.locator('.score-test').is_disabled()
    def score():
        for i in range(4):
            lib.locator('.test-files input').nth(i).check()
        lib.locator('.score-test').click()
    score()
    lib.locator('.test-analysis .reverse').first.wait_for()
    assert 'Insufficient evidence' in lib.inner_text()
    document(ids)
    lib.locator('.choose-test > summary').click()
    progress.locator('.resume-runs').click()
    lib.locator('.score-test').click()
    lib.get_by_text('changed since verification',exact=False).wait_for()
    assert lib.locator('.score-test').is_disabled()
    assert lib.locator('.verify-runs').is_enabled()
    assert lib.locator('.test-history option').count()==1
    for w,h in [(1440,900),(390,844)]:
        page.set_viewport_size({'width':w,'height':h})
        box=lib.locator('.choose-test')
        page.set_viewport_size({'width':w,'height':max(h,int(box.bounding_box()['height'])+310)})
        box.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert box.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        box.screenshot(path=f'test-results/library-recheck-{w}.png')
    lib.locator('.verify-runs').click()
    progress.get_by_text('Both pair minimums met.',exact=False).wait_for()
    lib.locator('.score-test').click()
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
    drift=lib.locator('.drift-check')
    drift.locator('summary').click()
    assert 'Score an earlier' in drift.inner_text()
    _,token=repeat_fixture(root,repeat)
    lib.locator('.refresh-tests').click()
    drift.locator('select').wait_for(state='attached')
    drift.locator('summary').click()
    drift.get_by_text('Check drift',exact=True).click()
    drift.get_by_text('Export drift check').wait_for()
    assert drift.inner_text().count('changed direction')==2
    assert '0.040 s' in drift.inner_text()
    with page.expect_download() as event:
        drift.get_by_text('Export drift check').click()
    check=json.loads(event.value.path().read_text(encoding='utf8'))
    assert check['repeat_result']==token and check['documented']['status']=='mixed_direction'
    for w,h in [(1440,900),(390,844)]:
        page.set_viewport_size({'width':w,'height':h})
        page.set_viewport_size({'width':w,'height':max(h,int(drift.bounding_box()['height'])+310)})
        drift.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert drift.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        drift.screenshot(path=f'test-results/library-drift-{w}.png')
    lib.locator('.test-history').select_option(index=1)
    assert not drift.locator('[role=status]').text_content()
    drift.locator('summary').click()
    drift.get_by_text('Check drift',exact=True).click()
    drift.get_by_text('Too few pairs in at least one session.').wait_for()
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
