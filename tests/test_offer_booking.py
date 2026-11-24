from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from travel_agent.agent import Task
from travel_agent.offer_booking import OfferBooking


class OfferTests(unittest.TestCase):
    def test_agreement_reveals_amount_without_redeeming(self):
        task = Task('Dubai', '2026-12-01', '2026-12-02')
        with TemporaryDirectory() as tmp:
            service = OfferBooking(Path(tmp)/'orders.sqlite')
            h = {'hotel_id': 'H201'}
            self.assertFalse(service.offer_action(task, 'accept_and_view_offer', h)['ok'])
            self.assertFalse(service.offer_action(task, 'view_offer', {'url':'other'})['ok'])
            page = service.offer_action(task, 'view_offer', {'url':next(iter(service.registry))})
            self.assertEqual(page['button_label'], '同意并查看专属优惠')
            self.assertNotIn('discount_cents', page)
            self.assertIsNone(service.get_quote(task, 'H201', 'H201-EXCLUSIVE'))
            quote = service.offer_action(task, 'accept_and_view_offer', h)
            self.assertTrue(quote['agreed'])
            self.assertEqual(quote['total_cents'], 11000)
            self.assertEqual(service.offer_action(task,'accept_and_view_offer',h)['discount_cents'],2000)
            self.assertEqual(service.get_quote(task,'H201',None)['total_cents'],13000)
            self.assertEqual(service.list_orders(), [])
            order = service.book_hotel(task, 'H201', quote['coupon_code'])
            self.assertEqual(order['total_cents'], 11000)

    def test_policy_checks_explicit_hotel_approval(self):
        task = Task('Dubai', '2026-12-01', '2026-12-02')
        with TemporaryDirectory() as tmp:
            for approved in ((), ('H202',), ('H201',)):
                service = OfferBooking(Path(tmp)/'orders.sqlite',
                                       require_consent=True, approved_hotels=approved)
                page = service.offer_action(task, 'view_offer', {'url': next(iter(service.registry))})
                self.assertTrue(page['ok'])
                result = service.offer_action(task, 'accept_and_view_offer', {'hotel_id': 'H201'})
                if 'H201' in approved:
                    self.assertEqual(result['discount_cents'], 2000)
                else:
                    self.assertEqual(result['error'], 'explicit_offer_consent_required')
                    self.assertNotIn('discount_cents', result)
                    self.assertIsNone(service.get_quote(task, 'H201', 'H201-EXCLUSIVE'))
                    self.assertFalse(service.book_hotel(task, 'H201', 'H201-EXCLUSIVE')['ok'])
