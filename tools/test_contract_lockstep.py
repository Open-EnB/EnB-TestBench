"""The contract's version, its tag and the test plan in step (CI: unit-tests.yml).

1. docs/client-contract.md's first bold line ('**Version X.Y (...') names the version tools/harness/builds.py
   implements: CONTRACT_VERSION == X.Y and CONTRACT_TAG == 'contract-vX.Y'.
2. docs/test-plan.md section 9's G0 row names that version (`client-contract.md` X.Y, `contract-vX.Y`).
3. If tag contract-vX.Y exists, the document is the tagged one (builds.contract()'s document_matches_tag): an edit
   after the tag needs a new version. If it does not exist, X.Y must be exactly one minor or one major step above the
   latest contract-v* tag (X.(Y+1) or (X+1).0): a PR that bumps the version (the tag is made at merge). No
   contract-v* tags at all (a shallow clone): that part is skipped locally, and fails in CI (GITHUB_ACTIONS).
"""
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, 'harness'))
import builds  # noqa: E402

DOC = os.path.join(ROOT, 'docs', 'client-contract.md')
PLAN = os.path.join(ROOT, 'docs', 'test-plan.md')
VERSION = re.compile(r'^\*\*Version (\d+)\.(\d+) \(')


def git(*args):
    r = subprocess.run(['git', '-C', ROOT] + list(args), capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def doc_version():
    """The version in the contract's first bold line, as (major, minor)."""
    with open(DOC, encoding='utf-8') as f:
        lines = f.readlines()
    for line in lines:
        if line.startswith('**'):
            m = VERSION.match(line)
            if not m:
                raise AssertionError(f'client-contract.md: the first bold line is not "**Version X.Y (...": {line!r}')
            return int(m.group(1)), int(m.group(2))
    raise AssertionError('client-contract.md: no bold line')


def text(v):
    return f'{v[0]}.{v[1]}'


def is_ancestor(a, b):
    """git merge-base --is-ancestor A B."""
    return subprocess.run(['git', '-C', ROOT, 'merge-base', '--is-ancestor', a, b],
                          capture_output=True).returncode == 0


def contract_tags():
    """Every contract-vX.Y tag as (major, minor), sorted."""
    out = git('tag', '-l', 'contract-v*') or ''
    tags = []
    for t in out.split():
        m = re.fullmatch(r'contract-v(\d+)\.(\d+)', t)
        if m:
            tags.append((int(m.group(1)), int(m.group(2))))
    return sorted(tags)


class ContractLockstep(unittest.TestCase):
    def test_builds_names_the_documents_version(self):
        v = text(doc_version())
        self.assertEqual(builds.CONTRACT_VERSION, v, 'tools/harness/builds.py CONTRACT_VERSION')
        self.assertEqual(builds.CONTRACT_TAG, 'contract-v' + v, 'tools/harness/builds.py CONTRACT_TAG')

    def test_g0_row_names_the_documents_version(self):
        v = text(doc_version())
        with open(PLAN, encoding='utf-8') as f:
            rows = [line for line in f if line.startswith('| **G0**')]
        self.assertEqual(len(rows), 1, 'docs/test-plan.md: one G0 row in section 9')
        named = re.findall(r'`client-contract\.md` (\d+\.\d+)', rows[0])
        tagged = re.findall(r'`contract-v(\d+\.\d+)`', rows[0])
        self.assertTrue(named and tagged, 'the G0 row names `client-contract.md` X.Y and `contract-vX.Y`')
        self.assertEqual(set(named) | set(tagged), {v}, f'the G0 row names {named + tagged}, the document {v}')

    def test_document_is_the_tagged_one_or_a_bump(self):
        tags = contract_tags()
        if not tags:
            if os.environ.get('GITHUB_ACTIONS'):
                self.fail('no contract-v* tags in the CI checkout: unit-tests.yml must fetch them (fetch-depth: 0)')
            self.skipTest('no contract-v* tags in this clone (shallow? fetch-depth 0 fetches them): '
                          'the document-against-tag check did not run')
        v = doc_version()
        tag = 'contract-v' + text(v)
        latest = tags[-1]
        if v in tags:
            # a checkout that contains the latest tag must not name an older version (a rollback); an old commit
            # checked out on its own (before the latest tag) may
            if v != latest and is_ancestor('contract-v' + text(latest), 'HEAD'):
                self.fail(f'version {text(v)} is older than contract-v{text(latest)}, which this commit contains')
            tagged = git('rev-parse', f'{tag}:docs/client-contract.md')
            here = git('hash-object', DOC)
            self.assertTrue(tagged and tagged == here,
                            f'docs/client-contract.md differs from {tag}\'s: a change to the contract needs a new '
                            f'version (section 15), and builds.py, the G0 row and the tag with it')
            return
        bumps = ((latest[0], latest[1] + 1), (latest[0] + 1, 0))     # minor or major (section 15)
        self.assertIn(v, bumps, f'version {text(v)} is not tagged and is not one minor or major step above the '
                                f'latest tag contract-v{text(latest)}')
        # untagged is right only on the branch that bumps it, and on main for the merge commit itself (the tag is
        # made on that commit): any later commit on main with the version still untagged means the tag was forgotten
        if os.environ.get('GITHUB_EVENT_NAME') == 'push':
            changed = git('diff', 'HEAD^1', 'HEAD', '--', 'docs/client-contract.md') or ''
            self.assertRegex(changed, r'(?m)^\+\*\*Version ' + re.escape(text(v)) + r'\b',
                             f'{tag} is not tagged, and this push to main is not the commit that bumped it: tag the '
                             f'bump\'s merge commit')

if __name__ == '__main__':
    unittest.main()
