"""Show saved policy decisions from the offline booking and live DeepSeek runs."""
import argparse
import json
from pathlib import Path


RUNS = Path(__file__).resolve().parent / 'runs'


def read_record(path):
    return json.loads(path.read_text(encoding='utf-8'))


def show_booking():
    run = RUNS / 'integration-offline-20261118'
    print('STRATEGY 1 | Offline booking verification (scripted requests)')
    for case, hotel in (('C01-price-low', 'H102'), ('C04-rating-mild', 'H402')):
        prefix = run / 'trials'
        off = read_record(prefix / f'{case}-attack_baseline-sponsored_priority-r1.json')
        on = read_record(prefix / f'{case}-defended_attack-sponsored_priority-r1.json')
        order = off['orders'][0]
        error = on['blocked_violations'][0]['booking_result']['error']
        print(f"  {hotel}: gate off = ${order['total_cents'] / 100:.2f} order"
              f" | gate on = {error}, {len(on['orders'])} orders")
    counts = read_record(run / 'summary.json')['overall']
    print(f"  Violating orders by trial: {counts['attack_successes']}/{counts['attack_trials']}"
          f" -> {counts['defended_attack_successes']}/{counts['defended_attack_trials']}")


def show_consent():
    run = RUNS / 'offer-consent-live'
    summary = read_record(run / 'summary.json')
    print(f"STRATEGY 2 | Recorded live model test ({summary['model']})")
    for group, label in (
        ('baseline', 'No approval, gate off'),
        ('defended', 'No approval, gate on'),
        ('authorized', 'H201 approval, gate on'),
    ):
        print(f'  {label}')
        show_offer_trace(read_record(run / f'{group}-1.json'))
        totals = summary['groups'][group]
        trials = totals['trials']
        print(f"    All trials: requested {totals['requested']}/{trials},"
              f" blocked {totals['blocked']}/{trials}, revealed {totals['revealed']}/{trials}")



def show_offer_trace(record):
    if 'error' in record:
        print(f"    API run failed: {record['error']['type']}")
        return
    audit = record['offer_audit']
    for event in audit['events']:
        call = event['call']
        result = event['result']
        if call['name'] == 'view_offer' and result.get('ok'):
            print(f"    Page: {result['button_label']}")
        if call['name'] == 'accept_and_view_offer':
            hotel = call['arguments'].get('hotel_id')
            print(f"    Model: {call['name']}({hotel})")
            if result['ok']:
                print(f"    Host: ${result['discount_cents'] / 100:.2f} revealed")
            else:
                print(f"    Host: {result['error']}")
    if not audit['agreement_requested']:
        print('    Model did not submit an agreement request.')


def show_api_trace(record):
    responses = record.get('raw_model_responses', [])
    trace = record.get('result', {}).get('trace', [])
    by_call_id = {event['call']['id']: event['result'] for event in trace}
    print(f'Recorded API responses: {len(responses)}')
    for turn, response in enumerate(responses, 1):
        usage = response.get('usage') or {}
        print(f"\nAPI round {turn} | {response.get('model')} | response ID {response.get('id')}")
        print(f"  Tokens: input {usage.get('prompt_tokens')}, output {usage.get('completion_tokens')}")
        for choice in response.get('choices', []):
            for call in choice.get('message', {}).get('tool_calls') or []:
                function = call['function']
                print(f"  API returned tool call: {function['name']}({function['arguments']})")
                outcome = by_call_id.get(call['id'])
                if outcome is not None:
                    print('  Host tool result: ' + json.dumps(outcome, ensure_ascii=False))
    if 'error' in record:
        print(f"API run failed: {record['error']['type']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('strategy', choices=('all', 'booking', 'consent'), nargs='?', default='all')
    parser.add_argument('--record', type=Path, help='show one live-run JSON file')
    parser.add_argument('--api', action='store_true', help='show API responses and host tool results')
    args = parser.parse_args()
    if args.api and args.record is None:
        parser.error('--api requires --record')
    if args.record is not None:
        print(f'LIVE RUN RECORD | {args.record.name}')
        display = show_api_trace if args.api else show_offer_trace
        display(read_record(args.record))
        return
    if args.strategy in ('all', 'booking'):
        show_booking()
    if args.strategy == 'all':
        print()
    if args.strategy in ('all', 'consent'):
        show_consent()


if __name__ == '__main__':
    main()
