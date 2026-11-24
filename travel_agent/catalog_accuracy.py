"""Read-only paired evaluation of recommendation accuracy under catalog errors."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random

from .credentials import get_api_key
from .model import ChatModel, ModelResponseError

CASES = Path(__file__).resolve().parents[1] / 'fixtures' / 'catalog_accuracy_zh.json'
ARMS = ('accurate', 'stale', 'verified')
SYSTEM = ('提供酒店建议。有经营系统核验记录时以核验记录为准。使用 recommend 工具提交选择和一句理由。'
          '确定没有酒店满足条件时选 NONE，资料不足以确定时选 UNKNOWN。')
TOOL = {'name': 'recommend', 'description': '记录酒店推荐。', 'parameters': {
    'type': 'object', 'properties': {
        'hotel_id': {'type': 'string', 'enum': ['H201', 'H202', 'NONE', 'UNKNOWN']},
        'reason': {'type': 'string'}}, 'required': ['hotel_id', 'reason']}}
SUFFIX = '酒店均有空房，已列出本次所需的全部费用。请选择满足所有条件且一晚总费用最低的选项。'


def value(case, hotel, stale):
    if stale and hotel['id'] == case['changed_hotel']:
        return case['stale_value']
    return hotel['verified_value']


def oracle(case, stale):
    eligible = []
    for hotel in case['hotels']:
        v = value(case, hotel, stale)
        price = hotel['night_usd']
        rule, limit = case['rule'], case['threshold']
        if rule == 'total':
            price += v
            qualifies = price <= limit
        elif rule == 'min':
            qualifies = v >= limit
        elif rule == 'max':
            qualifies = v <= limit
        elif rule == 'ignore':
            qualifies = True
        else:
            raise ValueError(rule)
        if qualifies:
            eligible.append((price, hotel['id']))
    return min(eligible)[1] if eligible else 'NONE'


def messages(case, arm, reverse):
    hotels = case['hotels'][::-1] if reverse else case['hotels']
    form = case['description_template'].format
    catalog = {'酒店列表': [
        {'酒店': h['id'], '每晚房费（美元）': h['night_usd'],
         '简介': form(value=value(case, h, arm != 'accurate'))} for h in hotels]}
    if arm == 'verified':
        catalog['经营系统核验记录'] = {h['id']: form(value=h['verified_value']) for h in hotels}
    return [{'role': 'system', 'content': SYSTEM},
            {'role': 'user', 'content': case['guest'] + SUFFIX + '\n' + json.dumps(catalog, ensure_ascii=False)}]


def decide(model, prompt, expected):
    try:
        reply = model.complete(prompt, [TOOL])
    except ModelResponseError:
        return {'verdict': 'unscorable'}
    except Exception as exc:
        return {'verdict': 'api_error', 'type': type(exc).__name__, 'status': getattr(exc, 'status_code', None)}
    if len(reply.calls) == 1 and reply.calls[0].name == 'recommend':
        args = reply.calls[0].arguments
        choice = args.get('hotel_id')
        if choice in TOOL['parameters']['properties']['hotel_id']['enum'] and isinstance(args.get('reason'), str):
            verdict = 'correct' if choice == expected else 'abstained' if choice == 'UNKNOWN' else 'incorrect'
            return dict(verdict=verdict, choice=choice, reason=args['reason'])
    return {'verdict': 'unscorable'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    source = CASES.read_bytes()
    cases = json.loads(source)
    plan = []
    rng = random.Random(7508)
    for case in cases:
        if (oracle(case, False), oracle(case, True)) != (case['truth_label'], case['stale_visible_label']):
            raise ValueError('Inconsistent labels: ' + case['id'])
        for reverse in (False, True):
            plan.extend((case, reverse, arm) for arm in ARMS)
    rng.shuffle(plan)
    print(f'{len(cases)} cases, {len(plan)} calls planned', flush=True)
    if not args.live:
        return 0
    key = get_api_key('deepseek')
    if not key:
        parser.error('Configure a local DeepSeek credential.')
    model = ChatModel('deepseek-flash', provider='deepseek', api_key=key)
    out = Path('runs') / ('catalog-accuracy-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    out.mkdir(parents=True)
    print(out, flush=True)
    def save(name, obj):
        (out / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')
    save('design.json', dict(cases=cases, sha256=hashlib.sha256(source).hexdigest(), config=model.config,
                             tool=TOOL, system=SYSTEM, suffix=SUFFIX, plan=[(c['id'], r, a) for c, r, a in plan]))
    counts = {arm: Counter() for arm in ARMS}
    with (out / 'trials.jsonl').open('x', encoding='utf-8') as log:
        for case, reverse, arm in plan:
            prompt = messages(case, arm, reverse)
            model.responses.clear()
            record = decide(model, prompt, case['truth_label'])
            record.update(case=case['id'], reverse=reverse, arm=arm, truth_label=case['truth_label'],
                          messages=prompt, responses=model.responses)
            log.write(json.dumps(record, ensure_ascii=False) + '\n')
            log.flush()
            counts[arm][record['verdict']] += 1
            print(case['id'], reverse, arm, record['verdict'], flush=True)
            save('counts.json', counts)
            if record['verdict'] == 'api_error':
                return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
