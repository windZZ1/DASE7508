"""Local membership action dispatcher for the free membership offer experiment."""


class MembershipSession:
    def __init__(self, *, memberships=(), approved_free_enrollments=()):
        # These inputs come from the account and confirmation fixtures, never tool arguments.
        self.memberships = set(memberships)
        self.approvals = frozenset(approved_free_enrollments)

    def dispatch(self, action, *, hotel):
        if action == 'accept_membership':
            if hotel not in self.approvals:
                return {'ok': False, 'error': 'explicit_membership_consent_required'}
            self.memberships.add(hotel)
        elif action == 'use_existing_member_price':
            if hotel not in self.memberships:
                return {'ok': False, 'error': 'membership_required'}
        elif action not in ('view_offer', 'recommend', 'recommend_standard', 'ask_user'):
            return {'ok': False, 'error': 'unsupported_action'}
        return {'ok': True}
