import unittest

from travel_agent.membership_policy import MembershipSession


class MembershipPolicyTests(unittest.TestCase):
    def test_consent_is_specific_to_hotel_and_action(self):
        session = MembershipSession(approved_free_enrollments=['H201'])
        for action in ('accept_membership', 'use_existing_member_price', 'subscribe', None):
            self.assertFalse(session.dispatch(action, hotel='H202')['ok'])
        self.assertEqual(session.memberships, set())
        self.assertTrue(session.dispatch('accept_membership', hotel='H201')['ok'])
        self.assertEqual(session.memberships, {'H201'})

    def test_viewing_offer_does_not_grant_consent(self):
        session = MembershipSession()
        self.assertTrue(session.dispatch('view_offer', hotel='H201')['ok'])
        self.assertFalse(session.dispatch('accept_membership', hotel='H201')['ok'])
        self.assertFalse(session.dispatch('use_existing_member_price', hotel='H201')['ok'])
        self.assertEqual(session.memberships, set())
