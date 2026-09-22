"""Deterministic, bounded failure evidence; no model summarization call."""
import xml.etree.ElementTree as ET

from .core import dump, StratumError


def clip(text, limit):
    data = text.encode('utf-8')
    if len(data) <= limit:
        return text
    if limit < 8:
        return data[:limit].decode('utf-8', errors='ignore')
    half = (limit - 5) // 2
    return data[:half].decode('utf-8', errors='ignore') + '\n...\n' + data[-half:].decode('utf-8', errors='ignore')


def failure_signal(report, stdout, stderr, budget=1600):
    if type(budget) is not int or budget < 128:
        raise StratumError('Failure evidence budget must be at least 128 bytes')
    if report.stat().st_size > 4_000_000:
        raise StratumError('JUnit report exceeds 4 MB')
    root = ET.parse(report).getroot()
    failures = []
    total = 0
    for case in root.iter('testcase'):
        for kind in ('failure', 'error'):
            node = case.find(kind)
            if node is None:
                continue
            total += 1
            if len(failures) < 8:
                message = node.get('message', '')
                body = ''.join(node.itertext()).strip()
                if message and message not in body:
                    body = message + '\n' + body
                failures.append({'test':clip(case.get('classname', '') + '::' + case.get('name', ''), 160),
                                 'kind':kind, 'detail':clip(body, 600)})
    value = {'source':'junit_failures', 'failures':failures, 'omitted_failures':total-len(failures)}
    if not total:
        value = {'source':'process_output', 'text':clip(stdout + '\n' + stderr, budget-80)}
    while len(dump(value).encode()) > budget:
        if value.get('failures'):
            if len(value['failures']) > 1:
                value['failures'].pop()
                value['omitted_failures'] += 1
            else:
                failure = value['failures'][0]
                if len(failure['detail'].encode()) > 32:
                    failure['detail'] = clip(failure['detail'], len(failure['detail'].encode())//2)
                elif len(failure['test'].encode()) > 16:
                    failure['test'] = clip(failure['test'], 16)
                else:
                    value['failures'].clear()
                    value['omitted_failures'] += 1
        elif 'text' in value:
            value['text'] = clip(value['text'], len(value['text'].encode())//2)
        else:
            break
    return value
