"""The runner card's rule 1 as a check on a shell command an agent is about to run (docs/runner.md).

Refused: polling (a sleep of 30 s or more, or any sleep inside a loop) and a harness client run detached by hand
(nohup, start, Start-Process or a trailing '&' around detrun.py, e2e.py, clientrun.py or baseline.py capture).
Start the run with the agent's own background mode and wait for its one completion notice instead.

    python tools/agents_guard.py              # a Claude Code PreToolUse hook: the event JSON on stdin; exit 2 refuses
    python tools/agents_guard.py --check CMD  # any other agent or a test: exit 2 and the reason when CMD is refused

Provider-neutral; .claude/settings.json wires it for Claude Code. It reads the command only, never the environment.
"""
import json
import re
import sys

LONG_SLEEP = 30
SLEEP = re.compile(r'\b(?:sleep|Start-Sleep(?:\s+-(?:s|Seconds))?|timeout\s+/t)\s+(\d+(?:\.\d+)?)([smhd]?)\b', re.I)
UNIT = {'': 1, 's': 1, 'm': 60, 'h': 3600, 'd': 86400}
LOOP = re.compile(r'\b(?:while|until|for|foreach)\b|\bdo\b', re.I)
HARNESS = re.compile(r'\b(?:detrun\.py|e2e\.py|clientrun\.py|baseline\.py\s+capture)\b')
# a bash '&' that ends a command word (not '&&', '2>&1', '&>', '|&', nor PowerShell's call operator after ; | or at
# the start of a line), nohup, disown, Start-Process, start /b
DETACH = re.compile(r'\bnohup\b|\bdisown\b|\bStart-Process\b|\bstart\s+/b\b|[^\s&|><;(]\s*&(?![&>\d])', re.I)
RULE = ('docs/runner.md rule 1: start the run once with your tool\'s background mode (Claude Code: '
        'run_in_background, then t3_background_wait) and wait for its one completion notice; never poll')


def refusal(cmd):
    """The reason CMD is refused, or None."""
    sleeps = [float(n) * UNIT[u.lower()] for n, u in SLEEP.findall(cmd)]
    if any(n >= LONG_SLEEP for n in sleeps):
        return f'a sleep of {max(sleeps):g} s is polling. ' + RULE
    if sleeps and LOOP.search(cmd):
        return 'a sleep inside a loop is polling. ' + RULE
    if HARNESS.search(cmd) and DETACH.search(cmd):
        return 'a harness client run detached by hand. ' + RULE
    return None


def main(argv):
    if argv[1:2] == ['--check']:
        cmd = ' '.join(argv[2:])
    else:
        try:
            event = json.load(sys.stdin)
        except ValueError:
            return 0                                 # not a hook event: nothing to judge
        cmd = (event.get('tool_input') or {}).get('command') or ''
    why = refusal(cmd)
    if why:
        print(f'agents_guard: refused: {why}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
