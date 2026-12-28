"""Local recovery in Edge, including an empty library, a stale preview and a phone."""
from pathlib import Path
import sys
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright, expect
import server
from test_workspace import make_log


class Offline:
    def status(self, force=False):
        return dict(available=False,connected=False,login_pending=False)


def exercise(page, url, runs, shots):
    errors = []
    page.on('pageerror',lambda exc:errors.append(str(exc)))
    page.set_default_timeout(9000)
    page.goto(url)
    page.wait_for_selector('#tab-live:visible')
    assert page.locator('.run-button').count()==0
    page.click('#import-button')
    expect(page.locator('#stint-version')).to_have_text('Stint v'+server.VERSION)
    page.click('#import-removed')
    page.wait_for_selector('.restore-entry')
    assert page.locator('[data-restore]').count()==len(runs)
    assert page.locator('#restore-list script,#restore-list img').count()==0
    expect(page.locator('#restore-list')).to_contain_text('1 saved answer')
    assert '2 usable laps' in page.inner_text('#restore-list')
    expect(page.locator('#restore-list')).to_contain_text('<img>')
    page.fill('#restore-search','Test circuit')
    expect(page.locator('[data-restore]')).to_have_count(4)
    for width, height in [(1440,900),(390,844)]:
        page.set_viewport_size({'width':width,'height':height})
        page.wait_for_function("""() => ['restore-dialog','restore-list'].every(id=>{
          const el=document.getElementById(id);return el.scrollWidth<=el.clientWidth+1;
        }) && document.documentElement.scrollWidth<=innerWidth""")
        assert page.locator('[data-restore]').first.bounding_box()['width']>=60
        page.screenshot(path=shots/f'recovery-{width}.png')
    target = runs[0]
    page.fill('#restore-search','nonexistent')
    expect(page.locator('#restore-list')).to_have_text('No sessions match this search.')
    page.fill('#restore-search','Apex')
    assert page.locator('[data-restore]').count()==1
    path = server.DATA/'removed-runs'/target['id']/(target['id']+'.json.gz')
    target['notes']['feedback'] = 'Added after preview'
    server.atomic_json(path,target,True)
    page.click('[data-restore]')
    expect(page.locator('#restore-message')).to_contain_text('changed')
    assert not server.run_path(target['id']).exists()
    with page.expect_response('**/api/removed-runs'):
        page.click('#refresh-removed')
    page.click('[data-restore]')
    page.wait_for_selector('#tab-telemetry:visible')
    assert page.is_hidden('#restore-dialog') and page.is_hidden('#import-dialog')
    assert page.evaluate('state.run.id')==target['id']
    assert page.input_value('#feedback')=='Added after preview'
    assert page.evaluate('state.run.notes.excluded_laps')==[0]
    assert page.locator('#ai-history article').count()==1
    assert page.evaluate('state.run.ai_history[0].answer')=='Check the release.'
    page.set_viewport_size({'width':1440,'height':900})
    page.wait_for_selector('#show-removed')
    page.click('#show-removed')
    expect(page.locator('#restore-list button')).to_have_count(len(runs)-1)
    assert page.locator(f'[data-restore="{target["id"]}"]').count()==0
    page.keyboard.press('Escape')
    page.reload()
    page.wait_for_function('id => state.run?.id===id',arg=target['id'])
    page.click(f'[data-remove-run="{target["id"]}"]')
    page.click('#confirm-remove-run')
    page.wait_for_function('() => !state.runs.length && !state.run')
    page.click('#import-button')
    page.click('#import-removed')
    page.click(f'[data-restore="{target["id"]}"]')
    page.wait_for_function('id => state.run?.id===id',arg=target['id'])
    assert page.input_value('#feedback')=='Added after preview'

    # An earlier answer can predate source excerpts, timestamps and model labels.
    page.click('#show-removed')
    page.click(f'[data-restore="{runs[2]["id"]}"]')
    page.wait_for_function('id => state.run?.id===id',arg=runs[2]['id'])
    page.click('[data-tab=engineer]')
    expect(page.locator('#ai-history article')).to_have_count(1)
    expect(page.locator('#ai-history .answer-text')).to_contain_text('Old answer')
    assert 'Invalid Date' not in page.inner_text('#ai-history')
    assert page.locator('#ai-history details').count()==0
    assert not errors,errors


def main():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        server.DATA,server.CODEX,server.API_KEY = root/'data',Offline(),''
        server.telemetry_dirs = lambda: [root/'no-personal-telemetry']
        server.AI_PROVIDER = 'api'
        path = root/'test.ibt'
        make_log(path)
        runs = []
        for i,name in enumerate(['Apex test.ibt','New tire run.ibt','Baseline.ibt','Long run · high fuel.ibt',
                                 'Stint 3 · <img> · '+'long-name-'*12+'.ibt']):
            run = server.import_run(path,filename=name)
            if i==4:
                run['metadata']['track'] = 'Alternate layout'
                server.save_run(run)
            if i==0:
                run['notes'].update(verdict='inconclusive',feedback='Review entry',excluded_laps=[0])
                run['ai_history'] = [{'question':'What changed?', 'answer':'Check the release.',
                                     'model':'Offline example','created_at':run['imported_at'],'sources':[]}]
                server.save_run(run)
            if i==2:
                run['ai_history'] = [{'question':'Original question', 'answer':'Old answer'}]
                server.save_run(run)
            runs.append(run)
            server.remove_run(run['id'])
        shots = Path(__file__).resolve().parents[1]/'test-results'
        shots.mkdir(exist_ok=True)
        with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
            threading.Thread(target=http.serve_forever,daemon=True).start()
            try:
                with sync_playwright() as p:
                    browser = p.chromium.launch(channel='msedge',headless=True)
                    try:
                        exercise(browser.new_page(viewport={'width':1440,'height':900}),
                                 f'http://127.0.0.1:{http.server_port}',runs,shots)
                    finally:
                        browser.close()
            finally:
                http.shutdown()
    print('Passed empty-library recovery, search, stale preview, saved notes and answers, second recovery, phone and desktop.')


if __name__ == '__main__':
    main()
