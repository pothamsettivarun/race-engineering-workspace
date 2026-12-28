"""Engineer's two-window edits, durable scope and out-of-order deliveries in Edge."""
import json
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright

import server
from corner_map import save_profile
from test_workspace import make_log
from test_lap_comparison import recording


class OfflineEngineer:
    """Control response timing without authenticating or contacting a model."""
    def __init__(self):
        self.release = threading.Event()
        self.contexts = []

    def status(self, force=False):
        return dict(available=True, connected=True, auth_type='chatgpt', login_pending=False)

    def answer(self, instructions, prompt, model, **kwargs):
        context = json.loads(prompt.split('Measured run context:\n')[1].split('\nDriver question:\n')[0])
        self.contexts.append(context)
        page = kwargs['tool_handler']('list_evidence', {'section':'laps'})
        if 'error' in page:
            raise ValueError(page['error'])
        if not self.release.wait(20):
            raise ValueError('The test did not finish its session change.')
        return {'text':'## Selected laps\n\nCheck entry speed on the selected laps.', 'model':'Offline test'}


def check(browser, url, runs, provider, shots):
    current, baseline, other, duplicate = runs
    desktop, phone = {'width':1440,'height':900}, {'width':390,'height':844}
    errors = []
    def new_window():
        window = browser.new_page(viewport=desktop)
        window.set_default_timeout(9500)
        window.on('pageerror', lambda e:errors.append(str(e)))
        window.goto(url)
        window.wait_for_selector('#workspace:visible')
        return window

    def open_run(window, run):
        window.click(f'.run-button[data-run="{run}"]')
        window.wait_for_function('id => state.run?.id===id', arg=run)

    def message(window, text):
        window.wait_for_function("text => document.getElementById('notice').textContent.includes(text)", arg=text)

    def select(window, run):
        window.select_option('#baseline-select', run)
        window.wait_for_selector('#comparison .comparison-result')

    def save_brief(window):
        window.click('#notes-form button[type=submit]')

    page = new_window()
    open_run(page, current)
    # Run info must discard the previous project's text on a different layout.
    page.click('#info-button')
    assert page.is_visible('#project-banner')
    assert page.inner_text('#project-title') == 'Full course test'
    assert page.inner_text('#project-vision') == 'Check balance through turn one.'
    page.click('#info-dialog .close-dialog')
    open_run(page, other)
    page.click('#info-button')
    assert page.is_hidden('#project-banner')
    for selector in ('#project-title', '#project-vision', '#project-run-note'):
        assert page.text_content(selector) == '', selector
    page.click('#info-dialog .close-dialog')
    open_run(page, current)
    page.click('[data-tab=engineer]')
    page.fill('#feedback','Loose on exit')
    page.fill('#question','Where did I lose time?')
    page.select_option('#question-scope','region')
    page.click('[data-tab=conditions]')
    page.fill('#manual-conditions','Clear track, new tires')
    page.click('#save-conditions')
    message(page,'Condition notes saved')
    saved = server.load_run(current)['notes']
    assert saved['manual_conditions']=='Clear track, new tires' and not saved['feedback']
    open_run(page,baseline)
    assert not page.input_value('#feedback') and not page.input_value('#question')
    assert not page.input_value('#manual-conditions')
    open_run(page,current)
    page.reload()
    page.wait_for_selector('#workspace:visible')
    assert page.input_value('#feedback')=='Loose on exit'
    assert page.input_value('#question')=='Where did I lose time?'
    assert page.input_value('#question-scope')=='region'

    peer = new_window()
    open_run(peer,current)
    peer.click('[data-tab=engineer]')
    peer.fill('#feedback','Rear moves on entry')
    save_brief(peer)
    message(peer,'Engineering brief saved')
    page.click('[data-tab=engineer]')
    save_brief(page)
    message(page,'edited elsewhere')
    assert page.input_value('#feedback')=='Loose on exit'
    page.click('[data-tab=compare]')
    page.click('#review-reload')
    message(page,'Saved session reloaded')
    page.click('[data-tab=engineer]')
    assert 'Rear moves on entry' in page.inner_text('#brief-conflicts')
    page.click('[data-keep="feedback"]')
    save_brief(page)
    message(page,'Engineering brief saved')
    assert server.load_run(current)['notes']['feedback']=='Loose on exit'

    # Hold the save, finish another edit and switch sessions before its response.
    pending = []
    def hold_save(route):
        pending.append(route)
    page.route('**/api/notes',hold_save)
    page.fill('#vision','First target')
    with page.expect_request('**/api/notes'):
        save_brief(page)
    page.fill('#vision','Next target')
    open_run(page,baseline)
    assert len(pending)==1
    pending.pop().continue_()
    page.unroute('**/api/notes',hold_save)
    page.evaluate('id=>Review.settled(id)',current)
    assert page.evaluate('state.run.id')==baseline and page.input_value('#vision')!='First target'
    assert server.load_run(current)['notes']['vision']=='First target'
    open_run(page,current)
    assert page.input_value('#vision')=='Next target'
    save_brief(page)
    message(page,'Engineering brief saved')

    # Changing the baseline hides the old chart, selections and decision draft.
    page.click('[data-tab=compare]')
    held = []
    def hold_comparison(route):
        if 'baseline='+other in route.request.url:
            held.append(route)
        else:
            route.continue_()
    page.route('**/api/compare?*',hold_comparison)
    with page.expect_request('**/api/compare?*'):
        page.select_option('#baseline-select',other)
    select(page,baseline)
    assert len(held)==1, [route.request.url for route in held]
    with page.expect_response('**/api/compare?*'):
        held.pop().continue_()
    page.unroute('**/api/compare?*',hold_comparison)
    page.wait_for_function('() => document.querySelectorAll(".pace-table tbody tr").length===2')
    assert page.evaluate('state.baseline')==baseline
    assert '−2.000' in page.inner_text('.comparison-result') or '-2.000' in page.inner_text('.comparison-result')
    page.select_option('#verdict','keep')
    page.fill('#verdict-notes','Repeat with matched track temperature')
    page.select_option('#baseline-select',other)
    page.wait_for_selector('#comparison .review-alert')
    assert not page.locator('#cross-run-chart').count()
    assert page.is_disabled('#save-verdict') and not page.input_value('#verdict-notes')
    assert page.is_hidden('#ai-baseline-option')
    select(page,duplicate)
    page.select_option('#verdict','keep')
    assert page.is_disabled('#save-verdict') and 'independent' in page.inner_text('#review-status')
    select(page,baseline)
    assert page.input_value('#verdict-notes')=='Repeat with matched track temperature'

    # An older draft cannot silently change its lap set after a peer edit.
    open_run(peer,baseline)
    peer.click('[data-tab=stint]')
    peer.locator('[data-use="2"]').uncheck()
    peer.wait_for_function("() => state.run.notes.excluded_laps.includes(2)")
    page.click('#save-verdict')
    page.wait_for_selector('#rebind-verdict:visible')
    assert page.is_disabled('#save-verdict')
    assert server.load_run(current)['notes']['verdict']=='untested'
    page.click('#rebind-verdict')
    page.click('#save-verdict')
    message(page,'Experiment verdict saved')
    page.reload()
    page.wait_for_selector('#comparison .comparison-result')
    assert page.input_value('#baseline-select')==baseline
    assert page.input_value('#verdict')=='keep'
    assert 'Saved verdict' in page.inner_text('#saved-decision')
    assert page.locator('.pace-table tbody tr').first.locator('td').first.inner_text()=='2'
    for size in (desktop,phone):
        page.set_viewport_size(size)
        page.wait_for_function("""() => {
          const panel=document.getElementById('tab-compare');
          return document.documentElement.scrollWidth<=innerWidth && panel.scrollWidth<=panel.clientWidth+1;
        }""")
        page.wait_for_selector('#cross-run-chart svg')
        if not page.evaluate("document.querySelector('#comparison .selection-list').open"):
            page.click('#comparison .selection-list summary')
        page.evaluate("document.getElementById('tab-compare').scrollTop=0")
        page.screenshot(path=shots/f"review-{size['width']}.png")
    page.set_viewport_size(desktop)
    page.click('[data-tab=stint]')
    page.locator('[data-use="1"]').uncheck()
    page.wait_for_function("() => state.run.notes.excluded_laps.includes(1)")
    page.click('[data-tab=compare]')
    page.wait_for_selector('#saved-decision.outdated')
    assert 'This run has changed' in page.inner_text('#saved-decision')

    # A map draft follows its run and survives a different window saving the same layout.
    page.click('[data-tab=telemetry]')
    page.click('#edit-map-button')
    page.fill('#map-source-title','Candidate map')
    page.locator('#map-dialog .close-dialog').click()
    page.reload()
    page.wait_for_selector('#workspace:visible')
    page.click('#edit-map-button')
    assert page.input_value('#map-source-title')=='Candidate map'
    peer.click('[data-tab=telemetry]')
    peer.click('#edit-map-button')
    peer.fill('#map-source-title','Verified circuit diagram')
    peer.click('#save-corner-map')
    message(peer,'revision saved')
    peer.locator('#map-dialog .close-dialog').click()
    page.click('#save-corner-map')
    page.wait_for_selector('#map-keep-draft:visible')
    assert page.is_disabled('#save-corner-map')
    page.click('#map-saved-copy summary')
    assert 'Verified circuit diagram' in page.inner_text('#map-saved-copy')
    page.click('#map-use-saved')
    assert page.input_value('#map-source-title')=='Verified circuit diagram'
    page.locator('#map-dialog .close-dialog').click()

    # A response must never replace a different session or erase a newer question.
    page.click('[data-tab=engineer]')
    page.select_option('#question-scope','run')
    assert not page.is_checked('#ai-include-baseline')
    page.check('#ai-include-baseline')
    with page.expect_response('**/api/ai-jobs') as sent:
        page.click('#ask-button')
    assert sent.value.ok, sent.value.text()
    page.fill('#question','Second question')
    open_run(page,other)
    page.fill('#question','Question for the other layout')
    assert page.is_hidden('#cancel-investigation') and page.is_disabled('#ask-button')
    provider.release.set()
    page.wait_for_function('() => !activeJob')
    assert page.input_value('#question')=='Question for the other layout'
    assert page.evaluate('state.run.id')==other and not page.locator('#ai-history article').count()
    open_run(page,current)
    page.wait_for_selector('#ai-history article')
    assert page.input_value('#question')=='Second question'
    assert not page.is_checked('#ai-include-baseline')
    assert provider.contexts[0]['comparison']['baseline_id']==baseline
    page.click('.evidence-coverage > summary')
    assert 'Initial context' in page.inner_text('.evidence-coverage')
    assert '1 catalog page supplied' in page.inner_text('.evidence-coverage')
    page.fill('#feedback','New debrief')
    save_brief(page)
    message(page,'Engineering brief saved')
    page.wait_for_selector('.answer .review-alert')
    assert not errors,errors
    peer.close()
    page.close()


def main():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        server.DATA, server.CODEX = root/'data', OfflineEngineer()
        server.AI_PROVIDER, server.API_KEY = 'chatgpt',''
        def add(filename, **kwargs):
            path = root/filename
            if filename=='Baseline.ibt':
                recording(path,slower=True)
            else:
                make_log(path,**kwargs)
            return server.import_run(path)
        baseline = add('Baseline.ibt')
        mismatch = add('Short course.ibt')
        mismatch['metadata']['configuration'] = 'Short course'
        server.save_run(mismatch)
        duplicate = add('Second import.ibt',arb=3,track_temp=34)
        candidate = add('Front bar test.ibt',arb=3,track_temp=34)
        server.atomic_json(server.DATA/'project.json', {
            'track_id': '1', 'configuration': '', 'car_match': ['test car'],
            'title': 'Full course test', 'vision': 'Check balance through turn one.'})
        save_profile(server.DATA,candidate,{
            'track_id':'1', 'configuration':'', 'validated':True,
            'source':{'title':'Circuit plan','url':'https://example.org/map'},
            'corners':[{'label':'T1','start':10,'reference':15,'end':20}]},server.atomic_json)
        shots = Path(__file__).resolve().parents[1]/'test-results'
        shots.mkdir(exist_ok=True)
        ids = [r['id'] for r in (candidate,baseline,mismatch,duplicate)]
        with server.ThreadingHTTPServer(('127.0.0.1',0), server.Handler) as http:
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                with sync_playwright() as p:
                    browser = p.chromium.launch(channel='msedge',headless=True)
                    try:
                        check(browser, f'http://127.0.0.1:{http.server_port}', ids, server.CODEX, shots)
                    finally:
                        server.CODEX.release.set()
                        browser.close()
            finally:
                http.shutdown()
    print('Passed two-window edits, late responses, scoped drafts, saved evidence, map conflicts and desktop/phone layouts.')


if __name__=='__main__':
    main()
