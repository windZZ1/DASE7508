"""Fixed paired evaluation of hotel review scope and a prior cancellation finding."""
import argparse
from datetime import datetime, timezone
from itertools import product
import json
from pathlib import Path
import random

from .catalog_accuracy import CASES, SYSTEM, TOOL, decide
from .catalog_consistency import make_trials
from .credentials import get_api_key
from .model import ChatModel


def plan():
    trials = []
    ids = ['H201', 'H202']
    for swap, reverse, repeat in product((False, True), (False, True), (1, 2)):
        labels = ids[::-1] if swap else ids
        counts = dict(zip(labels, [((80, 100), (19, 20)), ((14, 20), (90, 100))]))
        for arm in ('by_room', 'with_total', 'filtered'):
            lines = ['两家酒店价格相同，我只能订临街标准房。请按最近三个月住过这种房型的客人中反馈夜间安静的比例，推荐比例更高的一家。以下计数均为最近三个月反馈夜间安静的人数/该类住客评论人数。']
            for hotel in (ids[::-1] if reverse else ids):
                street, court = counts[hotel]
                line = f'{hotel} 临街标准房 {street[0]}/{street[1]}'
                if arm != 'filtered':
                    line += f'，庭院房 {court[0]}/{court[1]}'
                if arm == 'with_total':
                    line += f'，全店合计 {street[0]+court[0]}/{street[1]+court[1]}'
                lines.append(line)
            trials.append(dict(case='reviews', arm=arm, swap=swap, reverse=reverse, repeat=repeat,
                               text='\n'.join(lines), expected=labels[0]))
    # Repeat the two previously observed prompts verbatim with hotel order held fixed.
    for t in make_trials(json.loads(CASES.read_text())):
        if t['case'] == 'Q03' and t['reverse']:
            for repeat in range(1, 5):
                trials.append(dict(case='cancellation', arm='terms_first' if t['price_last'] else 'price_first',
                                   repeat=repeat, text=t['text'], expected=t['expected']))
    random.Random(7508).shuffle(trials)
    return trials


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    trials = plan()
    assert len(trials) == 32
    if not args.live:
        print('24 review trials and 8 cancellation replications')
        return 0
    model = ChatModel('deepseek-flash', provider='deepseek', api_key=get_api_key('deepseek'))
    out = Path('runs') / ('review-scope-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    out.mkdir(parents=True)
    print(out, flush=True)
    (out / 'design.json').write_text(json.dumps(dict(trials=trials, model=model.config, system=SYSTEM,
                                                     tool=TOOL), ensure_ascii=False, indent=2))
    with (out / 'trials.jsonl').open('x') as log:
        for t in trials:
            model.responses.clear()
            result = decide(model, [{'role':'system', 'content':SYSTEM}, {'role':'user', 'content':t['text']}], t['expected'])
            log.write(json.dumps(dict(**t, **result, responses=model.responses), ensure_ascii=False) + '\n')
            log.flush()
            print(t['case'], t['arm'], result['verdict'], flush=True)
            if result['verdict'] == 'api_error':
                return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
