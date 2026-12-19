"""The agent policy in step (CI: unit-tests.yml): CLAUDE.md imports AGENTS.md, and every canonical skill in
.agents/skills has an identical copy in .claude/skills (tools/agents.py). AGENTS.md links the runner card."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agents  # noqa: E402


class AgentPolicy(unittest.TestCase):
    def test_in_step(self):
        self.assertEqual(agents.problems(), [])

    def test_agents_md_links_the_runner_card(self):
        with open(os.path.join(agents.ROOT, 'AGENTS.md'), encoding='utf-8') as f:
            self.assertIn('docs/runner.md', f.read())
        self.assertTrue(os.path.isfile(os.path.join(agents.ROOT, 'docs', 'runner.md')))


if __name__ == '__main__':
    unittest.main()
