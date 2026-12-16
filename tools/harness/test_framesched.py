"""framesched.py and e2e's 'at' / 'after' steps, without a client."""
import os
import tempfile

import clientrun
import e2e
import framesched


def check(name, got, want):
    if got != want:
        raise SystemExit(f'FAIL {name}: {got!r}, expected {want!r}')


def main():
    check('wanted off', framesched.wanted({}), False)
    check('wanted census', framesched.wanted({'D3D8SHOT_CLOCK': 'census'}), False)
    check('wanted virtual', framesched.wanted({'D3D8SHOT_CLOCK': 'virtual'}), True)
    check('forced off', framesched.wanted({'D3D8SHOT_CLOCK': 'virtual', 'ENB_E2E_FRAMES': '0'}), False)

    # wait-since by the virtual clock (a detnet_gate.txt row: frame 19660 presented, the clock at 332566 ms, its
    # Present at 332566.667; play1, 2026-12-16): 52 s after t=332566 is frame 22780 (384566.667 ms)
    check('since: 52 s', framesched.frame_at_ms(19660, 332566, 332566 + 52000), 22780)
    check('since: a row mid-frame', framesched.frame_at_ms(20532, 347100, 332566 + 52000), 22780)
    check('since: on a boundary', framesched.frame_at_ms(10, 1000, 2000), 70)
    check('since: already past', framesched.frame_at_ms(500, 9000, 100), 501)

    with tempfile.TemporaryDirectory() as out:
        s = framesched.Schedule(out, {})
        s.waited(100)
        check('after a wait', s.due(), 160)
        last = s.input(0x1234, clientrun.plan_step('click', '10 20', True), s.due())
        check('a click: move, 3 frames, down, 3 frames, up', last, 166)
        check('the next step with no wait between', s.due(), 169)
        s.waited(300)
        s.exact = True
        check('wait-since: the anchor itself', s.due(), 300)
        s.shot('a', 360)
        with open(s.queue) as f:
            lines = f.read().split('\n')
        check('queue', [l.split()[:2] for l in lines if l], [['m', '160'], ['m', '163'], ['m', '166'], ['s', '360']])
        check('the tag and point', lines[1].split()[4:], ['50430001', '14000a'])

        s.end, s.anchor = 100, 0
        check('quiet: no lines', s.quiet_frame([], 30), 130)
        check('quiet: lines then a gap', s.quiet_frame([101, 110, 139, 170], 30), 169)
        check('quiet: no gap before the last', s.quiet_frame([101, 129, 150, 179], 30), 209)
        check('quiet: the order of the stamps does not matter', s.quiet_frame([139, 101, 170, 110], 30), 169)
        s.anchor = 500
        check('quiet: never before the anchor', s.quiet_frame([101], 30), 500)
        check('quiet: a line just before the anchor', s.quiet_frame([490], 30), 520)
        del s.map

    sc = e2e.parse('at 500 click 1,2\nafter 30 shot x\nafter 5 proxy "a b" key tab\nwait-quiet proxy 1\n')
    check('at', sc['steps'][0]['frame'], {'kind': 'at', 'n': 500})
    check('after', sc['steps'][1]['frame'], {'kind': 'after', 'n': 30})
    check('after a line', (sc['steps'][2]['frame']['source'], sc['steps'][2]['frame']['pattern'].pattern,
                           sc['steps'][2]['op']), ('proxy', 'a b', 'key'))
    for bad in ('at x click 1,2', 'at 5 wait-quiet proxy 1', 'after 5'):
        try:
            e2e.parse(bad + '\n')
        except e2e.ScenarioError:
            continue
        raise SystemExit(f'FAIL: {bad!r} parsed')
    print('framesched: ok')


if __name__ == '__main__':
    main()
