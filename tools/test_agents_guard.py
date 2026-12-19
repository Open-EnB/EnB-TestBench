"""agents_guard: the runner card's rule 1 (no polling, no hand-detached client runs) and its Claude Code hook."""
import io
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agents_guard  # noqa: E402

RUN = 'python tools/harness/detrun.py starmap --det --retail 0 --ours 3 --out .work/gate/x > .work/gate/x.txt 2>&1'


class Refusal(unittest.TestCase):
    def test_polling_is_refused(self):
        for cmd in ('sleep 240; tail -4 .work/p7.out', 'Start-Sleep -Seconds 60', 'Start-Sleep 45',
                    'timeout /t 120', 'while true; do tail -1 x.txt; sleep 5; done',
                    'for i in 1 2 3; do sleep 2; done', 'sleep 5m', 'sleep 1h; tail x', 'sleep 0.5d'):
            self.assertIsNotNone(agents_guard.refusal(cmd), cmd)

    def test_a_hand_detached_client_run_is_refused(self):
        for cmd in (RUN + ' &', 'nohup ' + RUN, 'nohup sh -c "' + RUN + '" &',
                    'Start-Process python -ArgumentList "tools/harness/e2e.py run starmap"',
                    'start /b python tools/harness/baseline.py capture --set default',
                    RUN + ' & echo $!', RUN + ' & disown', RUN + ' &\nwait'):
            self.assertIsNotNone(agents_guard.refusal(cmd), cmd)

    def test_ordinary_commands_pass(self):
        for cmd in (RUN, RUN + ' && tail -3 .work/gate/x.txt', 'sleep 2', 'git status && git log -1',
                    'python -m unittest discover -s tools -p "test_*.py"',
                    'python tools/harness/baseline.py verify --exact --run .work/gate/x/ours-1 2>&1 | tail -1',
                    'gh pr list &', 'python tools/harness/e2e.py list', 'sleep 10s',
                    RUN.replace('2>&1', '&> .work/gate/x.txt'), RUN + ' |& tail -1',
                    '& "C:/Python/python.exe" tools/harness/e2e.py list',
                    '$x = 1; & python tools/harness/detrun.py --help'):
            self.assertIsNone(agents_guard.refusal(cmd), cmd)


class Hook(unittest.TestCase):
    def run_hook(self, cmd):
        event = json.dumps({'tool_name': 'Bash', 'tool_input': {'command': cmd}})
        with mock.patch('sys.stdin', io.StringIO(event)), mock.patch('sys.stderr', io.StringIO()) as err:
            return agents_guard.main(['agents_guard.py']), err.getvalue()

    def test_exit_2_with_the_reason_refuses(self):
        rc, err = self.run_hook('sleep 300')
        self.assertEqual(rc, 2)
        self.assertIn('docs/runner.md rule 1', err)

    def test_exit_0_lets_it_run(self):
        self.assertEqual(self.run_hook('git status'), (0, ''))

    def test_not_an_event_is_let_through(self):
        with mock.patch('sys.stdin', io.StringIO('not json')):
            self.assertEqual(agents_guard.main(['agents_guard.py']), 0)

    def test_settings_wire_the_hook(self):
        with open(os.path.join(os.path.dirname(HERE), '.claude', 'settings.json'), encoding='utf-8') as f:
            pre = json.load(f)['hooks']['PreToolUse']
        entry = [e for e in pre if e['matcher'] == 'Bash|PowerShell'][0]['hooks'][0]
        self.assertIn('tools/agents_guard.py', entry['command'])


if __name__ == '__main__':
    unittest.main()
