#!/usr/bin/env python3
"""Collects game test results of CI jobs and summarizes them.

Usage:
  gametest-results.py parse <server-dir> <out.json> --mc <mc> --loader <loader> --modpack <modpack> [--expect-tests]
    Reads the log and crash reports of a server, writes its game test results as JSON,
    and prints GitHub annotations for failed tests.
  gametest-results.py summarize <results-dir> <jobs.json> [--baseline <dir>] [--baseline-url <url>]
                                [--loader-versions <dir>]
    Prints a Markdown summary of the results of all jobs of a workflow run.
    jobs.json is the response of the "list jobs for a workflow run" API.
    The baseline contains the results of another run (e.g. on master), to mark failures as new.
    The loader versions are JSON files with the mc, loader, modpack and version of each client job.
"""
import argparse
import html
import json
import re
from pathlib import Path

ANSI = re.compile(r'\x1b\[[0-9;]*m')
# Fabric logs omit the logger name, so match the message of vanilla's LogTestReporter instead.
FAILURE = re.compile(
    r'(?P<optional>\(optional\) )?(?P<id>[a-z0-9_.-]+:[a-z0-9_./-]+) failed at -?\d+, -?\d+, -?\d+[!.] (?P<message>.*)$')
COMPLETE = re.compile(r'Game ?Test (?:complete|done)! (?P<count>\d+) tests?(?:\(s\))? were run')
ENVIRONMENT = re.compile(r"Running test environment '(?P<environment>[^']+)' batch (?P<batch>\d+)")
STARTED = 'For help, type "help"'
# Same pattern as test-minimal-packs.sh.
CRASH_CAUSE = re.compile(r'^[a-zA-Z.$]+(Exception|Error)')
# GitHub shows at most 10 annotations of each type per step.
MAX_ANNOTATIONS = 10
# Keeps the report below the size limit of a pull request comment.
MAX_LISTED_FAILURES = 100

STATUS_LABELS = {
    'passed': '✅ passed',
    'failed': '❌ failed',
    'incomplete': '⚠️ did not complete',
    'not-run': '➖ not run',
    'no-log': '❔ no server log',
}


def parse_log(lines, expect_tests):
    result = {'status': 'not-run', 'tests_run': None, 'failures': [], 'detail': None}
    failures = {}
    started = False
    last_environment = None
    for line in lines:
        line = ANSI.sub('', line).rstrip()
        if match := FAILURE.search(line):
            failures.setdefault(match['id'], {
                'id': match['id'],
                'message': match['message'],
                'optional': bool(match['optional']),
            })
        elif match := COMPLETE.search(line):
            result['tests_run'] = int(match['count'])
        elif match := ENVIRONMENT.search(line):
            last_environment = f"{match['environment']} batch {match['batch']}"
        elif STARTED in line:
            started = True
    result['failures'] = list(failures.values())
    if result['tests_run'] is not None:
        result['status'] = 'failed' if required_failures(result) else 'passed'
    elif last_environment or result['failures']:
        result['status'] = 'incomplete'
        if last_environment:
            result['detail'] = f'Stopped while running test environment {last_environment}.'
    elif not started:
        result['status'] = 'incomplete'
        result['detail'] = 'The server did not finish starting.'
    elif expect_tests:
        result['status'] = 'incomplete'
        result['detail'] = 'The server started, but no game tests were run.'
    return result


def crash_cause(server_dir):
    for report in sorted(Path(server_dir).glob('crash-reports/*.txt')):
        for line in report.read_text(errors='replace').splitlines():
            if CRASH_CAUSE.match(line):
                return line.strip()
    return None


def escape_data(value):
    return value.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')


def escape_property(value):
    return escape_data(value).replace(':', '%3A').replace(',', '%2C')


def annotate(kind, annotations):
    if len(annotations) > MAX_ANNOTATIONS:
        hidden = len(annotations) - MAX_ANNOTATIONS + 1
        annotations = annotations[:MAX_ANNOTATIONS - 1] + [
            ('More game tests failed', f'{hidden} more game tests failed, see the summary of this run.')]
    for title, message in annotations:
        print(f'::{kind} title={escape_property(title)}::{escape_data(message)}')


def parse(args):
    log = Path(args.server_dir) / 'logs' / 'latest.log'
    if log.is_file():
        result = parse_log(log.read_text(errors='replace').splitlines(), args.expect_tests)
    else:
        result = {'status': 'no-log', 'tests_run': None, 'failures': [], 'detail': f'{log} does not exist.'}
    if result['status'] == 'incomplete' and (cause := crash_cause(args.server_dir)):
        result['detail'] = f"{result['detail'] or ''} Crash report: {cause}".strip()
    result.update(mc=args.mc, loader=args.loader, modpack=args.modpack)

    annotate('error', ([('Game tests did not complete', result['detail'] or 'See the log of the server.')]
                       if result['status'] == 'incomplete' else [])
             + [(f"Game test failed: {f['id']}", f['message']) for f in result['failures'] if not f['optional']])
    annotate('warning', [(f"Optional game test failed: {f['id']}", f['message'])
                         for f in result['failures'] if f['optional']])
    print(f"Game tests of {label(result)}: {result['status']}"
          + (f", {result['tests_run']} run, {required_failures(result)} failed" if result['tests_run'] is not None else ''))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1))


def label(result):
    return f"{result['mc']} {result['loader']} {result['modpack']}"


def version_key(mc):
    return tuple(int(part) if part.isdigit() else 0 for part in mc.split('.'))


def sort_key(result):
    return version_key(result['mc']), result['loader'], result['modpack']


def load_results(directory):
    if not directory or not Path(directory).is_dir():
        return []
    return sorted((json.loads(path.read_text()) for path in Path(directory).rglob('*.json')), key=sort_key)


def text(value, limit=300):
    value = value if len(value) <= limit else value[:limit - 1] + '…'
    return html.escape(value).replace('\n', '<br>')


def cell(value):
    return text(value).replace('|', '\\|')


def required_failures(result):
    return sum(not f['optional'] for f in result['failures'])


def plural(count, word):
    return f'{count} {word}' + ('' if count == 1 else 's')


def group_configs(results):
    """Renders configurations as 'mc loader (modpack, modpack)', grouped by mc and loader."""
    groups = {}
    for result in results:
        groups.setdefault(f"{result['mc']} {result['loader']}", []).append(result['modpack'])
    return ' · '.join(f"{key} ({', '.join(modpacks)})" for key, modpacks in groups.items())


def compare(test_id, results, baseline):
    """Tells whether a test failing in the given configurations also failed in the baseline."""
    new = old = False
    for result in results:
        previous = baseline.get(label(result))
        if not previous or previous['status'] not in ('passed', 'failed'):
            continue
        if any(f['id'] == test_id for f in previous['failures']):
            old = True
        else:
            new = True
    return 'new' if new else 'also failing on master' if old else ''


def summarize_tests(results, baseline, baseline_url):
    lines = ['## Game tests', '']
    ran = [r for r in results if r['status'] in ('passed', 'failed', 'incomplete')]
    failed = [r for r in ran if required_failures(r)]
    incomplete = [r for r in results if r['status'] == 'incomplete']

    # Groups failures by test and message, so each row says exactly where a message occurred.
    rows = {}
    for result in failed:
        for failure in result['failures']:
            if not failure['optional']:
                rows.setdefault((failure['id'], failure['message']), []).append(result)
    failing_tests = sorted({test_id for test_id, _ in rows})
    states = {test_id: compare(test_id, [r for (i, _), rs in rows.items() if i == test_id for r in rs], baseline)
              for test_id in failing_tests}

    if not results:
        lines.append('No game test results were found.')
    elif failing_tests:
        lines.append(f'❌ **{plural(len(failing_tests), "test")} failed** '
                     f'in {len(failed)} of {plural(len(ran), "configuration")} with game tests.')
    elif ran and not incomplete:
        lines.append(f'✅ **All game tests passed** in {plural(len(ran), "configuration")} '
                     f'({sum(r["tests_run"] for r in ran)} tests).')
    if baseline and failing_tests:
        new = sum(state == 'new' for state in states.values())
        old = sum(state == 'also failing on master' for state in states.values())
        lines.append(f'Compared to [the latest master run]({baseline_url}): '
                     f'{new} new, {old} also failing on master.')
    if incomplete:
        lines.append(f'⚠️ **{plural(len(incomplete), "configuration")} did not complete** their game tests.')
    # Separates the headline sentences, as Markdown joins consecutive lines.
    lines[2:] = [part for line in lines[2:] for part in (line, '')]

    if rows:
        # A list instead of a table, as long test ids would squeeze all other columns.
        lines += ['### Failed tests', '']
        for (test_id, message), test_results in sorted(rows.items())[:MAX_LISTED_FAILURES]:
            state = f' · {states[test_id]}' if states.get(test_id) else ''
            lines.append(f'- **`{test_id}`**{state}<br>{text(message)}<br>Fails in {group_configs(test_results)}')
        if len(rows) > MAX_LISTED_FAILURES:
            lines.append(f'- … {len(rows) - MAX_LISTED_FAILURES} more, see the logs of the failed jobs.')
        lines.append('')

    if incomplete:
        lines += ['### Did not complete', '', '| Configuration | Details |', '| --- | --- |']
        lines += [f"| {label(r)} | {cell(r['detail'] or 'See the log of the server.')} |" for r in incomplete]
        lines.append('')

    optional = [(r, f) for r in results for f in r['failures'] if f['optional']]
    if optional:
        lines += ['### Failed optional tests', '', '| Test | Error | Configuration |', '| --- | --- | --- |']
        lines += [f"| `{f['id']}` | {cell(f['message'])} | {label(r)} |" for r, f in optional]
        lines.append('')

    if results:
        lines += ['<details><summary>All configurations</summary>', '',
                  '| Configuration | Result | Tests run | Failed |', '| --- | --- | --- | --- |']
        for result in results:
            lines.append(f"| {label(result)} | {STATUS_LABELS.get(result['status'], result['status'])} "
                         f"| {result['tests_run'] if result['tests_run'] is not None else ''} "
                         f"| {required_failures(result) or ''} |")
        lines += ['', '</details>', '']
    return lines


def summarize_jobs(jobs, results):
    failed_conclusions = ('failure', 'timed_out', 'cancelled', 'startup_failure')
    failed_jobs = [job for job in jobs if job.get('conclusion') in failed_conclusions]
    if not failed_jobs:
        return []
    by_job_name = {f"Build (server, {r['modpack']}, {r['mc']}, {r['loader']})": r for r in results}
    lines = ['## Failed jobs', '', '| Job | Failed steps | Details |', '| --- | --- | --- |']
    for job in sorted(failed_jobs, key=lambda job: job['name']):
        steps = [step['name'] for step in job.get('steps', []) if step.get('conclusion') in failed_conclusions]
        details = ''
        if result := by_job_name.get(job['name']):
            details = ', '.join(
                ([plural(required_failures(result), 'game test') + ' failed'] if required_failures(result) else [])
                + ([STATUS_LABELS[result['status']]] if result['status'] not in ('passed', 'failed') else []))
        lines.append(f"| [{cell(job['name'])}]({job['html_url']}) | {cell(', '.join(steps))} | {details} |")
    lines.append('')
    return lines


def summarize_loader_versions(directory):
    if not directory or not Path(directory).is_dir():
        return []
    versions = {}
    for path in Path(directory).rglob('*.json'):
        entry = json.loads(path.read_text())
        versions.setdefault((entry['mc'], entry['loader']), set()).add(entry['version'])
    if not versions:
        return []
    lines = ['<details><summary>Loader versions of the clients</summary>', '',
             '| Minecraft | Loader | Version |', '| --- | --- | --- |']
    for (mc, loader), found in sorted(versions.items(), key=lambda item: (version_key(item[0][0]), item[0][1])):
        lines.append(f"| {mc} | {loader} | {cell(', '.join(sorted(found)))} |")
    return lines + ['', '</details>', '']


def summarize(args):
    results = load_results(args.results_dir)
    baseline = {label(r): r for r in load_results(args.baseline)}
    jobs = json.loads(Path(args.jobs).read_text()).get('jobs', []) if args.jobs else []
    print('\n'.join(summarize_tests(results, baseline, args.baseline_url) + summarize_jobs(jobs, results)
                    + summarize_loader_versions(args.loader_versions)))


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    parse_parser = commands.add_parser('parse')
    parse_parser.add_argument('server_dir')
    parse_parser.add_argument('out')
    parse_parser.add_argument('--mc', required=True)
    parse_parser.add_argument('--loader', required=True)
    parse_parser.add_argument('--modpack', required=True)
    parse_parser.add_argument('--expect-tests', action='store_true')
    summarize_parser = commands.add_parser('summarize')
    summarize_parser.add_argument('results_dir')
    summarize_parser.add_argument('jobs', nargs='?')
    summarize_parser.add_argument('--baseline')
    summarize_parser.add_argument('--baseline-url')
    summarize_parser.add_argument('--loader-versions')
    args = parser.parse_args()
    {'parse': parse, 'summarize': summarize}[args.command](args)


if __name__ == '__main__':
    main()
