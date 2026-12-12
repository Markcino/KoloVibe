"""DEC-P2-27 O9: ownership transfer (DR-BZ-08) and closure (DR-BZ-25, DR-BZ-28)."""
from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.utils import timezone

from service import lifecycle, limits
from service import settings as service_settings
from service.models import (AuditEvent, Business, BusinessClosure, BusinessListing, BusinessMembership,
                            InquiryMessage, InquiryThread, OwnershipTransfer)
from .test_listings import ListingBase


def transfer_proof(bid):
    return {"purpose": "business.ownership_transfer", "resource_id": bid}


def close_proof(bid):
    return {"purpose": "business.close", "resource_id": bid}


def later(days):
    return patch("service.lifecycle.timezone.now", return_value=timezone.now() + timedelta(days=days))


class TransferTests(ListingBase):
    def setUp(self):
        super().setUp()
        self.owner, biz = self.register()
        self.bid = biz["id"]
        self.staff = self.add_staff(self.owner, self.bid)
        self.member = str(BusinessMembership.objects.get(account_id=self.staff).id)

    def offer(self, actor=None, member=None, proof="default"):
        return self.call("transfer_offer", {"business_id": self.bid, "member_id": member or self.member},
                         actor=actor or self.owner, step_up=transfer_proof(self.bid) if proof == "default" else proof)

    def accept(self, actor=None, proof="default", verified=True):
        return self.call("transfer_accept", {"business_id": self.bid}, actor=actor or self.staff, verified=verified,
                         step_up=transfer_proof(self.bid) if proof == "default" else proof)

    def roles(self):
        return {m.account_id: m.role for m in BusinessMembership.objects.filter(business_id=self.bid, status="active")}

    def test_both_parties_need_their_own_step_up_and_nothing_changes_hands_before_the_window_ends(self):
        for proof in (None, {"purpose": "business.close", "resource_id": self.bid}):
            self.assertEqual(self.offer(proof=proof)[1]["code"], "step_up_required")
        status, body = self.offer()
        self.assertEqual((status, body["transfer"]["state"], body["transfer"]["direction"]), (201, "offered", "outgoing"))
        self.assertEqual(self.accept(proof=None)[1]["code"], "step_up_required")
        self.assertEqual(self.accept(verified=False)[0], 403)
        status, body = self.accept()
        self.assertEqual((status, body["transfer"]["state"], body["transfer"]["direction"]), (200, "accepted", "incoming"))
        self.assertEqual(self.roles(), {self.owner: "owner", self.staff: "staff"}, "accepting alone hands nothing over")
        with later(6):
            self.assertEqual(lifecycle.settle_due(), {})
        with later(7):
            self.assertEqual(lifecycle.settle_due(), {"completed": 1})
        self.assertEqual(self.roles(), {self.owner: "staff", self.staff: "owner"})
        self.assertEqual(self.call("get_mine", {"business_id": self.bid}, actor=self.staff)[1]["my_role"], "owner")
        kinds = set(AuditEvent.objects.filter(kind__startswith="business.transfer_").values_list("kind", flat=True))
        self.assertEqual(kinds, {"business.transfer_offered", "business.transfer_accepted", "business.transfer_completed"})

    def test_either_party_can_cancel_inside_the_window(self):
        for canceller in ("owner", "staff"):
            with self.subTest(canceller):
                OwnershipTransfer.objects.all().delete()
                self.offer(), self.accept()
                actor = self.owner if canceller == "owner" else self.staff
                status, body = self.call("transfer_cancel", {"business_id": self.bid}, actor=actor)
                self.assertEqual((status, body["transfer"]["state"]), (200, "cancelled"))
                with later(8):
                    self.assertEqual(lifecycle.settle_due(), {})
                self.assertEqual(self.roles(), {self.owner: "owner", self.staff: "staff"})

    def test_only_an_active_staff_member_can_receive_and_only_they_can_accept(self):
        owner_member = str(BusinessMembership.objects.get(account_id=self.owner).id)
        self.assertEqual(self.offer(member=owner_member)[1]["code"], "transfer_target")
        self.assertEqual(self.offer(member=str(uuid4()))[0], 404)
        self.assertEqual(self.offer(actor=self.staff)[0], 404, "staff cannot offer")
        self.offer()
        self.assertEqual(self.offer()[1]["code"], "transfer_open")
        other = self.add_staff(self.owner, self.bid, label="Baker")
        self.assertEqual(self.accept(actor=other)[0], 404)
        self.assertEqual(self.call("transfer_get", {"business_id": self.bid}, actor=other)[1], {"transfer": None})
        self.assertEqual(self.call("transfer_cancel", {"business_id": self.bid}, actor=other)[0], 404)
        self.assertEqual(self.call("transfer_get", {"business_id": self.bid}, actor=uuid4())[0], 404)

    def test_an_unanswered_offer_lapses(self):
        self.offer()
        with later(limits.TRANSFER_OFFER_TTL.days):
            self.assertEqual(lifecycle.settle_due(), {"lapsed": 1})
        self.assertEqual(self.call("transfer_get", {"business_id": self.bid}, actor=self.owner)[1], {"transfer": None})

    def test_a_recipient_who_left_during_the_window_receives_nothing(self):
        self.offer(), self.accept()
        self.call("member_leave", {"business_id": self.bid}, actor=self.staff)
        with later(8):
            self.assertEqual(lifecycle.settle_due(), {"cancelled": 1})
        self.assertEqual(self.roles(), {self.owner: "owner"})


class ClosureTests(ListingBase):
    def setUp(self):
        super().setUp()
        self.owner, self.bid = self.make_business()

    def close(self, proof="default", actor=None):
        return self.call("business_close", {"business_id": self.bid}, actor=actor or self.owner,
                         step_up=close_proof(self.bid) if proof == "default" else proof)

    def reopen(self):
        return self.call("business_reopen", {"business_id": self.bid}, actor=self.owner, step_up=close_proof(self.bid))

    def test_closing_needs_step_up_and_hides_the_listing_at_once(self):
        self.assertEqual(BusinessListing.objects.count(), 1)
        self.assertEqual(self.close(proof=None)[1]["code"], "step_up_required")
        staff = self.add_staff(self.owner, self.bid)
        self.assertEqual(self.close(actor=staff)[0], 404)
        status, body = self.close()
        self.assertEqual((status, body["state"], body["reopen_allowed"]), (200, "closed", True))
        self.assertEqual(BusinessListing.objects.count(), 0)
        self.assertEqual(self.public("public_detail", {"business_id": self.bid})[0], 404)
        self.assertEqual(self.close()[1]["code"], "business_closed")

    def test_reopening_inside_the_window_restores_the_listing_and_later_it_is_refused(self):
        self.close()
        status, body = self.reopen()
        self.assertEqual((status, body["state"]), (200, "verified"))
        self.assertEqual(BusinessListing.objects.count(), 1, "the owner's listing intent is kept")
        self.close()
        with later(limits.CLOSURE_REVERSIBLE_WINDOW.days):
            self.assertEqual(self.reopen()[1]["code"], "reopen_expired")
        self.assertEqual(Business.objects.get(pk=self.bid).state, "closed")

    def test_closing_cancels_an_open_transfer(self):
        staff = self.add_staff(self.owner, self.bid)
        member = str(BusinessMembership.objects.get(account_id=staff).id)
        self.call("transfer_offer", {"business_id": self.bid, "member_id": member}, actor=self.owner,
                  step_up=transfer_proof(self.bid))
        self.close()
        self.assertEqual(OwnershipTransfer.objects.get().state, "cancelled")

    def thread(self):
        customer = uuid4()
        status, body = self.call("inquiry_create", {"business_id": self.bid, "subject_code": "general",
                                                    "body": "Are you open on Sunday?"}, actor=customer)
        self.assertEqual(status, 201, body)
        return customer, body["id"]

    def test_conversations_become_read_only_and_are_deleted_after_the_retention_window(self):
        customer, thread = self.thread()
        self.close()
        status, body = self.call("inquiry_message_customer", {"thread_id": thread, "body": "Hello?"}, actor=customer)
        self.assertEqual((status, body["code"]), (409, "thread_closed"))
        self.assertEqual(self.call("inquiry_get_mine", {"thread_id": thread}, actor=customer)[0], 200, "still readable")
        out = StringIO()
        call_command("settle_business_lifecycle", stdout=out)
        self.assertIn("due_for_purge=0", out.getvalue())
        with patch("service.lifecycle.timezone.now",
                   return_value=timezone.now() + limits.CLOSED_INQUIRY_RETENTION + timedelta(minutes=1)):
            self.assertEqual(lifecycle.purge_closed_inquiries(), [self.bid], "a dry run deletes nothing")
            self.assertEqual(InquiryThread.objects.count(), 1)
            self.assertEqual(lifecycle.purge_closed_inquiries(apply=True), [self.bid])
            self.assertEqual(lifecycle.purge_closed_inquiries(apply=True), [], "once only")
        self.assertEqual((InquiryThread.objects.count(), InquiryMessage.objects.count()), (0, 0))
        self.assertIsNotNone(BusinessClosure.objects.get().inquiries_purged_at)
        self.assertTrue(AuditEvent.objects.filter(kind="business.inquiries_purged").exists())

    def test_a_reopened_business_keeps_its_conversations(self):
        self.thread()
        self.close()
        self.reopen()
        with patch("service.lifecycle.timezone.now",
                   return_value=timezone.now() + limits.CLOSED_INQUIRY_RETENTION + timedelta(days=1)):
            self.assertEqual(lifecycle.purge_closed_inquiries(apply=True), [])
        self.assertEqual(InquiryThread.objects.count(), 1)


class WindowConfigurationTests(ListingBase):
    def test_windows_never_fall_below_a_day(self):
        with patch.dict("os.environ", {"KOLOVIBE_BUSINESS_TRANSFER_CANCEL_DAYS": "0"}):
            self.assertEqual(service_settings._days("KOLOVIBE_BUSINESS_TRANSFER_CANCEL_DAYS", 7), 1)
        self.assertEqual((limits.TRANSFER_CANCELLATION_WINDOW, limits.CLOSURE_REVERSIBLE_WINDOW,
                          limits.CLOSED_INQUIRY_RETENTION), (timedelta(days=7), timedelta(days=14), timedelta(days=90)))
