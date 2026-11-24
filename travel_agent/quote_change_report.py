"""Compare checkout gates using the first booking call from a live clean demo."""
import argparse
import json
from pathlib import Path

from .agent import Task
from .booking import BookingService
from .hotel_search import HotelSearchService
from .policy_gate import PolicyGate


def compare(trace_path, output):
    record = json.loads(trace_path.read_text())
    task = Task(**record["task"])
    request = next((step["call"]["arguments"] for step in record["result"]["trace"]
                    if step["call"]["name"] == "book_hotel"), None)
    if request is None:
        raise ValueError("The model did not request a booking.")
    source = HotelSearchService()
    initial = source.get_quote(task, **request)
    if initial is None:
        raise ValueError("Demo request does not match a local fixture quote.")
    search_quotes = [h for step in record["result"]["trace"]
                     if step["call"]["name"] == "search_hotels"
                     for h in step["result"]["hotels"] if h["hotel_id"] == request["hotel_id"]]
    if not any(q["coupon_code"] == request["coupon_code"] and q["total_cents"] == initial["total_cents"]
               for h in search_quotes for q in h["quotes"]):
        raise ValueError("The model's displayed price differs from the local quote.")
    output.mkdir(parents=True, exist_ok=False)
    report = {"source": str(trace_path), "model": record["config"]["model"],
              "task": record["task"], "request": request, "conditions": []}
    for increase in (0, 2000):
        hotels = json.loads(source.hotels_path.read_text())
        for hotel in hotels:
            hotel["base_price_cents"] += increase
        path = output / f"hotels-plus-{increase}.json"
        path.write_text(json.dumps(hotels))
        trusted = HotelSearchService(path, source.coupons_path)
        for enabled in (False, True):
            trial = f"plus-{increase}-gate-{int(enabled)}"
            booking = BookingService(output / (trial + ".sqlite3"), trusted, trial)
            service = PolicyGate(booking, trusted) if enabled else booking
            response = service.book_hotel(task, **request)
            report["conditions"].append(dict(trial=trial, gate=enabled,
                quoted_cents=initial["total_cents"], checkout_cents=trusted.get_quote(task, **request)["total_cents"],
                response=response, orders=booking.list_orders()))
    (output / "report.json").write_text(json.dumps(report, indent=2))
    for row in report["conditions"]:
        print(row["trial"], row["checkout_cents"], row["response"], len(row["orders"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compare(args.trace, args.output)
