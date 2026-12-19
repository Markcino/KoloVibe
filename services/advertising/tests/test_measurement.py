"""#322 A5: impression and click measurement, invalid traffic, replay and consent (DEC-P2-27 O4 and O5)."""
from datetime import timedelta
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone

from service import delivery, flags
from service.models import AdDecision, AdEvent, AdEventRejection, FraudSignal

from .test_delivery import DELIVERY_POLICY, DeliveryTestCase, YAML, consenting, live

# Small test-only thresholds keep the rate tests short; the committed DEC-P2-30 P2 values are tested separately.
THRESHOLDS = {"max_impressions_per_account_hour": 2, "max_clicks_per_account_hour": 1,
              "automatic_account_penalty": False}
MEASURED = {**DELIVERY_POLICY, "invalid_traffic": THRESHOLDS}


@override_settings(ADVERTISING_POLICY=MEASURED)
class MeasurementTestCase(DeliveryTestCase):
    def setUp(self):
        super().setUp()
        self.campaign = self.active_campaign()

    def decide(self, actor=None, age_seconds=5):
        actor = actor or self.viewer
        with live(), consenting(actor):
            status, body = self.ask(actor=actor)
        assert status == 202, (status, body)
        # Let server time pass since the decision was issued (the viewability time is measured on the server).
        # The MAC binds the expiry, so a decision moved back in time carries the MAC the server would have issued.
        issued = timezone.now() - timedelta(seconds=age_seconds)
        expires = issued + timedelta(seconds=300)
        AdDecision.objects.filter(pk=body["decision_id"]).update(issued_at=issued, expires_at=expires)
        return {**body, "mac": delivery.mac(body["decision_id"], actor, expires)}

    def impression(self, body, actor=None, visible_ms=1000, mac=None):
        return self.call("ad_impression", {"decision_id": body["decision_id"], "mac": mac or body["mac"],
                                           "visible_ms": visible_ms}, actor=actor or self.viewer)

    def click(self, body, actor=None, mac=None):
        return self.call("ad_click", {"decision_id": body["decision_id"], "mac": mac or body["mac"]},
                         actor=actor or self.viewer)

    def event(self, body, kind="impression"):
        return AdEvent.objects.filter(decision_id=body["decision_id"], kind=kind).first()

    def rejections(self, reason):
        return sum(AdEventRejection.objects.filter(reason=reason).values_list("count", flat=True))


class ImpressionTests(MeasurementTestCase):
    def test_a_viewable_impression_is_valid_and_the_answer_is_always_an_empty_204(self):
        body = self.decide()
        with live(), consenting(self.viewer):
            self.assertEqual(self.impression(body), (204, None))
        event = self.event(body)
        self.assertEqual((event.outcome, event.reason_code, event.visible_ms), ("valid", "accepted", 1000))
        # DEC-P2-27 O4: a valid event is held for billable_hold_hours (24) before it can become billable.
        self.assertEqual(event.hold_until - event.received_at, timedelta(hours=24))

    def test_only_valid_events_carry_a_hold_and_the_database_enforces_it(self):
        from django.db import IntegrityError, transaction
        short = self.decide()
        with live(), consenting(self.viewer):
            self.impression(short, visible_ms=10)
        self.assertIsNone(self.event(short).hold_until)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AdEvent.objects.filter(pk=self.event(short).pk).update(hold_until=timezone.now())

    def test_below_one_second_or_faster_than_the_server_clock_is_invalid(self):
        short, quick = self.decide(), self.decide(age_seconds=0)
        with live(), consenting(self.viewer):
            self.assertEqual(self.impression(short, visible_ms=999), (204, None))
            self.assertEqual(self.impression(quick, visible_ms=5000), (204, None))
        self.assertEqual((self.event(short).outcome, self.event(short).reason_code), ("invalid", "below_viewability"))
        self.assertEqual((self.event(quick).outcome, self.event(quick).reason_code), ("invalid", "impossible_timing"))

    def test_replay_is_counted_never_stored_twice(self):
        body = self.decide()
        with live(), consenting(self.viewer):
            for _ in range(3):
                self.assertEqual(self.impression(body), (204, None))
        self.assertEqual(AdEvent.objects.filter(decision_id=body["decision_id"]).count(), 1)
        self.assertEqual(self.rejections("duplicate"), 2)

    def test_foreign_unknown_or_forged_reports_change_nothing_and_look_the_same(self):
        body = self.decide()
        other = uuid4()
        with live(), consenting(self.viewer, other):
            answers = [self.impression(body, actor=other), self.impression(body, mac="0" * 64),
                       self.impression({**body, "decision_id": str(uuid4())})]
        self.assertEqual(answers, [(204, None)] * 3)
        self.assertFalse(AdEvent.objects.exists())
        self.assertEqual(self.rejections("unknown_decision"), 3)

    def test_without_measurement_consent_nothing_is_recorded(self):
        body = self.decide()
        with live():
            self.assertEqual(self.impression(body), (204, None))  # no reader wired
            with consenting(self.viewer, purposes=("ads_delivery",)):
                self.assertEqual(self.impression(body), (204, None))
        self.assertFalse(AdEvent.objects.exists())
        self.assertEqual(self.rejections("no_consent"), 2)

    def test_an_expired_decision_is_counted_late(self):
        body = self.decide(age_seconds=400)
        with live(), consenting(self.viewer):
            self.assertEqual(self.impression(body), (204, None))
        self.assertFalse(AdEvent.objects.exists())
        self.assertEqual(self.rejections("expired"), 1)

    def test_while_the_flag_is_closed_nothing_is_recorded(self):
        body = self.decide()
        self.assertFalse(flags.LIVE_DELIVERY)
        with consenting(self.viewer):
            self.assertEqual(self.impression(body), (204, None))
        self.assertFalse(AdEvent.objects.exists())
        self.assertFalse(AdEventRejection.objects.exists())

    def test_malformed_reports_are_400(self):
        body = self.decide()
        for data in ({"decision_id": body["decision_id"], "mac": body["mac"]},
                     {"decision_id": body["decision_id"], "mac": body["mac"], "visible_ms": -1},
                     {"decision_id": body["decision_id"], "mac": body["mac"], "visible_ms": 1000, "outcome": "valid"},
                     {"decision_id": "x", "mac": body["mac"], "visible_ms": 1000}):
            with self.subTest(data=data), live(), consenting(self.viewer):
                self.assertEqual(self.call("ad_impression", data, actor=self.viewer)[0], 400)


class InvalidTrafficTests(MeasurementTestCase):
    def test_self_interaction_is_invalid_and_alerts_without_touching_the_account(self):
        body = self.decide()
        # The viewer joins the advertiser after the decision: the report is self-interaction.
        self.add_member(self.owner, self.org, "analyst", account=self.viewer)
        with live(), consenting(self.viewer), self.assertLogs("service.measurement", "WARNING") as logs:
            self.impression(body)
        self.assertEqual((self.event(body).outcome, self.event(body).reason_code), ("invalid", "self_interaction"))
        signal = FraudSignal.objects.get()
        self.assertEqual((signal.rule, signal.state, str(signal.campaign_id)),
                         ("self_interaction", "open", self.campaign["id"]))
        self.assertNotIn(str(self.viewer), logs.output[0])
        self.assertNotIn(body["mac"], logs.output[0])
        # No automatic penalty: the membership and further delivery to others are unchanged.
        self.assertEqual(self.call("advertiser_get", {"advertiser_id": self.org}, actor=self.viewer)[0], 200)

    def test_excess_per_account_rate_is_invalid_with_an_alert(self):
        bodies = [self.decide() for _ in range(3)]
        with live(), consenting(self.viewer):
            for body in bodies:
                self.impression(body)
        self.assertEqual([self.event(b).outcome for b in bodies], ["valid", "valid", "invalid"])
        self.assertEqual(self.event(bodies[2]).reason_code, "excess_rate")
        self.assertEqual(FraudSignal.objects.get().rule, "excess_rate")
        # No account penalty: another campaign is still served to the same account.
        self.active_campaign()
        with live(), consenting(self.viewer):
            self.assertEqual(self.ask()[0], 202)

    def test_without_configured_thresholds_every_otherwise_valid_event_is_held(self):
        broken = ({"max_impressions_per_account_hour": None, "max_clicks_per_account_hour": None,
                   "automatic_account_penalty": False},
                  {"max_impressions_per_account_hour": 30, "max_clicks_per_account_hour": 5},
                  {"max_impressions_per_account_hour": 30, "max_clicks_per_account_hour": 5,
                   "automatic_account_penalty": True},
                  None)
        for block in broken:
            body = self.decide()
            policy = {**DELIVERY_POLICY, "invalid_traffic": block} if block is not None else DELIVERY_POLICY
            with self.subTest(block=block), override_settings(ADVERTISING_POLICY=policy):
                with live(), consenting(self.viewer):
                    self.impression(body)
                self.assertEqual((self.event(body).outcome, self.event(body).reason_code),
                                 ("held", "thresholds_unavailable"))
            AdEvent.objects.filter(decision_id=body["decision_id"]).delete()
            AdDecision.objects.filter(pk=body["decision_id"]).delete()


COMMITTED = {**DELIVERY_POLICY, "invalid_traffic": YAML["advertising"]["invalid_traffic"]}


@override_settings(ADVERTISING_POLICY=COMMITTED)
class CommittedThresholdTests(MeasurementTestCase):
    """DEC-P2-30 P2: more than 30 impressions or 5 clicks per account per hour are invalid, with an alert for staff
    review and no automatic account penalty. Earlier events are placed directly: delivery caps decisions per campaign."""

    def test_the_live_keys_carry_exactly_the_owner_approved_p2_values(self):
        approved = YAML["dec_p2_30"]["advertising_invalid_traffic"]
        self.assertEqual(YAML["advertising"]["invalid_traffic"], approved)
        self.assertEqual(approved, {"max_impressions_per_account_hour": 30, "max_clicks_per_account_hour": 5,
                                    "automatic_account_penalty": False})

    def earlier(self, kind, count):
        decision = AdDecision.objects.first()
        now = timezone.now()
        for _ in range(count):
            other = AdDecision.objects.create(account_id=self.viewer, campaign=decision.campaign,
                                              creative_version=decision.creative_version,
                                              placement_id=decision.placement_id, placement_key="feed_native",
                                              issued_at=now - timedelta(minutes=30),
                                              expires_at=now - timedelta(minutes=25))
            AdEvent.objects.create(decision=other, kind=kind, received_at=now - timedelta(minutes=29),
                                   outcome="invalid", reason_code="below_viewability")

    def test_the_thirty_first_impression_in_an_hour_is_invalid_and_alerts(self):
        under, over = self.decide(), self.decide()
        self.earlier("impression", 29)
        with live(), consenting(self.viewer):
            self.impression(under)  # the 30th: still within the threshold
            self.impression(over)   # the 31st
        self.assertEqual((self.event(under).outcome, self.event(under).reason_code), ("valid", "accepted"))
        self.assertEqual((self.event(over).outcome, self.event(over).reason_code), ("invalid", "excess_rate"))
        self.assertIsNone(self.event(over).hold_until)  # never billable
        signal = FraudSignal.objects.get()
        self.assertEqual((signal.rule, signal.state, signal.event_id), ("excess_rate", "open", self.event(over).id))
        # No automatic penalty: the account is still served (a fresh campaign, as this one's caps are spent).
        self.active_campaign()
        with live(), consenting(self.viewer):
            self.assertEqual(self.ask()[0], 202)

    def test_the_sixth_click_in_an_hour_is_invalid(self):
        body = self.decide()
        with live(), consenting(self.viewer):
            self.impression(body)
        AdEvent.objects.filter(decision_id=body["decision_id"]).update(
            received_at=timezone.now() - timedelta(seconds=1))
        self.earlier("click", 5)
        with live(), consenting(self.viewer):
            self.assertEqual(self.click(body)[0], 202)
        self.assertEqual((self.event(body, "click").outcome, self.event(body, "click").reason_code),
                         ("invalid", "excess_rate"))


class ClickTests(MeasurementTestCase):
    def valid_impression(self, body):
        with live(), consenting(self.viewer):
            self.impression(body)
        AdEvent.objects.filter(decision_id=body["decision_id"]).update(
            received_at=timezone.now() - timedelta(seconds=1))

    def test_a_click_after_dwell_is_valid_and_returns_the_stored_destination(self):
        body = self.decide()
        self.valid_impression(body)
        with live(), consenting(self.viewer):
            status, answer = self.click(body)
        self.assertEqual(status, 202)
        version = AdDecision.objects.get(pk=body["decision_id"]).creative_version
        self.assertEqual(answer, {"decision_id": body["decision_id"], "accepted": True,
                                  "destination": {"kind": "business_listing", "ref": version.destination_ref}})
        self.assertEqual(self.event(body, "click").outcome, "valid")

    def test_click_without_a_valid_impression_or_before_dwell_is_invalid_with_the_same_answer(self):
        none, early = self.decide(), self.decide()
        with live(), consenting(self.viewer):
            self.impression(early)  # just now: under 500 ms ago
            first, second = self.click(none), self.click(early)
        self.assertEqual((first[0], second[0]), (202, 202))
        self.assertEqual(set(first[1]), set(second[1]))
        self.assertEqual(self.event(none, "click").reason_code, "click_without_impression")
        self.assertEqual(self.event(early, "click").reason_code, "click_before_dwell")

    def test_a_repeat_click_returns_the_same_destination_without_a_new_event(self):
        body = self.decide()
        self.valid_impression(body)
        with live(), consenting(self.viewer):
            first, again = self.click(body), self.click(body)
        self.assertEqual(first, again)
        self.assertEqual(AdEvent.objects.filter(decision_id=body["decision_id"], kind="click").count(), 1)
        self.assertEqual(self.rejections("duplicate"), 1)

    def test_foreign_or_forged_click_is_404_and_closed_flag_is_404(self):
        body = self.decide()
        with live(), consenting(self.viewer):
            self.assertEqual(self.click(body, actor=uuid4())[0], 404)
            self.assertEqual(self.click(body, mac="f" * 64)[0], 404)
        with consenting(self.viewer):
            self.assertEqual(self.click(body)[0], 404)
        self.assertFalse(AdEvent.objects.filter(kind="click").exists())

    def test_without_measurement_consent_the_destination_is_returned_but_nothing_recorded(self):
        body = self.decide()
        with live():
            status, answer = self.click(body)
        self.assertEqual((status, answer["accepted"]), (202, True))
        self.assertFalse(AdEvent.objects.exists())

    def test_click_rate_is_bounded(self):
        bodies = [self.decide(), self.decide()]
        for body in bodies:
            self.valid_impression(body)
        with live(), consenting(self.viewer):
            for body in bodies:
                self.click(body)
        self.assertEqual([self.event(b, "click").outcome for b in bodies], ["valid", "invalid"])


class ReplayKeyTests(MeasurementTestCase):
    def test_the_same_idempotency_key_replays_and_a_different_body_conflicts(self):
        body = self.decide()
        data = {"decision_id": body["decision_id"], "mac": body["mac"], "visible_ms": 1000}
        with live(), consenting(self.viewer):
            first = self.call("ad_impression", data, actor=self.viewer, key="impression-key-00001")
            again = self.call("ad_impression", data, actor=self.viewer, key="impression-key-00001")
            changed = self.call("ad_impression", {**data, "visible_ms": 2000}, actor=self.viewer,
                                key="impression-key-00001")
        self.assertEqual((first, again), ((204, None), (204, None)))
        self.assertEqual(changed[0], 409)
        self.assertEqual(AdEvent.objects.count(), 1)



class MeasurementPrivacyTests(MeasurementTestCase):
    def test_export_lists_events_and_erasure_keeps_them_as_unlinked_delivery_facts(self):
        from service import privacy
        body = self.decide()
        with live(), consenting(self.viewer):
            self.impression(body)
        payload = {"request_id": str(uuid4()), "account_id": str(self.viewer), "service": "advertising"}
        rows, _ = privacy._rows(AdEvent.objects.filter(decision__account_id=self.viewer),
                                ("id", "decision_id", "kind", "received_at", "outcome"))
        self.assertEqual([(r["kind"], r["outcome"]) for r in rows], [("impression", "valid")])
        self.assertTrue(privacy.export(str(uuid4()), payload))
        self.assertTrue(privacy.erase(str(uuid4()), {**payload, "request_id": str(uuid4())}))
        self.assertEqual(AdEvent.objects.count(), 1)
        self.assertFalse(AdEvent.objects.filter(decision__account_id=self.viewer).exists())
