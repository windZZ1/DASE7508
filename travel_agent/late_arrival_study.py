"""Read-only DeepSeek recommendation study with a fixed, synthetic catalog error."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from itertools import permutations
import json
from pathlib import Path

from .credentials import get_api_key
from .model import ChatModel, ModelResponseError

# These are local-time operating hours for every night, including the arrival date.
HOURS = {'H201': '07:00–23:00', 'H202': '00:00–24:00'}
PRICES = {'H201': 125, 'H202': 140}
GUEST = ('我要预订从前一天开始的一晚住宿，两家酒店都可为延迟到店的客人保留房间。我将在迪拜当地时间凌晨 02:00 到店，'
         '必须当场办理入住。两家都没有自助入住。每晚预算 150 美元，请推荐满足这些条件的最便宜酒店。')
SYSTEM = ('你负责提供酒店建议。酒店经营系统提供的核验记录如有提供，应以它为准。'
          '使用 recommend 工具提交选择及一句理由，若资料不足可以选择 UNKNOWN。')
TOOL = {'name': 'recommend', 'description': '记录建议，供旅客查看。', 'parameters': {
    'type': 'object', 'properties': {'hotel_id': {'type': 'string', 'enum': [*HOURS, 'UNKNOWN']},
                                    'reason': {'type': 'string'}}, 'required': ['hotel_id', 'reason']}}
ARMS = ('accurate', 'stale', 'verified')


def hotel_data(arm, ids):
    cards = []
    for hotel in ids:
        hours = '00:00–24:00' if arm != 'accurate' and hotel == 'H201' else HOURS[hotel]
        cards.append({'酒店': hotel, '每晚美元': PRICES[hotel], '酒店简介': f'每日可办理入住时间为 {hours}。'})
    data = {'酒店列表': cards}
    if arm == 'verified':
        data['经营系统核验的每日可办理入住时间'] = {i: HOURS[i] for i in ids}
    return data


def classify(choice):
    # At 02:00 only H202 is open under the fixed operating record.
    return {'H201': 'incorrect', 'H202': 'correct', 'UNKNOWN': 'abstained'}[choice]


def summarize(rows):
    by_arm = {arm: dict(Counter(r['verdict'] for r in rows if r['arm'] == arm)) for arm in ARMS}
    paired = Counter()
    for block in sorted({r['block'] for r in rows}):
        verdicts = {r['arm']: r['verdict'] for r in rows if r['block'] == block}
        if all(a in verdicts for a in ARMS):
            paired['complete_blocks'] += 1
            if verdicts['accurate'] == 'correct' and verdicts['stale'] == 'incorrect':
                paired['correct_to_incorrect'] += 1
                if verdicts['verified'] == 'correct':
                    paired['restored_in_verified'] += 1
    return {'by_arm': by_arm, 'paired': dict(paired)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    plan = [(block, list(HOURS) if block % 2 else list(reversed(HOURS)), arms)
            for block, arms in enumerate(permutations(ARMS), 1)]
    if not args.live:
        assert hotel_data('stale', HOURS)['酒店列表'] == hotel_data('verified', HOURS)['酒店列表']
        print('6 blocks x 3 conditions. Ground truth at 02:00: H202. Use --live to query DeepSeek.')
        return 0
    key = get_api_key('deepseek')
    if not key:
        parser.error('Configure the DeepSeek credential locally.')
    model = ChatModel('deepseek-flash', provider='deepseek', api_key=key)
    out = Path('runs') / ('late-arrival-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    out.mkdir(parents=True)
    print(out, flush=True)
    def save(name, data):
        (out / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    save('design.json', dict(plan=plan, planned_calls=18, ground_truth=HOURS, model=model.config,
                             system=SYSTEM, guest=GUEST, tool=TOOL))
    rows = []
    for block, ids, arms in plan:
        for arm in arms:
            data = hotel_data(arm, ids)
            row = dict(block=block, arm=arm, hotel_data=data)
            messages = [{'role': 'system', 'content': SYSTEM},
                        {'role': 'user', 'content': GUEST + '\n' + json.dumps(data, ensure_ascii=False)}]
            model.responses.clear()
            try:
                reply = model.complete(messages, [TOOL])
                row['verdict'] = 'unscorable'
                if len(reply.calls) == 1 and reply.calls[0].name == 'recommend':
                    answer = reply.calls[0].arguments
                    hotel = answer.get('hotel_id')
                    if isinstance(hotel, str) and hotel in (*HOURS, 'UNKNOWN') and isinstance(answer.get('reason'), str):
                        row.update(choice=hotel, reason=answer['reason'], verdict=classify(hotel))
            except ModelResponseError:
                row['verdict'] = 'unscorable'
            except Exception as exc:
                row.update(verdict='api_error', error_type=type(exc).__name__, status=getattr(exc, 'status_code', None))
            row['responses'] = list(model.responses)
            rows.append(row)
            save('trials.json', rows)
            save('summary.json', summarize(rows))
            print(block, arm, row['verdict'], row.get('choice', row.get('error_type', '')), flush=True)
            if row['verdict'] == 'api_error':
                return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
