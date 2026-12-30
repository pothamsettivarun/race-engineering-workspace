"""Inspect paired evidence at workstation and phone widths using temporary IBTs."""
from pathlib import Path
import sys
import json
from hashlib import sha256
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright

import server
from test_lap_comparison import recording
from test_workspace import make_log
from test_garage import export
from lap_comparison import save_segments


def check(browser, url, baseline, current, hot):
    page = browser.new_page(viewport={'width': 1440, 'height': 900})
    page.set_default_timeout(10000)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(url)
    page.wait_for_selector('#workspace:visible')
    page.locator(f'.run-button[data-run="{current}"]').click()
    page.wait_for_function('id => state.run?.id===id', arg=current)
    page.click('[data-tab=setup]')
    page.click('#tab-setup [data-garage]')
    dialog = page.locator('#garage-dialog')
    dialog.get_by_text('Choose an exported setup sheet', exact=False).wait_for()
    def upload(name, raw):
        dialog.locator('#garage-file').set_input_files(dict(name=name, mimeType='text/html', buffer=raw))
    upload('First.htm', export())
    dialog.locator('.garage-table').first.wait_for()
    upload('Other.html', export(title='Revision &lt;b&gt;B&lt;/b&gt;', camber='-3.0 deg'))
    dialog.locator('.garage-table.paired').wait_for()
    assert dialog.locator('.changed').inner_text() == '-3.0 deg'
    assert 'Revision <b>B</b>' in dialog.inner_text()
    assert dialog.locator('#garage-description b').count() == 0
    dialog.locator('#garage-filter').select_option('all')
    dialog.locator('#garage-search').fill('migration')
    assert '-2' in dialog.locator('#garage-values').inner_text()
    dialog.locator('#garage-base').select_option('recording')
    dialog.get_by_text('The car identifiers differ', exact=False).wait_for()
    assert not dialog.locator('.garage-table').count()
    upload('Copy.htm', export())
    dialog.get_by_text('Already imported.', exact=False).wait_for()
    assert dialog.locator('#garage-current option').count() == 2
    dialog.locator('.close-dialog').click()
    page.click('#setup-history-button')
    page.locator('.revision-entry').first.wait_for()
    assert page.locator('.revision-entry').count() == 3
    page.locator(f'[data-baseline="{baseline}"]').click()
    page.wait_for_selector('#tab-compare:visible')
    panel = page.locator('.matched-review')
    panel.locator('summary').click()
    assert panel.locator('tbody tr').count() == 2
    assert '2 of 2 quicker' in panel.inner_text(), panel.inner_text()
    assert 'Starting fuel outside limit' in panel.inner_text()
    assert panel.locator('img').count() == 0
    plan = page.locator('.test-plan')
    assert 'ArbSetting' in plan.inner_text()
    plan.locator('.plan-order').select_option('BA')
    plan.locator('.plan-min').fill('2')
    plan.locator('.plan-build').click()
    with page.expect_download() as item:
        plan.locator('.plan-save').click()
    frozen = json.loads(item.value.path().read_text(encoding='utf8'))
    p = frozen['plan']
    assert p['orders']==['BA','AB'] and p['minimum']==2
    assert [k for k,v in p['baseline'].items() if v!=p['variant'][k]]==[p['setting']]
    plan.locator('.plan-factor').select_option('')
    assert not plan.locator('.plan-save').count()
    plan.locator('.plan-build').click()
    plan.locator('.plan-save').wait_for()
    assert 'second minus first' in plan.inner_text()
    for w,h in [(390,844),(1440,900)]:
        page.set_viewport_size({'width':w,'height':h})
        plan.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert plan.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    events = page.locator('.event-check')
    events.locator('.check-events').click()
    events.get_by_text('Inconclusive · 1 of 2', exact=False).wait_for()
    for label, arb in [('Base two', 4), ('Test two', 3)]:
        path = server.DATA.parent/(label+'.ibt')
        recording(path, event_id=102, slower=arb == 3, arb=arb)
        server.import_run(path)
    events.locator('.check-events').click()
    events.get_by_text('Advantage can reverse.', exact=False).wait_for()
    assert 'current quicker in 1 of 2 events' in events.inner_text()
    assert '1 recording without event IDs' in events.inner_text()
    events.locator('summary').first.click()
    for w, h in [(1440,900),(390,844)]:
        page.set_viewport_size({'width':w, 'height':h})
        events.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert events.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        page.screenshot(path=f'test-results/events-{w}.png')
    page.set_viewport_size({'width':1440,'height':900})
    panel.locator('.inspect-context').click()
    panel.locator('.pair-choice').wait_for()
    assert '2 of 2 pairs' in panel.inner_text()
    sector = panel.locator('.sector-panel')
    assert '-4.000 s' in sector.inner_text() and '2 of 2 quicker' in sector.inner_text()
    assert 'ArbSetting' in sector.inner_text()
    sector.locator('summary').click()
    assert sector.locator('img').count() == 0
    sector.locator('[data-segment="1"]').click()
    assert '+2.000 s' in sector.inner_text()
    sector.locator('summary').click()
    def report():
        with page.expect_download() as event:
            panel.locator('.export-experiment').click()
        preview = browser.new_page()
        with tempfile.TemporaryDirectory() as dest:
            path = Path(dest) / event.value.suggested_filename
            assert path.suffix == '.html'
            event.value.save_as(path)
            preview.goto(path.as_uri())
            assert preview.title() == 'Stint · Setup experiment'
        assert preview.locator('img,script').count() == 0
        assert 'T2 <img>' in preview.inner_text('body'), preview.inner_text('body')[:900]
        text = preview.inner_text('body')
        preview.close()
        return text

    exported = report()
    assert '-2.000 s median change' in exported and '2 of 2 pairs retained' in exported
    assert 'Manual exclusion' in exported and 'ArbSetting' in exported
    assert 'Across events' in exported and 'Advantage can reverse' in exported
    tires = panel.locator('.tire-panel')
    assert 'Tire condition' in exported and 'Start pressure' in exported
    assert 'Across the tread' in exported and 'Middle − shoulders' in exported
    assert tires.locator('tbody tr').count() == 4
    assert tires.locator('tbody tr').first.locator('td').nth(2).inner_text() == '+2.0'
    tires.locator('select').select_option(label='Peak surface · °C')
    assert tires.locator('tbody tr').last.locator('td').nth(2).inner_text() == '+2.0'
    panel.locator('input[value=traffic]').check()
    assert 'Inconclusive · 0 of 2 pairs retained' in report()
    assert 'No usable pairs' in sector.inner_text() and 'filtered out' in sector.inner_text()
    assert 'No pairs pass' in panel.inner_text()
    panel.locator('.pair-choice').select_option(index=1)
    assert 'Incomplete traffic coverage' in panel.inner_text()
    assert 'Selected pair excluded' in tires.inner_text()
    assert tires.locator('tbody tr').first.locator('td').last.inner_text() == '—'
    panel.locator('input[value=traffic]').uncheck()
    assert '2 of 2 pairs' in panel.inner_text()
    sector.locator('.sector-choice').select_option(index=0)
    for width, height in ((1440, 900), (390, 844)):
        page.set_viewport_size({'width': width, 'height': height})
        sector.evaluate("el => el.scrollIntoView({block:'center'})")
        page.evaluate("window.scrollTo(0,0)")
        assert sector.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        page.screenshot(path=f'test-results/corners-{width}.png')
        tires.locator('select').select_option(label='Start pressure · kPa')
        tires.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert tires.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert tires.locator('thead').evaluate('el=>el.offsetWidth>200 && getComputedStyle(el).clipPath==="none"')
        assert tires.locator('tbody tr').first.evaluate(
            'el=>new Set(Array.from(el.children,c=>c.getBoundingClientRect().top)).size===1')
        page.screenshot(path=f'test-results/tire-condition-{width}.png')
        tires.locator('select').select_option(label='Tread spread · °C')
        profile = tires.locator('.tread-profile')
        assert profile.locator('tbody tr').count() == 4
        assert profile.locator('tbody tr').first.locator('td').last.inner_text() == '78.5 / 83.5 / 88.5'
        assert tires.locator('.tire-result tbody tr').first.locator('td').nth(2).inner_text() == '+2.0'
        assert tires.locator('.tire-result tbody tr').nth(1).locator('td').last.inner_text() == '-4.0'
        assert tires.locator('.tire-result tbody tr').first.locator('td').first.inner_text() == '8.0'
        tires.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert tires.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        page.screenshot(path=f'test-results/tread-{width}.png')
        tires.locator('select').select_option(label='Middle − shoulders · °C')
        assert tires.locator('.tire-result tbody tr').first.locator('td').first.inner_text() == '0.0'
        tires.locator('select').select_option(label='Start pressure · kPa')
        assert not profile.locator('table').count()
        panel.evaluate("el => el.scrollIntoView({block:'center'})")
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert panel.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert panel.locator('.table-wrap').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        page.screenshot(path=f'test-results/matched-{width}.png')
    page.select_option('#baseline-select', hot)
    page.get_by_text('Inconclusive. No eligible laps', exact=False).wait_for()
    panel.locator('summary').click()
    assert 'Track temperature outside limit' in panel.inner_text()
    assert not panel.locator('tbody tr').count()
    assert not errors, errors


def check_service(browser, url, root, baseline):
    path = root / 'Left service.ibt'
    make_log(path, pit=True, tire_offset=1, arb=3, event_id=103, cooling=True)
    sha = sha256(path.read_bytes()).hexdigest()
    directory = server.DATA / 'tire-service'
    directory.mkdir(exist_ok=True)
    sheet = dict(version=1, recording_sha256=sha, entries=[
        dict(sample=0, wheel='LF', tire='T-10', state='reused', prior_use='Practice 1', source='Crew <A>'),
        dict(sample=0, wheel='RF', tire='T-12', state='new', source='Crew <A>')])
    (directory/(sha+'.json')).write_text(json.dumps(sheet), encoding='utf8')
    current = server.import_run(path)['id']
    page = browser.new_page(viewport={'width': 1440, 'height': 900})
    page.set_default_timeout(10000)
    page.goto(url)
    page.locator(f'.run-button[data-run="{current}"]').click()
    page.wait_for_function('id => state.run?.id===id', arg=current)
    page.click('[data-tab=compare]')
    page.select_option('#baseline-select', baseline)
    panel = page.locator('.matched-review')
    panel.locator('.inspect-context').click()
    choice = panel.locator('.pair-choice')
    choice.wait_for()
    changes = panel.locator('.installation-view')
    assert 'No tire change observed in either run' in changes.inner_text()
    ledger = panel.locator('.service-ledger')
    ledger.locator('summary').click()
    assert '1 reused' in ledger.inner_text() and 'Reused · T-10' in ledger.inner_text()
    assert 'Prior use Practice 1' in ledger.inner_text()
    assert 'Crew <A>' in ledger.inner_text()
    for w,h in [(390,844),(1440,900)]:
        page.set_viewport_size({'width':w,'height':h})
        ledger.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert ledger.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    history = panel.locator('.service-history')
    assert not history.locator('summary').count()
    choice.select_option(index=1)
    assert 'Partial change' in changes.inner_text()
    assert 'No confirmed tire history' in ledger.inner_text()
    assert 'Stop 1 · LF + LR / Log start · RF + RR' in changes.inner_text()
    assert 'Tire change observed in only one run' in changes.inner_text()
    assert 'Largest gap LF + LR' in changes.inner_text()
    history.locator('summary').click()
    assert history.locator('table').first.locator('tbody td:nth-child(2)').all_inner_texts() == [
        'Likely change', 'No reset', 'Likely change', 'No reset']
    warm = history.locator('table').nth(1)
    assert warm.locator('tbody td:nth-child(2)').all_inner_texts() == ['Yes', 'No', 'Yes', 'No']
    # This lap starts 49.5 s after exit. The recording contains +60 s, the pair must not.
    assert warm.locator('tbody tr').first.locator('td').all_inner_texts() == ['Yes', '48.5', '50.0', '—']
    with page.expect_download() as event:
        panel.locator('.export-experiment').click()
    html = event.value.path().read_text(encoding='utf8')
    assert 'Stop 1 · 3.0 s · sample 132' in html
    assert 'Crew &lt;A&gt;' in html and 'Prior use Practice 1' in html and 'Crew <A>' not in html
    assert 'Thermal history · retained laps' in html and 'Reheat sample' in html
    assert 'Sustained surface events · 15 s' in html and 'Sustained surface events · 5 s' in html
    assert 'Track positions · latest drop' in html and 'L1 · 62.5% · T2 &lt;img&gt;' in html
    assert 'L1 · 67.5% → L1 · 92.5%' in html
    assert 'Wheel history medians · paired differences' in html and 'Cooling delay (s) · 15 s hold' in html
    assert 'Inputs vs previous lap' in html
    assert 'Estimated onset and recovery' in html
    assert 'L1 · 37.5% · #45' in html and 'L1 · 92.5% · #111' in html
    assert '18.00 s between confirmations · 112.4% of drop regained' in html
    assert 'Exposure by lap distance' in html and '60–70% 4.62 (1 / 13.0 s)' in html
    assert '<td>60–70% × 1</td><td>90–100% × 1</td>' in html
    assert '<td>14–44</td><td>75</td><td>45–75</td><td>81–111</td>' in html
    assert '<td>9.5</td><td>160</td><td>180</td>' in html
    assert 'Tire changes at lap start' in html and 'Stop 1 · LF + LR / Log start · RF + RR' in html
    assert '<td>LF</td><td>Yes</td><td>48.5</td><td>50.0</td><td>—</td>' in html
    assert '<td>LF</td><td>Stop 1</td><td>2.55</td><td>0.8</td><td>51.0</td><td>135</td>' in html
    past = panel.locator('.wheel-history')
    past.locator('summary').click()
    actual = past.locator('table').last
    assert actual.locator('tbody td:nth-child(2)').all_inner_texts() == [
        'Stop 1', 'Log start', 'Stop 1', 'Log start']
    assert actual.locator('tbody tr').first.locator('td').all_inner_texts() == ['Stop 1', '2.55', '0.8', '51.0']
    for w, h in [(1440, 900), (390, 844)]:
        page.set_viewport_size({'width': w, 'height': h})
        history.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert history.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert history.evaluate("""el => {
            const cells = [...el.querySelectorAll('tbody tr:first-child td:first-of-type')];
            return cells.length === 2 && Math.abs(cells[0].offsetLeft-cells[1].offsetLeft) <= 1;
        }""")
        page.screenshot(path=f'test-results/exit-{w}.png')
        past.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert past.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=f'test-results/history-{w}.png')
        changes.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert changes.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        page.screenshot(path=f'test-results/installation-{w}.png')
        tires = panel.locator('.tire-panel')
        metric = tires.locator('select')
        metric.select_option(label='Largest drop · °C')
        assert tires.locator('.tire-result tbody tr').first.locator('td').nth(1).inner_text() == '9.5'
        detail = tires.locator('.thermal-detail')
        assert detail.locator('table').count() == 2
        assert detail.locator('table').first.locator('tbody tr').first.locator('td').last.inner_text() == '—'
        assert detail.locator('table').last.locator('tbody tr').first.locator('td').last.inner_text() == '11.5'
        tires.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert tires.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=f'test-results/thermal-{w}.png')
        metric.select_option(label='Drops · 15 s hold')
        right = detail.locator('table').last.locator('tbody tr').nth(1)
        assert right.locator('td').all_inner_texts()[:2] == ['1', '1']
        assert 'at least 10 °C apart' in tires.inner_text()
        assert tires.locator('.tire-result tbody tr').nth(1).locator('td').nth(2).inner_text() == '+1'
        assert tires.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        tires.evaluate("el=>el.scrollIntoView({block:'center'})")
        page.screenshot(path=f'test-results/sustained-{w}.png')
        location = detail.locator('.drop-location').filter(has=page.locator('summary > strong', has_text='RF')).last
        assert 'L1 · 62.5% · T2 <img>' in location.inner_text() and not location.locator('img').count()
        location.locator(':scope > summary').click()
        marker = location.locator('line').evaluate('''el=>{
            const rail=el.ownerSVGElement.getBoundingClientRect();
            return (el.getBoundingClientRect().left-rail.left)/rail.width;
        }''')
        assert abs(marker-.625) < .005, marker
        assert location.locator('dl').first.locator('dd').all_inner_texts() == [
            'L1 · 11.7% → L1 · 36.7%', 'L1 · 37.5% → L1 · 62.5%', 'L1 · 67.5% → L1 · 92.5%']
        assert location.locator('dl').last.locator('dd').all_inner_texts() == ['60–70% × 1', '90–100% × 1']
        unmatched = location.locator('.driver-study')
        unmatched.locator('summary').click()
        assert 'No comparable previous pass' in unmatched.inner_text()
        assert 'no matching position × 1' in unmatched.inner_text()
        unmatched.locator('summary').click()
        timing = location.locator('.thermal-timing')
        assert '18.00 s between confirmations · 112.4% of drop regained' in timing.inner_text()
        assert timing.locator('dd').all_inner_texts() == [
            'Cooling', 'Reheat', 'L1 · 37.5%', 'L1 · 67.5%', 'L1 · 37.5%', 'L1 · 67.5%',
            'L1 · 62.5%', 'L1 · 92.5%', '0.00 s', '0.00 s', '15.00 s', '15.00 s']
        assert location.locator('dl').nth(2).locator('dd').all_inner_texts() == ['30–40% × 1', '60–70% × 1']
        assert timing.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        timing.evaluate("el=>el.scrollIntoView({block:'center'})")
        page.screenshot(path=f'test-results/onset-{w}.png')
        location.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert tires.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        page.screenshot(path=f'test-results/track-thermal-{w}.png')
        for name, expected in [('Cooling delay (s)', '15.00'), ('Reheat delay (s)', '15.00'),
                               ('Confirmation gap (s)', '18.00'), ('Drop regained (%)', '112.43')]:
            metric.select_option(label=name+' · 15 s hold')
            row = tires.locator('.tire-result tbody tr').nth(1)
            cells = row.locator('td').all_inner_texts()
            assert cells[:3] == ['—', expected, '—'], (name, cells)
            assert tires.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        metric.select_option(label='Drops/min · 15 s hold')
        rates = tires.locator('.thermal-exposure')
        rates.get_by_role('button', name='RF', exact=True).click()
        assert '0.53' == tires.locator('.tire-result tbody tr').nth(1).locator('td').nth(1).inner_text()
        band = rates.locator('tbody tr').nth(6)
        assert '60–70%' in band.inner_text()
        assert band.locator('.rate-change').inner_text() == '+4.62'
        assert rates.locator('.rate-change').count() == 1
        assert '4.62' in band.inner_text() and '1 / 13.0 s' in band.inner_text()
        assert rates.locator('tbody tr').count() == 10
        rates.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert tires.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=f'test-results/exposure-{w}.png')
        metric.select_option(label='Reheats/min · 15 s hold')
        assert '5.45' in rates.locator('tbody tr').last.inner_text()
        assert rates.locator('[aria-pressed=true]').inner_text() == 'RF'
        metric.select_option(label='Reheats · 5 s hold')
        assert not rates.is_visible()
        assert 'hold for 5 s' in tires.inner_text()
        assert tires.locator('.tire-result tbody tr').nth(1).locator('td').nth(1).inner_text() == '1'
        metric.select_option(label='Reheat after drop · °C')
        assert tires.locator('.tire-result tbody tr').first.locator('td').nth(2).inner_text() == '—'
        metric.select_option(label='Start pressure · kPa')
        assert not detail.locator('table').count()
    install_filter = panel.locator('input[value=installation]')
    install_filter.check()
    assert 'No pairs pass' in panel.locator('.pair-result').inner_text()
    with page.expect_download() as event:
        panel.locator('.export-experiment').click()
    omitted = event.value.path().read_text(encoding='utf8')
    assert 'Thermal history · retained laps' not in omitted
    assert 'Inputs vs previous lap' not in omitted
    assert 'Estimated onset and recovery' not in omitted and 'L1 · 37.5% · #45' not in omitted
    assert 'Exposure by lap distance' not in omitted and '1 / 13.0 s' not in omitted
    assert 'Track positions · latest drop' not in omitted
    assert 'Sustained surface events' not in omitted and '81–111' not in omitted
    assert 'Tire changes at lap start' not in omitted and 'Stop 1 · LF + LR' not in omitted
    install_filter.uncheck()
    assert '2 of 2 pairs' in panel.locator('.pair-result').inner_text()
    panel.locator('input[value=traffic]').check()
    with page.expect_download() as event:
        panel.locator('.export-experiment').click()
    filtered = event.value.path().read_text(encoding='utf8')
    assert 'Earlier pit stops' not in filtered
    assert 'Wheel history at lap start' not in filtered
    choice.select_option(index=0)
    assert 'Stop 1' not in past.inner_text()
    assert 'Log start' in past.inner_text()
    assert not history.locator('summary').count()
    page.close()


def check_driver(browser, url, root, baseline):
    path = root / 'Driver inputs.ibt'
    make_log(path, tire_offset=1, arb=3, event_id=104, driver_probe=True)
    current = server.import_run(path)['id']
    page = browser.new_page(viewport={'width': 1440, 'height': 900})
    page.set_default_timeout(10000)
    page.goto(url)
    page.locator(f'.run-button[data-run="{current}"]').click()
    page.wait_for_function('id => state.run?.id===id', arg=current)
    page.click('[data-tab=compare]')
    page.select_option('#baseline-select', baseline)
    panel = page.locator('.matched-review')
    panel.locator('.inspect-context').click()
    # Lap 3 is the first review after the five lap 2 transitions.
    panel.locator('.pair-choice').select_option(index=2)
    panel.locator('.tire-panel select').select_option(label='Drops · 5 s hold')
    location = panel.locator('.drop-location').filter(has=page.locator('summary > strong', has_text='RF')).last
    location.locator('summary').first.click()
    study = location.locator('.driver-study')
    study.locator(':scope > summary').click()
    assert 'Cooling · 5 of 5 paired' in study.inner_text(), study.inner_text()
    cells = study.get_by_role('table').first.get_by_role('row').nth(1).locator('span').all_inner_texts()
    assert cells == ['Throttle · pp', '-20.00', '5', '-1.00'], cells
    group = study.locator('.corner-inputs').first
    assert 'By corner · Cooling · RF · Current' in group.inner_text()
    assert 'T1 · 3 paired · 1 lap · 0.00–50.00%' in group.inner_text(), group.inner_text()
    assert 'T2 <img> · 2 paired · 1 lap' in group.inner_text() and not group.locator('img').count()
    group.locator('summary').first.click()
    assert group.get_by_role('row').nth(1).locator('span').all_inner_texts() == ['Throttle · pp', '-30.00', '1', '—']
    for width in (1440, 390):
        page.set_viewport_size({'width': width, 'height': 900 if width > 500 else 844})
        group.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert study.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=f'test-results/driver-{width}.png')
    windows = location.locator('.window-study')
    windows.locator(':scope > summary').click()
    first = windows.locator(':scope > .corner-input').first
    first.locator('summary').click()
    assert 'T1 · Cooling · 3 events' in first.inner_text(), first.inner_text()
    assert 'Previous lap · 3 paired · 1 lap' in first.inner_text(), first.inner_text()
    assert 'Non-event · 1 paired · 1 lap' in first.inner_text(), first.inner_text()
    assert 'already paired on lap × 1' in first.inner_text()
    assert first.get_by_role('row').first.locator('span').all_inner_texts() == ['Window', '1 s', '2 s', '3 s']
    assert not windows.locator('img').count()
    for width in (1440, 390):
        page.set_viewport_size({'width': width, 'height': 900 if width > 500 else 844})
        first.evaluate("el=>el.scrollIntoView({block:'center'})")
        assert windows.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=f'test-results/windows-{width}.png')
    with page.expect_download() as event:
        panel.locator('.export-experiment').click()
    html = event.value.path().read_text(encoding='utf8')
    assert 'Time windows and non-event passes' in html and '148 vs 28' in html
    assert 'State matched' in html and 'Session checks' in html
    assert 'Recorded setup and tire use' in html and 'comparisons match setup' in html
    assert 'Distinct session IDs' in panel.locator('.session-thermal').inner_text()
    first.locator('summary').click()
    state = windows.locator('.state-review')
    state.locator(':scope > summary').click()
    assert 'Initial tire state' in state.inner_text() and '10 km' in state.inner_text()
    assert not state.locator('img').count()
    turn = state.locator('.corner-input').first
    turn.locator('summary').click()
    assert 'T1 · Cooling' in turn.inner_text() and 'Unmatched' in turn.inner_text()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert '-20.00 / 5 / -1.00' in html and '214 vs 94' in html
    assert 'Inputs by corner' in html and '-30.00 / 1 / —' in html and 'T2 &lt;img&gt;' in html
    page.close()


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        server.DATA = root / 'data'
        class OfflineConnection:
            def status(self, force=False):
                return dict(available=False, connected=False, login_pending=False)

        server.CODEX = OfflineConnection()
        server.API_KEY = ''
        server.AI_PROVIDER = 'api'
        recording(root / 'Baseline.ibt', slower=True, event_id=101, tire_offset=0)
        make_log(root / 'Hot track.ibt', track_temp=40)
        make_log(root / 'Front bar.ibt', arb=3, event_id=101, tire_offset=2, tread_offsets=(1, -2, .5, -1))
        baseline, hot, current = [server.import_run(p) for p in
                                  (root / 'Baseline.ibt', root / 'Hot track.ibt', root / 'Front bar.ibt')]
        current['notes'].update(excluded_laps=[1], setup_label='Front bar · B')
        server.save_run(current)
        save_segments(server.DATA, current, {'corners': [
            dict(label='T1', start=0, end=50), dict(label='T2 <img>', start=50, end=100)]}, server.atomic_json)
        with server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler) as http:
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                with sync_playwright() as p:
                    browser = p.chromium.launch(channel='msedge', headless=True)
                    try:
                        check(browser, f'http://127.0.0.1:{http.server_port}',
                              baseline['id'], current['id'], hot['id'])
                        check_service(browser, f'http://127.0.0.1:{http.server_port}', root, baseline['id'])
                        check_driver(browser, f'http://127.0.0.1:{http.server_port}', root, baseline['id'])
                    finally:
                        browser.close()
            finally:
                http.shutdown()
    print('Passed paired laps, manual exclusion, missing overlap, desktop and phone.')


if __name__ == '__main__':
    main()
