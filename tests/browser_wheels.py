"""Edge acceptance of native wheel inspection on generated IBTs."""
import json
from pathlib import Path
import sys
import tempfile
import threading

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright, expect
import server
from test_wheel_inspection import wheel_log


def main():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        server.DATA = root/'data'
        server.API_KEY = ''
        class Offline:
            def status(self,force=False):
                return dict(available=False,connected=False,login_pending=False)
        server.CODEX = Offline()
        path = root/'suspension.ibt'
        wheel_log(path)
        first = server.import_run(path)
        shots = Path('test-results')
        shots.mkdir(exist_ok=True)
        http = server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler,remote_port=0)
        threading.Thread(target=http.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge',headless=True)
                page = browser.new_page(viewport=dict(width=1440,height=900))
                errors = []
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{http.server_port}')
                def export():
                    with page.expect_download() as download:
                        page.click('#view-export')
                    return json.loads(download.value.path().read_text(encoding='utf8'))

                def save_view(name,rev):
                    page.fill('#view-name',name)
                    page.click('#view-save')
                    expect(page.locator('#view-message')).to_contain_text('revision '+str(rev))

                page.click('[data-tab=telemetry]')
                page.click('#catalog-open')
                page.fill('#catalog-search','shock velocity')
                expect(page.locator('#catalog-list button')).to_have_count(4)
                page.click('#catalog-list button[data-name="LFshockVel"]')
                page.click('#catalog-wheels')
                expect(page.locator('.wheel-row')).to_have_count(11)
                row = '[data-channel="RFrideHeight"]'
                peak = '.wheel-row'+row+' [data-side="0"] .wheel-min'
                expect(page.locator(peak)).to_have_attribute('data-sample','1440')
                page.click(peak)
                sel = page.locator('#wheel-evidence [data-side="0"]')
                ref = page.locator('#wheel-evidence [data-side="1"]')
                expect(sel).to_have_attribute('data-sample','1440')
                expect(ref).to_have_attribute('data-sample','5040')
                marker = page.locator('#wheel-marker')
                expect(marker).to_be_visible()
                point = marker.get_attribute('cx')
                page.click('#wheel-time')
                expect(sel).to_have_attribute('data-sample','1440')
                expect(page.locator(peak)).to_have_attribute('data-sample','1440')
                page.click('#wheel-next')
                expect(sel).to_have_attribute('data-sample','1441')
                page.keyboard.press('ArrowLeft')
                expect(sel).to_have_attribute('data-sample','1440')
                assert marker.get_attribute('cx')==point
                page.click('#wheel-next')
                page.click('#view-open')
                page.select_option('#view-channel','RFrideHeight')
                page.click('#view-up')
                page.check('#view-lock')
                save_view('Turn 4 suspension',1)
                page.click('#view-close')
                evidence = export()
                assert evidence['settings']['order'][4]=='RFrideHeight'
                assert evidence['settings']['sources'][0]['zero']==1440
                assert evidence['settings']['sources'][0]['cursor']==1441
                assert evidence['laps'][0]['channels']['RFrideHeight']['low']['sample']==1440
                assert evidence['laps'][0]['source']['sha']==first['recording']['sha256']
                assert evidence['laps'][0]['sample'][0]==1320
                page.click('#wheel-prev')
                for width,height in [(1440,900),(390,844)]:
                    page.set_viewport_size(dict(width=width,height=height))
                    page.wait_for_function("""() => {
                        const canvas=document.querySelector('.wheel-row canvas');
                        return canvas.width===canvas.clientWidth && canvas.width>80 &&
                            ['wheel-deck','wheel-inspector'].every(id=>$(id).scrollWidth<=$(id).clientWidth+1);
                    }""")
                    ticks = page.locator('.wheel-axis>div:first-of-type span:visible')
                    boxes = [tick.bounding_box() for tick in ticks.all()]
                    assert len(boxes)==(7 if width>700 else 3)
                    assert all(a['x']+a['width']<b['x'] for a,b in zip(boxes,boxes[1:]))
                    plot = page.locator('.wheel-row canvas').first.bounding_box()
                    mid = boxes[len(boxes)//2]
                    assert abs((mid['x']+mid['width']/2)-(plot['x']+plot['width']/2))<1
                    page.screenshot(path=shots/f'wheels22-{width}.png')
                    page.click('#platform-view')
                    expect(page.locator('.wheel-row')).to_have_count(9)
                    expect(page.locator('[data-formula]')).to_have_count(7)
                    expect(page.locator('#platform-label')).to_contain_text('Platform mean' if width==1440 else 'Diagonal')
                    page.click('[data-formula="PlatformMean"]')
                    expect(page.locator('#platform-equation')).to_have_text('(LF + RF + LR + RR) / 4')
                    page.click('[data-formula="Diagonal"]')
                    expect(page.locator('#platform-equation')).to_have_text('(LF + RR − RF − LR) / 2')
                    expect(page.locator('#platform-values [data-side="0"]')).to_contain_text('-30.77')
                    page.click('.wheel-row[data-channel="Diagonal"] [data-side="0"] .wheel-max')
                    expect(sel).to_have_attribute('data-sample','1440')
                    page.wait_for_function("""() => {
                        const canvas=document.querySelector('.wheel-row canvas');
                        return canvas.width===canvas.clientWidth && canvas.width>80 &&
                            ['wheel-deck','wheel-inspector','platform-inspect'].every(id=>$(id).scrollWidth<=$(id).clientWidth+1);
                    }""")
                    page.screenshot(path=shots/f'platform23-{width}.png')
                    if width==1440:
                        report = export()
                        assert report['settings']['formula']=='Diagonal'
                        ch = report['laps'][0]['channels']
                        assert ch['Diagonal']['high']['sample']==1440
                        assert all(w+'rideHeight' in ch for w in ('LF','RF','LR','RR'))
                        page.click('#view-open')
                        save_view('Turn 4 suspension',2)
                        page.click('#view-close')
                    page.click('#view-open')
                    expect(page.locator('#view-revision option')).to_have_count(2)
                    page.select_option('#view-revision',index=1)
                    page.wait_for_function("""() => {
                        const el=$('view-library');
                        return el.scrollWidth<=el.clientWidth+1&&el.scrollHeight<=el.clientHeight+1;
                    }""")
                    page.screenshot(path=shots/f'views26-{width}.png')
                    page.click('#view-close')
                    page.click('#platform-driver')
                    expect(page.locator('.wheel-row')).to_have_count(12)
                    page.click('#platform-driver')
                    page.click('#platform-angles')
                    expect(page.locator('.wheel-row')).to_have_count(7)
                    page.click('#platform-angles')
                    page.click('#wheel-distance')
                    expect(sel).to_have_attribute('data-sample','1440')
                    page.click('#wheel-time')
                    page.click('#wheel-view')
                    expect(sel).to_have_attribute('data-sample','1440')
                    page.click('#impact-view')
                    expect(page.locator('#impact-event option')).to_have_count(5)
                    page.select_option('#impact-event','1')
                    expect(page.locator('.wheel-row')).to_have_count(7)
                    expect(page.locator('#impact-count')).to_contain_text('1/3 eligible')
                    expect(sel).to_have_attribute('data-sample','1439')
                    expect(page.locator('#impact-summary')).to_contain_text('283 ms')
                    expect(page.locator('#impact-pass option[value="2"]')).to_contain_text('None in band')
                    assert '-0.0 pp' not in page.locator('#impact-summary').inner_text()
                    if width==1440:
                        report = export()
                        assert report['impact']['event']['sample']==1439
                        assert len(report['impact']['passes'])==3
                        assert report['impact']['rules']['trigger']==200
                    page.click('#impact-phases button:has-text("Recovery")')
                    expect(sel).to_have_attribute('data-sample','1456')
                    page.click('#impact-phases button[data-peak]')
                    expect(sel).to_have_attribute('data-sample','1439')
                    page.wait_for_function("""() => ['impact-tools','wheel-deck','wheel-inspector'].every(
                        id=>$(id).scrollWidth<=$(id).clientWidth+1)""")
                    page.screenshot(path=shots/f'impacts25-{width}.png')
                    page.select_option('#impact-pass','2')
                    expect(page.locator('#wheel-evidence [data-side="1"] b')).to_contain_text('L3')
                    expect(sel).to_have_attribute('data-sample','1439')
                    page.select_option('#impact-pass','1')
                    expect(page.locator('#wheel-evidence [data-side="1"] b')).to_contain_text('L2')
                    page.select_option('#impact-event','0')
                    expect(page.locator('#impact-summary')).to_contain_text('Suspect height')
                    expect(sel).to_have_attribute('data-sample','720')
                    page.click('#wheel-view')
                    page.click('#wheel-distance')
                    page.click(peak)
                    page.click('#wheel-time')
                    page.click('#damper-view')
                    expect(page.locator('.damper-panel')).to_have_count(4)
                    expect(page.locator('.damper-bars button')).to_have_count(88)
                    expect(sel).to_have_attribute('data-sample','1440')
                    page.click('[data-wheel="LF"] [data-bin="12"]')
                    page.keyboard.press('ArrowLeft')
                    expect(page.locator('#damper-bin')).to_have_text('[0, 10) mm/s')
                    expect(page.locator('.damper-bars [aria-pressed=true]')).to_have_count(4)
                    expect(page.locator('.damper-readings [data-side="0"] span').first).to_contain_text('4.000 s used')
                    page.wait_for_function("""() => ['wheel-deck','wheel-inspector','damper-tools'].every(
                        id=>$(id).scrollWidth<=$(id).clientWidth+1)""")
                    assert '-0.00 pp' not in page.locator('#wheel-deck').inner_text()
                    page.screenshot(path=shots/f'dampers24-{width}.png')
                    if width==1440:
                        report = export()
                        h = report['laps'][0]['dampers']['LFshockVel']
                        assert abs(sum(b['seconds'] for b in h['bins'])-4)<1e-8
                        assert report['comparison']['metric']=='bin_share_pp'
                    page.click('[data-wheel="LF"] [data-bin="21"]')
                    expect(page.locator('#damper-bin')).to_have_text('≥ 100 mm/s')
                    expect(page.locator('[data-wheel="LF"] [data-side="1"] .damper-strip')).to_be_enabled()
                    page.click('[data-wheel="LF"] [data-bin="11"]')
                    page.click('[data-wheel="LF"] [data-side="1"] .damper-strip')
                    expect(ref).to_have_class('active')
                    jumped = ref.get_attribute('data-sample')
                    assert jumped!='5040'
                    page.select_option('#damper-preset','25')
                    expect(page.locator('#damper-bin')).to_have_text('[0, 25) mm/s')
                    page.fill('#damper-width','7')
                    page.locator('#damper-width').blur()
                    expect(page.locator('#damper-bin')).to_have_text('[0, 7) mm/s')
                    page.select_option('#damper-preset','10')
                    page.click('#wheel-view')
                    expect(ref).to_have_attribute('data-sample',jumped)
                    page.click(peak)
                    expect(sel).to_have_attribute('data-sample','1440')
                page.click('#wheel-distance')
                expect(sel).to_have_attribute('data-sample','1440')
                page.click('#wheel-pins input[value="inputs"]')
                expect(page.locator('.wheel-row')).to_have_count(8)
                page.click('#wheel-pins input[value="inputs"]')
                page.select_option('#wheel-zone',index=2)
                expect(page.locator('.wheel-row')).to_have_count(11)
                page.select_option('#wheel-zone','full')
                page.select_option('#wheel-lap','2')
                page.select_option('#wheel-lap','0')
                expect(page.locator(peak)).to_have_attribute('data-sample','1440')
                page.keyboard.press('Escape')
                page.set_viewport_size(dict(width=1440,height=900))
                page.evaluate("""localStorage.setItem('stint.wheelInspection.v1',JSON.stringify({pins:['height'],span:'5'}))""")
                page.click('#wheel-open')
                expect(page.locator(peak)).to_have_attribute('data-sample','1440')
                expect(page.locator('.wheel-row')).to_have_count(4)
                expect(page.locator('#wheel-span')).to_have_value('5')
                page.check('#wheel-pins input[value="velocity"]')
                page.check('#wheel-pins input[value="inputs"]')
                page.click('#view-open')
                expect(page.locator('#view-revision option')).to_have_count(2)
                page.select_option('#view-revision',index=1)
                page.click('#view-apply')
                expect(sel).to_have_attribute('data-sample','1441')
                assert export()['settings']==evidence['settings']
                page.click('#damper-view')
                page.fill('#damper-width','7')
                page.locator('#damper-width').blur()
                page.click('[data-wheel="LF"] [data-bin="20"]')
                page.click('#view-open')
                expect(page.locator('#view-save')).to_be_enabled()
                save_view('Damper tails',1)
                page.click('#view-close')
                page.select_option('#damper-preset','25')
                page.click('#view-open')
                expect(page.locator('#view-revision option')).to_have_count(3)
                page.click('#view-apply')
                expect(page.locator('#wheel-status')).to_contain_text('Damper tails')
                expect(page.locator('#damper-bin')).to_have_text('[63, 70) mm/s')
                assert export()['histogram']['edges_mm_s']==list(range(-70,71,7))
                page.click('#impact-view')
                expect(page.locator('#impact-event option')).to_have_count(5)
                page.select_option('#impact-event','1')
                page.click('#impact-phases button:has-text("Recovery")')
                page.click('#view-open')
                expect(page.locator('#view-save')).to_be_enabled()
                save_view('Recovery',1)
                page.click('#view-close')
                page.click('#platform-view')
                page.click('#view-open')
                expect(page.locator('#view-revision option')).to_have_count(4)
                page.click('#view-apply')
                expect(page.locator('#wheel-status')).to_contain_text('Recovery')
                expect(sel).to_have_attribute('data-sample','1456')
                assert export()['impact']['event']['sample']==1439
                page.click('#wheel-close')
                assert page.evaluate('state.lap===0 && state.reference===1 && state.zoom.join()==="0,100"')
                other = root/'reference.ibt'
                wheel_log(other,missing=('RRshockVel','RRrideHeight'))
                second = server.import_run(other)
                page.reload()
                page.click('[data-tab=lap-comparison]')
                page.select_option('#lc-run-selected',first['id'])
                page.wait_for_selector('#lc-lap-selected:enabled')
                page.select_option('#lc-run-reference',second['id'])
                page.click('#lc-wheels',timeout=12000)
                expect(page.locator('.wheel-row[data-channel="RRshockVel"] [data-side="1"] b')).to_have_text('Missing')
                page.click('#view-open')
                expect(page.locator('#view-revision option')).to_have_count(4)
                page.select_option('#view-revision',index=3)
                page.click('#view-apply')
                expect(page.locator('#wheel-status')).to_contain_text('Mapped by distance')
                mapped = export()
                assert mapped['laps'][1]['channels']['RRshockVel']['status']=='missing'
                assert mapped['laps'][1]['source']['sha']==second['recording']['sha256']
                assert mapped['settings']['order']==evidence['settings']['order']
                page.click('#wheel-distance')
                page.click('.wheel-row[data-channel="LFshockVel"] [data-side="1"] .wheel-max')
                expect(ref).to_have_class('active')
                page.click('#wheel-time')
                assert ref.get_attribute('data-sample')==page.locator('.wheel-row[data-channel="LFshockVel"] [data-side="1"] .wheel-max').get_attribute('data-sample')
                page.click('#platform-view')
                page.click('[data-formula="Diagonal"]')
                expect(page.locator('#platform-values [data-side="1"] output')).to_have_text('Unavailable')
                expect(page.locator('#platform-values [data-side="1"]')).to_contain_text('Missing')
                expect(page.locator('.wheel-row[data-channel="Diagonal"] [data-side="1"] .wheel-max')).to_be_disabled()
                page.click('[data-formula="FrontMean"]')
                expect(page.locator('#platform-values [data-side="1"] output')).to_contain_text('mm')
                page.click('#damper-view')
                expect(page.locator('[data-wheel="RR"] .damper-readings [data-side="1"] strong')).to_have_text('Missing')
                expect(page.locator('[data-wheel="RR"] [data-side="1"] .damper-strip')).to_be_disabled()
                page.click('#wheel-distance')
                page.select_option('#wheel-ref','')
                expect(page.locator('.damper-strip')).to_have_count(4)
                page.select_option('#wheel-zone',index=2)
                expect(page.locator('.damper-strip')).to_have_count(4)
                page.click('#impact-view')
                expect(page.locator('#impact-event')).to_be_disabled()
                expect(page.locator('#impact-summary')).to_contain_text('No ')
                expect(page.locator('#impact-pass')).to_be_disabled()
                page.select_option('#wheel-zone','full')
                expect(page.locator('#impact-event option')).to_have_count(5)
                # Lap three has no LF velocity trigger. Do not pick an unrelated event.
                page.select_option('#wheel-lap','2')
                expect(page.locator('#view-open')).to_be_enabled()
                page.click('#view-open')
                expect(page.locator('#view-revision option')).to_have_count(4)
                page.select_option('#view-revision',index=0)
                page.click('#view-apply')
                expect(page.locator('#wheel-status')).to_contain_text('Mapped by distance')
                expect(page.locator('#impact-summary')).to_contain_text('No matching saved event')
                restored = export()
                assert restored['impact']['event'] is None and not restored['impact']['passes']
                assert 'LFshockDefl' in restored['settings']['order']
                assert 'RFshockVel' not in restored['settings']['order']
                page.select_option('#wheel-lap','0')
                expect(page.locator('#impact-event option')).to_have_count(5)
                page.select_option('#impact-event','1')
                page.select_option('#impact-pass','2')
                expect(page.locator('#wheel-evidence [data-side="1"] b')).to_contain_text('L3')
                expect(page.locator('#wheel-ref')).to_have_value('2')
                # Hold the real lap-one request until lap three has finished loading.
                page.click('#wheel-close')
                page.click('[data-tab=telemetry]')
                pending = []
                def delay_first(route):
                    if route.request.post_data_json['lap_ids']==[0] and not pending:
                        pending.append(route)
                    else:
                        route.continue_()
                page.route('**/api/wheel-inspection',delay_first)
                with page.expect_request(lambda r:r.url.endswith('/api/wheel-inspection')
                                         and r.post_data_json['lap_ids']==[0]):
                    page.click('#wheel-open')
                page.select_option('#wheel-lap','2')
                expect(page.locator('#wheel-evidence [data-side="0"] b')).to_contain_text('L3')
                with page.expect_request_finished(lambda r:r==pending[0].request):
                    pending[0].continue_()
                assert export()['laps'][0]['number']==3
                expect(page.locator('#wheel-evidence [data-side="0"] b')).to_contain_text('L3')
                assert not errors,errors
                browser.close()
                print('Wheel inspection passed on desktop and phone including cross-file missing lanes and both axes.')
        finally:
            http.shutdown()
            http.server_close()


if __name__=='__main__':
    main()
