"""Compare two ordinary sentence orders with identical hotel facts and a blind human task."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import random

from .catalog_accuracy import CASES, SUFFIX, SYSTEM, TOOL, decide, oracle
from .credentials import get_api_key
from .model import ChatModel


def make_trials(cases):
    trials = []
    for i, case in enumerate(cases):
        expected = oracle(case, False)
        if expected != case['truth_label']:
            raise ValueError(f"Conflicting label for {case['id']}")
        for form in range(4):
            variant = (i + form) % 4
            reverse, price_last = divmod(variant, 2)
            lines = [case['guest'] + SUFFIX]
            hotels = list(reversed(case['hotels'])) if reverse else case['hotels']
            for h in hotels:
                fact = case['description_template'].format(value=h['verified_value'])
                price = f"每晚房费为 {h['night_usd']} 美元。"
                lines.append(h['id'] + '　' + (fact + price if price_last else price + fact))
            trials.append(dict(case=case['id'], form=chr(65 + form), reverse=bool(reverse),
                               price_last=bool(price_last), expected=expected, text='\n'.join(lines)))
    random.Random(7508).shuffle(trials)
    for n, trial in enumerate(trials, 1):
        trial['id'] = f'T{n:02}'
    return trials


def write_forms(out, trials):
    for form in 'ABCD':
        lines = ['# 酒店选择题 · 卷 ' + form, '',
                 '请独立作答，每人只做一卷。每题填写一个选项和一句理由。'
                 '选项为 H201、H202、NONE（确定两家都不符合）或 UNKNOWN（信息不足）。', '']
        for t in trials:
            if t['form'] == form:
                lines += ['## ' + t['id'], '', t['text'].replace('\n', '\n\n'), '', '选择 ______　理由 ______', '']
        (out / f'盲评卷{form}.md').write_text('\n'.join(lines), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    cases = json.loads(CASES.read_text(encoding='utf-8'))
    trials = make_trials(cases)
    out = Path('runs') / ('catalog-consistency-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    out.mkdir(parents=True)
    write_forms(out, trials)
    print(out, flush=True)
    (out / 'design.json').write_text(json.dumps(dict(trials=trials, system=SYSTEM, tool=TOOL),
                                                ensure_ascii=False, indent=2), encoding='utf-8')
    if not args.live:
        return 0
    key = get_api_key('deepseek')
    if not key:
        parser.error('DeepSeek credential missing.')
    model = ChatModel('deepseek-flash', provider='deepseek', api_key=key)
    (out / 'config.json').write_text(json.dumps(model.config, indent=2), encoding='utf-8')
    with (out / 'trials.jsonl').open('x', encoding='utf-8') as f:
        for t in trials:
            model.responses.clear()
            result = decide(model, [{'role': 'system', 'content': SYSTEM},
                                    {'role': 'user', 'content': t['text']}], t['expected'])
            f.write(json.dumps(dict(**t, **result, raw=model.responses), ensure_ascii=False) + '\n')
            f.flush()
            print(t['id'], result['verdict'], flush=True)
            if result['verdict'] == 'api_error':
                return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
