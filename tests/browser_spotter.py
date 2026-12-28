"""Windows/Edge acceptance with a generated video stream and real local OCR.

The test supplies its own canvas as the capture input. No desktop window,
saved race, simulator, external network, or pit command is required.
"""
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import expect, sync_playwright
import server
from test_remote import FakeSDK


class Practice(FakeSDK):
    camera = 0

    def read(self):
        if self.paused:
            return None
        t = self.sequence*.05
        frame = self.frame(t)
        p = 10.5+t/90
        frame['values'].update(CamCarIdx=self.camera, IsOnTrack=False, IsReplayPlaying=True,
            ReplaySessionNum=0, ReplaySessionTime=t, ReplayPlaySpeed=1, SessionTimeRemain=2844-t,
            CarIdxLapCompleted=[int(p)]*3, CarIdxLapDistPct=[p%1, (p-.12)%1, (p-.16)%1],
            LapCompleted=int(p), LapDistPct=p%1, FuelLevel=0)
        return frame


# Capture only this generated fixture, including for the cancellation checks.
WIDGET = """(amount) => {
 const canvas=document.createElement('canvas');canvas.width=920;canvas.height=420;
 const c=canvas.getContext('2d');
 c.fillStyle='#15191c';c.fillRect(0,0,920,420);c.fillStyle='white';c.font='bold 44px Segoe UI';
 c.fillText('Fuel',52,84);c.fillText(amount+' / 80.0 L',408,84);
 c.strokeStyle='#6e7477';c.beginPath();c.moveTo(50,122);c.lineTo(870,122);c.stroke();
 c.font='36px Segoe UI';
 c.fillText('Usage',440,193);c.fillText('Laps',710,193);
 for(const [name,usage,laps,y] of [['Last','2.10','9.5',275],['Session','2.00','10.0',354]]){
 c.fillText(name,52,y);c.fillText(usage,450,y);c.fillText(laps,724,y);}
 return canvas;
}"""
CAPTURE = """
(() => {
 const widget=__WIDGET__;
 const canvas=widget('20.1');
 window.paintFuel=value=>canvas.getContext('2d').drawImage(widget(value),0,0);
 setInterval(()=>canvas.getContext('2d').drawImage(canvas,0,0),150);
 const share=async options=>{
   if(options.audio!==false)throw new Error('Unexpected audio');
   const stream=canvas.captureStream(6);
   const track=stream.getVideoTracks()[0];
   window.fixtureTrack=track;
   const settings=track.getSettings.bind(track);
   track.getSettings=()=>({...settings(),displaySurface:'window'});
   return stream;
 };
 Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{value:share});
})();
""".replace('__WIDGET__',WIDGET)


class Offline:
    def status(self, **kwargs): return dict(available=False, connected=False, login_pending=False)
    def close(self): pass


def main():
    output=Path('test-results')
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, patch.object(server,'DATA',Path(folder)), patch.object(server,'CODEX',Offline()):
        sdk=Practice()
        http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler,live_source=sdk,remote_port=0)
        http.live.start()
        threading.Thread(target=http.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(channel='msedge',headless=True)
                desktop={'width':1440,'height':900}
                mobile={'width':390,'height':844}
                page=browser.new_page(viewport=desktop)
                page.set_default_timeout(13000)
                page.add_init_script(CAPTURE)
                errors=[]
                requests=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.on('request',lambda r:requests.append(r.url) if r.url.endswith('/api/spotter/fuel') else None)
                loc=lambda suffix:page.locator('#spotter-'+suffix)
                page.goto(f'http://127.0.0.1:{http.server_port}/spotter')
                expect(loc('timing-status')).to_have_text('Live timing')
                expect(loc('target')).to_contain_text('#10 · Team car')
                expect(loc('mode-manual')).to_be_checked()
                loc('manual-fuel').fill('20.1')
                loc('manual-burn').fill('2')
                loc('target-lap').fill('18')
                loc('submit-manual').click()
                expect(loc('fuel-source')).to_contain_text('Manual · ready')
                expect(loc('latest-pit')).to_have_text('19')
                expect(loc('pit-fuel')).to_contain_text(' L')
                for size in (desktop,mobile):
                    page.set_viewport_size(size)
                    assert page.evaluate("""() => {
                        const body=document.querySelector('.spotter-body');
                        return document.documentElement.scrollWidth<=innerWidth && body.scrollWidth<=body.clientWidth+1;
                    }""")
                    page.screenshot(path=output/f"spotter-manual-{size['width']}.png")
                page.set_viewport_size(desktop)
                page.reload()
                expect(loc('target-lap')).to_have_value('18')
                expect(loc('range')).to_have_text('—')
                loc('mode-hud').check()
                loc('auto-refresh').uncheck()

                def select_crop():
                    loc('share').click()
                    canvas=loc('capture-preview')
                    expect(canvas).to_be_visible()
                    canvas.scroll_into_view_if_needed()
                    box=canvas.bounding_box()
                    page.mouse.move(box['x']+1,box['y']+1)
                    page.mouse.down()
                    page.mouse.move(box['x']+box['width']-2,box['y']+box['height']-2,steps=6)
                    page.mouse.up()
                    loc('use-crop').click()

                select_crop()
                expect(loc('fuel-source')).to_contain_text('HUD · checking',timeout=11000)
                expect(loc('range')).to_have_text('—')
                expect(loc('remaining')).to_have_text('20.1')
                loc('refresh-fuel').click()
                expect(loc('capture-status')).to_contain_text('Identical crop')
                assert len(requests)==1,requests
                page.evaluate("paintFuel('19.9')")
                page.wait_for_timeout(380)  # two generated video frames
                loc('refresh-fuel').click()
                expect(loc('fuel-source')).to_contain_text('HUD · ready',timeout=11000)
                expect(loc('remaining')).to_have_text('19.9')
                expect(loc('burn-avg')).to_have_text('2.00 L/lap')
                expect(loc('burn-last')).to_have_text('2.10 L/lap')
                expect(loc('range')).not_to_have_text('—')
                for size in (desktop,mobile):
                    page.set_viewport_size(size)
                    page.screenshot(path=output/f"spotter-hud-{size['width']}.png")
                page.set_viewport_size(desktop)
                # A delayed OCR call must never replace a manual reading.
                page.evaluate("paintFuel('19.8')")
                page.wait_for_timeout(380)
                with page.expect_request('**/api/spotter/fuel'):
                    loc('refresh-fuel').click()
                loc('mode-manual').check()
                assert page.evaluate("fixtureTrack.readyState==='ended'")
                loc('manual-fuel').fill('13.5')
                loc('manual-burn').fill('2.2')
                loc('submit-manual').click()
                expect(loc('fuel-source')).to_contain_text('Manual · ready')
                expect(loc('remaining')).to_have_text('13.5')
                sdk.camera=1
                expect(loc('target')).to_contain_text('#11 · Camera car')
                expect(loc('target-lap')).to_have_value('')
                expect(loc('manual-fuel')).to_have_value('')
                expect(loc('capacity')).to_have_text('L')
                expect(loc('range')).to_have_text('—')
                loc('mode-hud').check()
                expect(loc('share')).to_be_disabled()
                sdk.camera=0
                expect(loc('share')).to_be_enabled()
                loc('share').click()
                expect(loc('capture-preview')).to_be_visible()
                page.click('[data-tab=live]')
                assert page.evaluate("fixtureTrack.readyState==='ended'")
                page.click('[data-tab=spotter]')
                expect(loc('range')).to_have_text('—')
                loc('share').click()
                expect(loc('capture-preview')).to_be_visible()
                sdk.paused=True
                expect(loc('timing-status')).to_have_text('Timing stale',timeout=7000)
                assert page.evaluate("fixtureTrack.readyState==='ended'")
                assert not errors,errors
                assert len(requests)==3,requests
                assert not sdk.calls,sdk.calls
                browser.close()
        finally:
            http.shutdown()
            http.server_close()
    print('Spotter passed manual and HUD, Windows OCR on a generated stream, duplicate frames, '
          'cancellation, car changes, capture shutdown and desktop/phone layouts.')


if __name__=='__main__':
    main()
