"""Race decisions and history in a real browser against an isolated SDK feed."""
from __future__ import annotations

import json
import math
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import expect, sync_playwright

import server
from test_remote import FakeSDK, ENGINEER


class RaceSource(FakeSDK):
    progress = 13.65

    def read(self):
        t = self.sequence * .05
        p = self.progress
        f = self.frame(t)
        # Distinct test cars, deterministic control traces and a constant fuel slope.
        v = f['values']
        v.update(LapCompleted=int(p), LapDistPct=p%1, Lap=int(p)+1, FuelLevel=30-2*p,
                 Speed=44+15*math.sin(t*.9), Throttle=max(0, math.sin(t*.9)),
                 Brake=max(0, -math.sin(t*.9))*.8, SteeringWheelAngle=math.sin(t*1.1),
                 Gear=4, RPM=5450, dcBrakeBias=51.5, OilTemp=101, WaterTemp=83,
                 SessionLapsTotal=30, SessionTime=820+t, SessionTimeRemain=604800,
                 CarIdxLapCompleted=[int(p),13,13], CarIdxLapDistPct=[p%1,.52,.25],
                 CarIdxEstTime=[p%1*60,31.2,15], CarIdxLastLapTime=[60.42,61.1,52.02],
                 CarIdxBestLapTime=[59.92,60.5,51.12])
        return f


def main():
    class Offline:
        def status(self, **kwargs): return {'available': False, 'connected': False, 'login_pending': False}
        def close(self): pass

    output = Path('test-results')
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, patch.object(server, 'DATA', Path(folder)), patch.object(server, 'CODEX', Offline()):
        sdk = RaceSource()
        http = server.ThreadingHTTPServer(('127.0.0.1',0), server.Handler, live_source=sdk, remote_port=0)
        live = http.live
        live.ingest(sdk.read())
        sid = live.record['id']
        live.pit.authorize(True, ENGINEER)
        live.update_plan(dict(pace_seconds=60, burn_litres=2, pit_loss_seconds=20, refuel_lps=2,
                              race_laps=30, active_scenario='auto-long'), sid, 0)
        with (live.root/(sid+'.jsonl')).open('a', encoding='utf8') as journal:
            for i in range(2003):
                journal.write(json.dumps(dict(kind='car_lap', number=22, session_time=i, lap=i+1, time=60))+'\n')
        # A partial write and a malformed checkpoint must not hide the good events.
        with (live.root/(sid+'.jsonl')).open('ab') as journal:
            journal.write(b'null\n{"kind":"alert","message":"bad \xe2\x80\n')
        broken = 'a'*32
        (live.root/(broken+'.json')).write_text('null',encoding='utf8')
        live.start()
        threading.Thread(target=http.serve_forever, daemon=True).start()
        errors = []
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel='msedge', headless=True)
                page = browser.new_page(viewport={'width': 1440,'height':900})
                page.on('pageerror', lambda exc: errors.append(str(exc)))
                page.goto(f'http://127.0.0.1:{http.server_port}')
                loc = page.locator
                expect(loc('#live-decision')).to_contain_text('Pit this lap')
                expect(loc('#live-decision')).to_contain_text('Add 32 L')
                for width, height in ((1440,900), (390,844)):
                    page.set_viewport_size({'width':width, 'height':height})
                    expect(loc('#live-review-strategy')).to_be_visible()
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                    page.screenshot(path=str(output/f'decision-{width}.png'))
                page.set_viewport_size({'width':1366,'height':768})
                loc('#live-pit-load').click()
                expect(loc('#live-pit-fuel')).to_have_value('32')
                expect(loc('#live-pit-apply')).to_be_enabled()
                live.update_plan({**live.plan, 'pit_loss_seconds':21}, sid, 1)
                expect(loc('#live-pit-apply')).to_be_disabled()
                expect(loc('#live-pit-draft-note')).to_contain_text('stale')
                loc('#live-pit-load').click()
                loc('#live-pit-fuel').fill('31')
                expect(loc('#live-pit-apply')).to_be_disabled()
                expect(loc('#live-pit-manual')).to_be_visible()
                loc('#live-pit-manual').click()
                expect(loc('#live-pit-apply')).to_be_enabled()
                loc('#live-pit-sync').click()
                sdk.progress = 14.02
                expect(loc('#live-decision')).to_contain_text('stop missed')
                expect(loc('#live-pit-load')).to_be_disabled()
                loc('#live-review-strategy').click()
                expect(loc('#live-committed-stops')).to_contain_text('missed')
                page.screenshot(path=str(output/'decision-review.png'))
                loc('#live-review-cancelled').click()
                expect(loc('#live-committed-stops')).to_contain_text('cancelled')
                loc('#live-release').click()
                expect(loc('#live-committed-stops')).to_be_hidden()
                assert not sdk.calls and not sdk.macros
                loc('#live-view-history').click()
                loc('#live-history-kind').select_option('car_lap')
                expect(loc('.live-journal-entry').first).to_contain_text('lap 2003 ')
                for earliest in (1004, 504, 4, 1):
                    loc('#live-history-older').click()
                    expect(loc('.live-journal-entry').last).to_contain_text(f'lap {earliest} ')
                expect(loc('.live-journal-entry')).to_have_count(1500)
                expect(loc('#live-history-incomplete')).to_contain_text('2 unreadable entries')
                expect(loc('#live-history-older')).to_be_hidden()
                loc('#live-history-newest').click()
                expect(loc('.live-journal-entry').first).to_contain_text('lap 2003 ')
                for width, height in ((1440,900), (390,844)):
                    page.set_viewport_size({'width':width,'height':height})
                    expect(loc('#live-history-incomplete')).to_be_visible()
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                    page.screenshot(path=str(output/f'journal-recovery-{width}.png'))
                loc('#live-history-select').select_option(broken)
                expect(loc('#live-history-content')).to_contain_text('checkpoint is unreadable')
                expect(loc('.live-journal-entry')).to_have_count(0)
                loc('#live-history-select').select_option(sid)
                expect(loc('.live-journal-entry').first).to_contain_text('lap 2003 ')
                assert not errors, errors
                browser.close()
        finally:
            http.shutdown()
            http.server_close()
    print('Decision UI passed. Desktop and phone, stale and manual drafts, missed stop, release, 2,003 field laps.')


if __name__ == '__main__': main()
