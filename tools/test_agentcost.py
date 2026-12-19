"""agentcost: totals and flags from a synthetic Claude Code transcript."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agentcost  # noqa: E402


def msg(mid, read, tools=()):
    return {'type': 'assistant', 'timestamp': '2026-12-18T10:00:00Z',
            'message': {'id': mid, 'model': 'claude-x', 'usage': {'cache_read_input_tokens': read,
                                                                  'cache_creation_input_tokens': 10,
                                                                  'input_tokens': 1, 'output_tokens': 5},
                        'content': [{'type': 'tool_use', 'name': n, 'input': i} for n, i in tools]}}


class AgentCost(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, 'C--x-EnB-TestBench-wt'))

    def write(self, name, records):
        with open(os.path.join(self.root, 'C--x-EnB-TestBench-wt', name), 'w', encoding='utf-8') as f:
            f.write('\n'.join(json.dumps(r) for r in records))

    def test_totals_dedupe_and_flags(self):
        nap = 'sle' + 'ep 240; tail -3 x'
        self.write('a.jsonl', [{'type': 'user', 'message': {'content': 'brief from thread coord-7'}},
                               msg('m1', 250_000, [('Bash', {'command': nap})]),
                               msg('m1', 250_000),                       # the same message's second block
                               msg('m2', 1000, [('Read', {'file_path': 'C:/x/shot.png'})])])
        self.write('b.jsonl', [msg('n1', 5000, [('Bash', {'command': 'git status'})])])
        rows = agentcost.collect(self.root)
        a, b = rows
        self.assertEqual((a['calls'], a['cache_read'], a['sleeps'], a['image_reads'], a['flag']),
                         (2, 251_000, 1, 1, True))
        self.assertEqual(a['max_context'], 250_011)
        self.assertFalse(b['flag'])
        self.assertEqual([r['session'] for r in agentcost.collect(self.root, match='coord-7')], ['a.jsonl'[:8]])
        self.assertEqual(agentcost.collect(self.root, since='2026-12-19'), [])


if __name__ == '__main__':
    unittest.main()
