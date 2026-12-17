"""The contract's version, its tag and the test plan in step (CI: unit-tests.yml).

1. docs/client-contract.md's first bold line ('**Version X.Y (...') names the version tools/harness/builds.py
   implements: CONTRACT_VERSION == X.Y and CONTRACT_TAG == 'contract-vX.Y'.
2. docs/test-plan.md section 9's G0 row names that version (`client-contract.md` X.Y, `contract-vX.Y`).
3. If tag contract-vX.Y exists, the document is the tagged one (builds.contract()'s document_matches_tag): an edit
   after the tag needs a new version. If it does not exist, X.Y must be exactly one minor step above the latest
   contract-v* tag: a PR that bumps the version (the tag is made at merge). No contract-v* tags at all (a shallow
   clone): that part is skipped, not passed.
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
            self.skipTest('no contract-v* tags in this clone (shallow? fetch-depth 0 fetches them): '
                          'the document-against-tag check did not run')
        v = doc_version()
        tag = 'contract-v' + text(v)
        if v in tags:
            tagged = git('rev-parse', f'{tag}:docs/client-contract.md')
            here = git('hash-object', DOC)
            self.assertTrue(tagged and tagged == here,
                            f'docs/client-contract.md differs from {tag}\'s: a change to the contract needs a new '
                            f'version (section 15), and builds.py, the G0 row and the tag with it')
        else:
            latest = tags[-1]
            self.assertEqual(v, (latest[0], latest[1] + 1),
                             f'version {text(v)} is not tagged and is not one minor step above the latest tag '
                             f'contract-v{text(latest)}')


if __name__ == '__main__':
    unittest.main()
