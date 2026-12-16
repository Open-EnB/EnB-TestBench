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

        import struct
        word = lambda m, i: struct.unpack('<i', m[4 * i:4 * i + 4])[0]       # noqa: E731
        check('the hold starts at OFFSET', (s.holding, word(s.map, 1)), (True, 60))
        s.polled(100)
        check('a poll raises it', word(s.map, 1), 160)
        s.polled(50)
        check('never lowered', word(s.map, 1), 160)
        s.release()
        check('released at the end', word(s.map, 1), 0)
        # Events calls polled one poll behind, with the frame read when the poll before began
        frames, seen = iter([10, 40, 90]), []
        ev = e2e.Events({}, frame=lambda: next(frames), polled=seen.append)
        ev.poll()
        ev.poll()
        ev.poll()
        check('one poll behind', seen, [10, 40])
        del s.map
        q = framesched.Schedule(out, {'ENB_E2E_HOLD': '0'})
        check('hold off', (q.holding, word(q.map, 1)), (False, 0))
        del q.map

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
