"""Tests for tools/harness/uilookup.py (the UI layout query, test-plan C7) and e2e.py's use of it.

    python -m unittest discover -s tools -p "test_*.py"

Standard library only; no client is run.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'harness'))

import e2e  # noqa: E402
import uilookup  # noqa: E402

ADDR = {'kernel': 0xBDADBC, 'login': 0xB040D4, 'client': 0xB03FF4,
        'vtables': {0x100: 'UIMeshBttnClass', 0x200: 'PDAInterface', 0x300: 'ComboboxTextGadget',
                    0x400: 'ChatPanelInterface', 0x500: 'UIBackGadget'}}

DUMP = ('window\t1280\t1024\tframe\t77\tcursor\t10\t20\tms\t81\n'
        'root\tkernel\t01000000\ttask\t02000000\t00B03FF4\tsource\tclient\tmanager\t03000000\n'
        # a mesh of the window's container: its W3D name
        'gadget\t0\t0\t0A000000\t00000100\t32800\t00000020\t0B000000\t00000200\t00000999\tTSI14A.OPTIONS_BUT\t'
        'UI_PDA_OPTIONS_0\tChange options.\t-\t40 156 908 196 948 172 924\t40 156 908 196 948\n'
        # no mesh name: the tooltip name
        'gadget\t1\t0\t0A000100\t00000300\t32832\t00000020\t0C000000\t00000400\t00000999\tFontSys\t'
        'UI_COMBO_BOX_Chat_0\tCustomize chat settings.\tChat\t39 244 28 340 44 292 36\t39 244 28 340 44\n'
        # the window's back, twice: '#2'; disabled; not under any point
        'gadget\t2\t1\t0A000200\t00000500\t5\t00000000\t0B000000\t00000200\t00000999\tTSI14A\t-\t-\t-\t0\t0\n'
        'gadget\t3\t1\t0A000300\t00000500\t6\t00000020\t0B000000\t00000200\t00000999\tTSI14A\t-\t-\t-\t-\t-\n'
        # a drop-down's row: its words
        'gadget\t4\t2\t0A000400\t00000300\t7\t00000020\t0C000000\t00000400\t00000999\tFontSys\t-\t-\t'
        'Get  Help\t5 580 84 724 100 652 92\t5 580 84 724 100\n')


class LookupTest(unittest.TestCase):

    def dump(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'gadgets_1.txt')
        open(p, 'w').write(DUMP)
        return uilookup.parse(p, ADDR)

    def test_parse_and_keys(self):
        d = self.dump()
        self.assertEqual((d['window'], d['source'], d['manager'], d['ms']), ((1280, 1024), 'client', 0x3000000, 81))
        keys = [g['key'] for g in d['gadgets']]
        self.assertEqual(keys, ['PDAInterface/TSI14A.OPTIONS_BUT', 'ChatPanelInterface/UI_COMBO_BOX_Chat_0',
                                'PDAInterface/TSI14A', 'PDAInterface/TSI14A#2', 'ChatPanelInterface/FontSys:Get_Help'])
        g = d['gadgets'][0]
        self.assertEqual((g['class'], g['front'], g['point'], g['enabled']),
                         ('UIMeshBttnClass', (156, 908, 196, 948), (172, 924), True))
        self.assertFalse(d['gadgets'][2]['enabled'])
        self.assertTrue(d['gadgets'][2]['probed'])
        self.assertIsNone(d['gadgets'][2]['front'])
        self.assertFalse(d['gadgets'][3]['probed'])

    def test_find_inside_front_at(self):
        d = self.dump()
        g = uilookup.find(d, 'pdainterface/tsi14a.options_but')
        self.assertEqual(g['index'], 0)
        self.assertTrue(uilookup.inside(g, 176, 933))
        self.assertFalse(uilookup.inside(g, 140, 946))
        self.assertEqual(uilookup.front_at(d, 267, 38)['key'], 'ChatPanelInterface/UI_COMBO_BOX_Chat_0')
        self.assertIsNone(uilookup.front_at(d, 640, 500))
        self.assertIsNone(uilookup.find(d, 'nothing'))

    def test_request_line(self):
        self.assertEqual(uilookup.request_line(ADDR, 'x_1', [0xA000000, 0x12AB], 4),
                         'gadgets x_1 bdadbc b040d4 b03ff4 a000000,12ab 4')
        self.assertEqual(uilookup.request_line(ADDR, 'y', 'all', 8), 'gadgets y bdadbc b040d4 b03ff4 all 8')

    def test_vtable_class(self):
        self.assertEqual(uilookup.vtable_class('??_7PDAInterface@@6B@'), 'PDAInterface')
        self.assertEqual(uilookup.vtable_class('??_7LoginInterface@@6BUnknownGadgetBase00Class@@@'), 'LoginInterface')

    def test_map_addresses(self):
        d = tempfile.mkdtemp()
        exe = os.path.join(d, 'client.exe')
        open(os.path.join(d, 'client.map'), 'w').write(
            ' 0002:000014a0       ??_7LoginTaskClass@@6B@    007ec4a0     app:tsk_login.obj\n'
            ' 0002:000032cc       ??_7ClientTaskClass@@6B@   007ee2cc     app:tsk_game.obj\n'
            ' 0003:0005c82c       ?Instance@KernelClass@@2PAV1@A 008a282c     app:kernel.obj\n'
            ' 0002:00001000       ??_7PDAInterface@@6B@      007ec000     app:ui_pda.obj\n')
        a = uilookup.addresses(exe)
        self.assertEqual((a['kernel'], a['login'], a['client']), (0x8A282C, 0x7EC4A0, 0x7EE2CC))
        self.assertEqual(a['vtables'][0x7EC000], 'PDAInterface')

    def test_64_bit_map_and_load_shift(self):
        """A 64-bit map has 16-digit addresses and its own symbol; the client is loaded elsewhere each time (ASLR)."""
        d = tempfile.mkdtemp()
        exe = os.path.join(d, 'enb_client_x64.exe')
        with open(os.path.join(d, 'enb_client_x64.map'), 'w') as f:
            f.write(' 0002:00005898       ??_7LoginTaskClass@@6B@    0000000140770898     app:tsk_login.cpp.obj\n'
                    ' 0002:0000a5d8       ??_7ClientTaskClass@@6B@   00000001407755d8     app:tsk_game.cpp.obj\n'
                    ' 0003:00047400       ?Instance@KernelClass@@2PEAV1@EA 0000000140bde400     app:kernel.cpp.obj\n'
                    ' 0002:00001000       ??_7PDAInterface@@6B@      000000014076c000     app:ui_pda.cpp.obj\n'
                    ' 0002:00002000       ??_7UIMeshBttnClass@@6B@   000000014076d000     app:ui_mesh.cpp.obj\n')
        a = uilookup.addresses(exe)
        self.assertEqual((a['kernel'], a['login'], a['client']), (0x140BDE400, 0x140770898, 0x1407755D8))
        base = 0x7FF6A1230000 - 0x140000000

        def key(source, task_vt, shift=base):
            p = os.path.join(d, 'gadgets_1.txt')
            with open(p, 'w') as f:
                f.write('window\t1280\t1024\tframe\t7\tcursor\t1\t2\tms\t3\n'
                        f'root\tkernel\t1F000000000\ttask\t1F000001000\t{task_vt:08X}\tsource\t{source}\tmanager\t0\n'
                        f'gadget\t0\t0\t1F000002000\t{0x14076D000 + shift:08X}\t32800\t00000020\t1F000003000\t'
                        f'{0x14076C000 + shift:08X}\t00000999\tTSI14A.OPTIONS_BUT\t-\t-\t-\t-\t-\n')
            g = uilookup.parse(p, a)['gadgets'][0]
            return g['key'], g['class']
        want = ('PDAInterface/TSI14A.OPTIONS_BUT', 'UIMeshBttnClass')
        self.assertEqual(key('client', 0x1407755D8 + base), want)
        self.assertEqual(key('login', 0x140770898 + base), want)
        self.assertEqual(key('client', 0x1407755D8, 0), want)           # loaded where the map says
        # no task, or a table that is not the task's: no shift, so no name is guessed
        for source, task_vt in (('none', 0), ('client', 0x1407755D8 + base + 8)):
            self.assertEqual(key(source, task_vt)[1], f'{0x14076D000 + base:08X}')
        # off by the distance of two tables: without the 64 KB check another class's name would come out
        self.assertEqual(key('client', 0x1407755D8 + base + 0x1000)[1], f'{0x14076D000 + base:08X}')
        self.assertEqual(uilookup.load_shift(a, 'client', 0x1407755D8 + base + 0x1000), 0)
        self.assertEqual(uilookup.load_shift(a, 'client', 0x1407755D8 + base), base)
        self.assertEqual(uilookup.request_line(a, 'z', [0x1F000002000]),
                         'gadgets z 140bde400 140770898 1407755d8 1f000002000 4')

    def test_report(self):
        d = self.dump()
        lines = e2e.gadget_report(d, 8, {'hud.options': (176, 933), 'chat.tab.chat': (267, 38), 'far': (5, 5),
                                         'hud.navmap': (140, 946)},
                                  {'hud.options': 'PDAInterface/TSI14A.OPTIONS_BUT',
                                   'hud.navmap': 'PDAInterface/TSI14A.OPTIONS_BUT'})
        self.assertIn('hud.options @PDAInterface/TSI14A.OPTIONS_BUT: ok: PDAInterface/TSI14A.OPTIONS_BUT '
                      '[UIMeshBttnClass] (156,908)-(196,948) at 172,924', lines)
        self.assertTrue(any(x.startswith('hud.navmap @PDAInterface/TSI14A.OPTIONS_BUT: MISMATCH') for x in lines))
        self.assertIn('chat.tab.chat (267,38): no key; the gadget there: @ChatPanelInterface/UI_COMBO_BOX_Chat_0', lines)
        self.assertFalse(any(x.startswith('far') for x in lines))


class E2EGadgetSyntaxTest(unittest.TestCase):

    def test_gadgets_file_keys(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'g.txt')
        open(p, 'w').write("a.b 1 2 @Win/C.MESH  # evidence\nc.d 3 4\n")
        keys = {}
        self.assertEqual(e2e.load_gadgets(p, keys), {'a.b': (1, 2), 'c.d': (3, 4)})
        self.assertEqual(keys, {'a.b': 'Win/C.MESH'})
        open(p, 'w').write("a.b 1 2 Win\n")
        with self.assertRaises(e2e.ScenarioError):
            e2e.load_gadgets(p)

    def test_click_by_key_and_check_step(self):
        sc = e2e.parse('click gadget @PDAInterface/TSI14A.OPTIONS_BUT\ngadgets\ngadgets 4\n', 't', {})
        st = sc['steps']
        self.assertEqual((st[0]['x'], st[0]['y'], st[0]['gadget']), (None, None, '@PDAInterface/TSI14A.OPTIONS_BUT'))
        self.assertEqual((st[1]['op'], st[1]['step'], st[2]['step']), ('gadgets', 8, 4))
        for bad in ('gadgets 0\n', 'gadgets 1 2\n', 'click gadget @\n'):
            with self.assertRaises(e2e.ScenarioError):
                e2e.parse(bad, 't', {})


class DisabledClickTest(unittest.TestCase):
    """A click on a gadget the client still has disabled is lost: on the real clock it waits for it."""

    def click(self, answers, sched=None, alive=True, by_key=False):
        """The step's point, the lines noted, how often the client was asked and what the result says, with ANSWERS for each
        lookup in turn: enabled or not, 'gone', 'covered', 'no answer' or an exception; the last one stays."""
        s = e2e.Session.__new__(e2e.Session)
        s.sched, s.gadget_waits, asked, lines, clock = sched, [], [], [], [0.0]

        def locate(key):
            is_ = answers[min(len(asked), len(answers) - 1)]
            asked.append(key)
            if isinstance(is_, Exception):
                raise is_
            g = {'key': key, 'class': 'B', 'enabled': is_ is True, 'front': None if is_ == 'covered' else (10, 10, 20, 20),
                 'point': (15, 15)}
            return None if is_ in ('gone', 'no answer') else g, None if is_ == 'no answer' else {'gadgets': [], 'source': 'login'}

        def sleep(t):
            clock[0] += t
        step = {'gadget': '@W/N', 'line': 1} if by_key else {'gadget': 'n', 'x': 12, 'y': 12, 'line': 1}
        with mock.patch.object(s, '_ui', lambda: mock.Mock(locate=locate), create=True), \
                mock.patch.object(s, 'alive', lambda: alive), mock.patch.dict(e2e.GADGET_KEYS, {'n': 'W/N'}), \
                mock.patch.object(e2e, 'time', mock.Mock(time=lambda: clock[0], sleep=sleep)):
            st, fail = s._gadget_point(step, lines.append)
        self.assertIsNone(fail)
        return (st['x'], st['y']), lines, len(asked), s.gadget_waits

    def test_waits_until_it_is_enabled(self):
        point, lines, asked, waits = self.click([False, False, True])
        self.assertEqual((point, asked, waits), ((12, 12), 3, [['n', 0.2, 'enabled']]))
        self.assertIn('was disabled; enabled after 0.2 s', lines[0])
        self.assertNotIn('disabled', lines[-1])

    def test_an_enabled_one_is_clicked_at_once(self):
        self.assertEqual(self.click([True])[2:], (1, []))

    def test_one_that_stays_disabled_is_clicked_all_the_same(self):
        point, lines, asked, waits = self.click([False])
        self.assertEqual((point, waits[0][2]), ((12, 12), 'still disabled'))
        self.assertLess(asked, 60)
        self.assertIn('clicked all the same', lines[0])

    def test_what_else_ends_the_wait_is_named_and_still_clicks(self):
        for last, how in (('gone', 'gone'), ('covered', 'covered'), ('no answer', 'no answer from the proxy'),
                          (PermissionError('held'), 'lookup failed (PermissionError: held)')):
            for by_key in (False, True):
                with self.subTest(how, by_key=by_key):
                    point, _, asked, waits = self.click([False, last], by_key=by_key)
                    self.assertEqual((point, asked), ((15, 15) if by_key else (12, 12), 2))
                    self.assertEqual(waits[0][2], how)
        _, _, asked, waits = self.click([False], alive=False)
        self.assertEqual((asked, waits), (1, [['n', 0.0, 'the client or the server ended']]))

    def test_scheduled_frames_never_wait(self):
        point, lines, asked, waits = self.click([False, True], sched=object())
        self.assertEqual((point, asked, waits), ((12, 12), 1, []))
        self.assertIn('disabled', lines[0])

    def test_the_summary_line_says_it(self):
        res = {'name': 's', 'passed': True, 'failure': None, 'expected_fail': None, 'gen': [], 'gen_own': [], 'human_dropped': 0}
        self.assertNotIn('disabled', e2e.summary_line(res))
        self.assertIn('disabled gadget: n 0.4 s (enabled)', e2e.summary_line(dict(res, gadget_waits=[['n', 0.4, 'enabled']])))


if __name__ == '__main__':
    unittest.main()
