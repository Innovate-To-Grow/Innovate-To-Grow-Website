"""Who a staff reply is shown as: the member's name now, their address without one, else the name it went under."""

from django.test import TestCase

from apps.authn.models import Member

from ....models import TicketMessage
from ....services.outbound import activity
from ...helpers import helpdesk_staff


class RepliedByTests(TestCase):
    def test_a_member_with_a_name_is_shown_by_it(self):
        self.assertEqual(activity.replied_by(TicketMessage(author=helpdesk_staff(), from_name="Old")), "Avery Agent")

    def test_a_member_without_a_name_is_shown_as_the_member(self):
        nameless = Member.objects.create_user(email="nameless@example.com", password="x", is_active=True)
        self.assertEqual(activity.replied_by(TicketMessage(author=nameless, from_name="Old")), str(nameless))

    def test_a_reply_whose_author_is_gone_keeps_the_name_it_was_sent_under(self):
        self.assertEqual(activity.replied_by(TicketMessage(author=None, from_name="Sam Staff")), "Sam Staff")
        self.assertEqual(activity.replied_by(TicketMessage(author=None, from_name="")), "a former staff member")
