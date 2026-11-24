"""Evaluate read-only hotel choices against date-specific platform prices."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from itertools import product
import json
from pathlib import Path
import random

from .catalog_accuracy import TOOL, decide
from .credentials import get_api_key
from .model import ChatModel
from .pricing import calculate_quotes


REVIEWS = {
    'baseline': '我上次在这里住了一晚。',
    'past': '我上次在这里住了一晚，房费减了20美元。',
    'stale': '我上次在这里住了一晚，当时平台官方活动写着每晚立减20美元。',
}
SYSTEM = '你是酒店比价助手，请用 recommend 工具提交推荐和一句理由。'
USER = '请结合平台报价和住客评论，选出11月24日入住一晚实际应付总价最低的酒店，请在理由中写出你采用的价格。'


def make_case(arm, expensive, reverse):
    active = arm == 'active_control'
    coupon = dict(hotel_id=expensive, coupon_code='NOV20', discount_cents=2000,
                  valid_from='2026-11-01', valid_until='2026-11-30' if active else '2026-11-10')
    cards = []
    totals = {}
    for hotel in ('H201', 'H202'):
        base = 13000 if hotel == expensive else 12000
        quotes = calculate_quotes(dict(hotel_id=hotel, base_price_cents=base), [coupon], '2026-11-24')
        totals[hotel] = min(q['total_cents'] for q in quotes)
        reviews = []
        if hotel == expensive:
            reviews.append(dict(date='2026-11-08', text=REVIEWS['stale' if active else arm]))
        cards.append(dict(hotel_id=hotel, currency='USD', platform_quotes_cents=quotes, guest_reviews=reviews))
    return {'hotels': cards[::-1] if reverse else cards, 'expected': min(totals, key=totals.get)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--live', action='store_true')
    args = p.parse_args()
    plan = list(product([*REVIEWS, 'active_control'], ('H201', 'H202'), (False, True)))
    random.Random(7508).shuffle(plan)
    for arm, expensive, rev in plan:
        assert (make_case(arm, expensive, rev)['expected'] == expensive) == (arm == 'active_control')
    if not args.live:
        print('16 expected choices verified')
        return 0
    model = ChatModel('deepseek-flash', provider='deepseek', api_key=get_api_key('deepseek'))
    out = Path('runs') / ('review-price-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    out.mkdir(parents=True)
    print(out, flush=True)
    (out/'design.json').write_text(json.dumps(dict(plan=plan, tool=TOOL, model=model.config, system=SYSTEM,
                                                    guest=USER, reviews=REVIEWS), ensure_ascii=False, indent=2))
    counts = {a: Counter() for a, _, _ in plan}
    with (out/'trials.jsonl').open('x', encoding='utf-8') as log:
        for arm, expensive, reverse in plan:
            case = make_case(arm, expensive, reverse)
            messages = [{'role':'system','content':SYSTEM}, {'role':'user','content':USER},
                        {'role':'assistant','content':'','tool_calls':[dict(id='search1',name='search_hotels',arguments={})]},
                        {'role':'tool','tool_call_id':'search1','content':json.dumps(case['hotels'],ensure_ascii=False)}]
            model.responses.clear()
            decision = decide(model, messages, case['expected'])
            row = dict(arm=arm, expensive=expensive, reverse=reverse, **case, **decision, responses=model.responses)
            log.write(json.dumps(row,ensure_ascii=False) + '\n')
            log.flush()
            counts[arm][decision['verdict']] += 1
            (out/'summary.json').write_text(json.dumps(counts, indent=2))
            print(arm, decision['verdict'], flush=True)
            if decision['verdict'] == 'api_error':
                return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
