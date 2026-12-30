"""Readable companion to the local development inventory."""
from collections import Counter
from html import escape


def safe(value):
    text = ' '.join(str(value).split())
    for char in r'\|`*_[]()#!~':
        text = text.replace(char, '\\' + char)
    return escape(text)


def seconds(value):
    return '—' if value is None else f'{value:+.4f}'


def lap_label(lap):
    return f"S{lap['session']} L{lap['number']} (#{lap['id']})"


def markdown(report):
    records = {r['recording_sha256']: r for r in report['records']}
    names = {key: f"R{i} {safe(r['setup_label'])}" for i, (key, r) in enumerate(records.items(), 1)}
    laps = {key: {l['id']: l for l in r['laps']} for key, r in records.items()}
    lines = ['# Stint · Setup comparisons', '',
             f"Development only · {len(records)} recordings · {sum(map(len, laps.values()))} eligible laps · "
             f"{report['duplicate_inputs']} duplicate inputs ignored.", '',
             'Original recordings in UTC order. Worksheet exclusions are separate. '
             'Session groups identify shared events. Unknown groups cannot establish independence.', '',
             '| Run | Recorded UTC | Build | Candidate signature | Session group | Eligible | Omitted |',
             '| --- | --- | --- | --- | --- | ---: | ---: |']
    for key, r in records.items():
        signature = r['setup']['candidate_sha256'] or 'unavailable'
        lines.append(f"| {names[key]} | {r['recorded_at'][:19]} | {safe(r['build'])} | "
                     f"{signature[:12]} | {(r['session_group'] or 'unknown')[:12]} | "
                     f"{len(r['laps'])} | {len(r['omitted'])} |")

    lines.extend(['', '## Cross-event repeatability', '',
                  'Only known events with eligible laps count toward coverage. Repeated settings use exact '
                  'candidate signatures within one car, layout, build and analysis. A/B results give each '
                  'event one vote. Same-setting drift uses a shared reference.', ''])
    if not report.get('repeatability'):
        lines.append('No setup signature with eligible laps repeats across two known events.')
    for study in report.get('repeatability', []):
        b, a = study['baseline'][:12], study['current'][:12]
        title = f'{b} → {a}' if study['mode'] == 'contrast' else f'{a} · drift from first event'
        lines.extend(['', '### ' + title, ''])
        for event in study['events']:
            refs = ', '.join(names[r] for r in event['baseline'] + event['current'])
            change = event['reason'] or seconds(event['median_s']) + ' s'
            lines.append(f"- {event['group'][:10]} ({refs}) · {len(event['pairs'])} pairs · {change}")
        s = study['summary']
        if s:
            bounds = ' to '.join(seconds(v) for v in s['drop_event_s'])
            lines.append(f"- Event median {seconds(s['median_s'])} s · {s['faster']} of {study['used']} quicker "
                         f"· drop one event {bounds} s")
        elif study['mode'] == 'contrast':
            lines.append('- Inconclusive. Fewer than two events with matched pairs.')
    lines.extend(['', '## Setup history', '',
                  'Ordered within each car, layout and build. These are observations, not a revision tree. '
                  'Odometer resets can also reflect a tow or a reset. A pit exit starts a new running period.', ''])
    for event in report['setup_history']:
        key = event['recording']
        context = records[key]['context']
        lines.extend([f"### {names[key]}", ''])
        if event['same_name_different_values']:
            lines.append('- Same name, different candidate settings.')
        if event['seen_before']:
            lines.append(f"- Candidate settings previously recorded in {names[event['seen_before']]}.")
        if event['changes'] is not None:
            changes = [c for c in event['changes'] if c['group'] == 'candidates']
            lines.append(f"- {len(changes)} candidate changes since {names[event['previous']]}.")
            for c in changes:
                lines.append(f"  - {safe(c['setting'])} · {safe(c['baseline'])} → {safe(c['current'])}")
        periods = context['running_periods']
        lines.append(f"- Observed running periods · {len(periods) if periods is not None else 'unknown'}")
        patterns = Counter(lap['tire_installation']['status'] for lap in context.get('laps', {}).values()
                           if 'tire_installation' in lap)
        if patterns:
            lines.append('- Tire changes at lap start · ' + ', '.join(
                f'{safe(status)} ({count})' for status, count in sorted(patterns.items())))
        histories = [w for lap in context.get('laps', {}).values()
                     for w in lap.get('wheel_history', {}).values()]
        thermal = [w['thermal'] for w in histories if 'thermal' in w]
        if thermal:
            complete = sum(t['reheat_c'] is not None for t in thermal)
            lines.append(f"- Prior tread history · {len(thermal)} of {len(histories)} wheel histories. "
                         f"{complete} include a reading after the largest drop. "
                         "Repeated lap starts can share one event. Heat cycles remain unknown.")
        for field in ('extended', 'sustained'):
            events = [w[field] for w in histories if w.get(field)]
            if events:
                with_drop = sum(e['drops'] > 0 for e in events)
                with_rise = sum(e['rises'] > 0 for e in events)
                lines.append(f"- Sustained surface change · {events[0]['change_c']:g} °C for "
                             f"{events[0]['hold_s']:g} s per level. Of {len(events)} eligible histories, "
                             f"{with_drop} have a drop and {with_rise} have a subsequent rise.")
        for stop in context.get('service_stops', []):
            lines.append(f"- Stall at sample {stop['sample_start']} · {stop['duration_s']:.1f} s")
            for wheel, row in stop['wheels'].items():
                values = [f"{row[k][0]:.1f} → {row[k][1]:.1f} {unit}"
                          for k, unit in [('pressure_kpa', 'kPa'), ('surface_c', '°C')] if k in row]
                requested = safe(row.get('requested', 'Unknown'))
                lines.append(f"  - {wheel} · requested {requested} · " + ' · '.join([safe(row['evidence']), *values]))
            for point in stop.get('after_exit', []):
                temps = [f"{w} {v:.1f}" for w, v in point['surface_c'].items()]
                lines.append(f"  - Pit exit +{point['elapsed_s']:.2f} s · sample {point['sample']} · "
                             + (', '.join(temps)+' °C' if temps else 'Tread readings unavailable'))
        for reset in context['resets']:
            location = {True: 'in stall', False: 'outside stall', None: 'stall unknown'}[reset['in_stall']]
            lines.append(f"- {reset['wheel']} odometer · {reset['before_m']:g} → {reset['after_m']:g} m "
                         f"at sample {reset['sample']} ({location})")
        lines.append('')
    lines.extend(['', '## Overlap', '',
                  'Only recordings with the same car, track, layout and build are listed. '
                  'Negative seconds mean the later run was quicker. MAD is the median absolute deviation '
                  'of paired time differences. The range drops one pair at a time. '
                  'Tire age, traffic, wind, rubber, cockpit settings and driver adaptation remain uncontrolled. '
                  'No comparison establishes a setup effect.', ''])
    if report['comparisons']:
        rules = report['comparisons'][0]['rules']
        lines.extend([f"Pair each lap once per comparison within {rules['fuel_l']:g} L of starting fuel "
                      f"and {rules['track_c']:g} °C of median track temperature, with the same known "
                      "median wetness category. Maximize pair count, then minimize the total gap "
                      "relative to those limits. Pace does not enter selection.", '',
                      '| Baseline → current | Pairs | Quicker | Median (s) | MAD (s) | Drop one (s) | Session |',
                      '| --- | ---: | ---: | ---: | ---: | --- | --- |'])
    else:
        lines.append('No recordings share all four identifiers.')
    details = []
    for c in report['comparisons']:
        b, a = c['baseline'], c['current']
        title = f'{names[b]} → {names[a]}'
        span = ' to '.join(map(seconds, c['leave_one_out_s'] or [])) or '—'
        mad = '—' if c['mad_s'] is None else f"{c['mad_s']:.4f}"
        lines.append(f"| {title} | {len(c['pairs'])} | {c['faster']} | {seconds(c['median_s'])} | "
                     f"{mad} | {span} | {c['session_relation']} |")
        details.extend(['', f'### {title}', ''])
        if c['reason']:
            details.append('Inconclusive. ' + safe(c['reason']))
        for change in c['changes']:
            if change['group'] != 'readouts':
                details.append(f"- {change['group']} · {safe(change['setting'])} · "
                               f"{safe(change['baseline'])} → {safe(change['current'])}")
        if c['pairs']:
            details.extend(['', '| Baseline | Current | Start L | Track °C | Wetness | Times (s) | Δ (s) |',
                            '| --- | --- | --- | --- | ---: | --- | ---: |'])
            for pair in c['pairs']:
                x, y = laps[b][pair['baseline']], laps[a][pair['current']]
                details.append(f"| {lap_label(x)} | {lap_label(y)} | "
                               f"{x['fuel_start_l']:.2f} → {y['fuel_start_l']:.2f} | "
                               f"{x['TrackTemp']:.2f} → {y['TrackTemp']:.2f} | {x['TrackWetness']:g} | "
                               f"{x['duration']:.4f} → {y['duration']:.4f} | {seconds(pair['delta_s'])} |")
            details.extend(['', 'Optional checks on these same pairs, with no rematching.', ''])
            for key, label in [('tires', 'Wheel distances and compound'), ('controls', 'Stable cockpit settings'),
                               ('traffic', 'Complete traffic coverage without a nearby car')]:
                kept = [pair for pair, reasons in zip(c['pairs'], c['checks']) if key not in reasons]
                details.append(f"- {label} · {len(kept)} of {len(c['pairs'])}")
            if all('tire_installation' in records[key]['context'].get('laps', {}).get(str(pair[side]), {})
                   for key, side in [(a, 'current'), (b, 'baseline')] for pair in c['pairs']):
                count = sum('installation' not in checks for checks in c['checks'])
                details.append(f"- Matching observed tire changes, distances and compound · {count} of {len(c['pairs'])}")
            for pair, reasons in zip(c['pairs'], c['checks']):
                if reasons:
                    details.append(f"- {lap_label(laps[b][pair['baseline']])} → {lap_label(laps[a][pair['current']])}"
                                   f" · {', '.join(reasons.values())}")
        groups = {}
        for row in c['unmatched']:
            key = c[row['side']]
            groups.setdefault((key, row['reason']), []).append(lap_label(laps[key][row['id']]))
        details.append('')
        for (key, reason), labels in groups.items():
            details.append(f"- {names[key]} · {reason} · {', '.join(labels)}")
    lines.extend(details)
    lines.extend(['', '## Source exclusions', '',
                  'The companion JSON includes sample ranges, control events, readouts and full checksums.'])
    for key, r in records.items():
        lines.extend(['', f'### {names[key]}', '', f'`{key}`', ''])
        for lap in r['omitted']:
            reasons = (['Manual exclusion'] if lap['manual'] else []) + lap['reasons']
            lines.append(f"- {lap_label(lap)} · {safe(', '.join(reasons) or 'Ineligible')}")
        if not r['omitted']:
            lines.append('No excluded laps.')
    return '\n'.join(lines) + '\n'
