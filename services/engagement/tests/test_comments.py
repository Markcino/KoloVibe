"""FP-CM comments in Engagement (CM-R-001 to CM-R-018, Engagement-owned parts)."""
import json
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.utils import timezone

from service import comments, privacy
from service.models import Comment, CommentAuthor, CommentBlock, CommentConfiguration, VideoCommentSettings

VIDEO = {"video_id": str(uuid.uuid4()), "creator_id": str(uuid.uuid4())}


def actor(name="Viewer", creator_id=None, role="viewer", **fields):
    return {"account_id": str(uuid.uuid4()), "role": role, "display_name": name, "avatar_id": None,
            "email_verified": True,
            "mfa_verified": False, "creator_id": creator_id, "posting_allowed": True, **fields}


class CommentBase(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        CommentConfiguration.objects.create(pk=1, per_video_flood_limit=100, retention_policy_id=uuid.uuid4())
        self.viewer, self.other = actor("Ama"), actor("Kofi")
        self.owner = actor("Creator", creator_id=VIDEO["creator_id"], role="creator")
        # SQLite cannot hold the infrastructure-owned outbox, so the domain facts are captured here.
        self.facts = self.enterContext(patch("service.events.record_domain_event"))

    def call(self, operation, who, data=None, video=VIDEO, key=None, caller="gateway"):
        envelope = {"operation": operation, "actor": who, "data": data or {}}
        if video is not None and comments.OPERATIONS[operation][1]:
            envelope["video"] = video
        if comments.OPERATIONS[operation][2]:
            envelope["idempotency_key"] = key or uuid.uuid4().hex
        request = self.factory.post("/internal/engagement/comments", json.dumps(envelope),
                                    content_type="application/json")
        request.service_caller = caller
        response = comments.comments_api(request)
        return response.status_code, (json.loads(response.content) if response.content else None)

    def post(self, who=None, text="Great video", **fields):
        status, body = self.call("post", who or self.viewer, {"text": text}, **fields)
        self.assertEqual(status, 202, body)
        return body


class CommentTests(CommentBase):
    def test_the_author_shows_the_photo_id_reported_at_their_latest_comment(self):
        first, second = str(uuid.uuid4()), str(uuid.uuid4())
        self.viewer["avatar_id"] = first
        self.assertEqual(self.post()["author"]["avatar_asset_id"], first)
        self.viewer["avatar_id"] = second
        self.post(text="Again")
        authors = {item["author"]["avatar_asset_id"] for item in self.call("list", self.other)[1]["items"]}
        self.assertEqual(authors, {second})  # one face per author, refreshed by the newest comment
        self.viewer["avatar_id"] = None
        self.post(text="Photo removed")
        self.assertIsNone(CommentAuthor.objects.get(account_id=self.viewer["account_id"]).avatar_id)
        self.viewer["avatar_id"] = "not-a-uuid"
        self.assertEqual(self.call("post", self.viewer, {"text": "x"})[0], 400)

    def test_the_owner_reads_video_settings_and_defaults_with_their_versions(self):
        status, read = self.call("settings_read", self.owner)
        self.assertEqual((status, read), (200, {"enabled": True, "pinned_comment_id": None, "word_list": [],
                                                 "version": 1}))
        self.assertEqual(self.call("settings_read", self.viewer)[0], 404)  # not the video's owner
        self.assertEqual(self.call("settings_read", self.owner, {"x": 1})[0], 400)
        changed = self.call("settings", self.owner, {"enabled": False, "word_list": ["spam"], "version": 1})[1]
        self.assertEqual(changed, {"enabled": False, "pinned_comment_id": None, "word_list": ["spam"], "version": 2})
        self.assertEqual(self.call("settings_read", self.owner)[1], changed)
        self.assertEqual(self.call("settings", self.owner, {"enabled": True, "version": 1})[1]["code"],
                         "version_conflict")
        self.assertEqual(self.call("defaults_read", self.owner)[1], {"default_mode": "open", "word_list": [],
                                                                     "version": 1})
        self.assertEqual(self.call("defaults_read", self.viewer)[1]["code"], "creator_required")
        saved = self.call("defaults", self.owner, {"default_mode": "disabled", "word_list": ["x"], "version": 1})[1]
        self.assertEqual(self.call("defaults_read", self.owner)[1], saved)
        self.assertEqual(saved["version"], 2)

    def test_post_and_list_with_a_public_author_and_no_account_id(self):
        body = self.post(text="  Hello\u0000 <b>world</b>  ")
        self.assertEqual(body["text"], "Hello <b>world</b>")  # plain text, stored literally, never rendered
        self.assertEqual(comments.clean_text("a\u202eb\u200bc\u2066d"), "abcd")  # no bidi or zero-width tricks
        self.assertEqual(body["state"], "published")
        self.assertNotIn(self.viewer["account_id"], json.dumps(body))
        status, page = self.call("list", self.other)
        self.assertEqual((status, [item["id"] for item in page["items"]]), (200, [body["id"]]))
        self.assertEqual(page["items"][0]["author"]["display_name"], "Ama")
        self.assertFalse(page["items"][0]["own"])  # the reader did not write it
        self.assertTrue(body["own"])
        self.assertTrue(self.call("list", self.viewer)[1]["items"][0]["own"])

    def test_writes_are_idempotent_by_key(self):
        first = self.call("post", self.viewer, {"text": "once"}, key="k")
        self.assertEqual(self.call("post", self.viewer, {"text": "once"}, key="k"), first)
        self.assertEqual(Comment.objects.count(), 1)
        status, error = self.call("post", self.viewer, {"text": "different"}, key="k")
        self.assertEqual((status, error["code"]), (409, "idempotency_conflict"))

    def test_posting_needs_a_verified_unrestricted_account_valid_text_and_configuration(self):
        self.assertEqual(self.call("post", actor(email_verified=False), {"text": "x"})[1]["code"],
                         "verified_email_required")
        self.assertEqual(self.call("post", actor(posting_allowed=False), {"text": "x"})[1]["code"],
                         "posting_restricted")
        for text in ("", "   ", "x" * 501, 5):
            self.assertEqual(self.call("post", self.viewer, {"text": text})[0], 400, text)
        CommentConfiguration.objects.all().delete()
        status, error = self.call("post", self.viewer, {"text": "x"})
        self.assertEqual((status, error["code"]), (503, "comments_not_configured"))

    def test_rate_limits_answer_429_with_retry_after(self):
        for _ in range(comments.rate_per_minute()):
            self.post()
        request_status, error = self.call("post", self.viewer, {"text": "one more"})
        self.assertEqual((request_status, error["code"]), (429, "rate_limited"))
        CommentConfiguration.objects.filter(pk=1).update(per_video_flood_limit=comments.rate_per_minute())
        self.assertEqual(self.call("post", self.other, {"text": "flood"})[1]["code"], "video_flood_limited")

    def test_replies_are_one_level_deep(self):
        parent = self.post()
        status, reply = self.call("reply", self.other, {"comment_id": parent["id"], "text": "Agreed"})
        self.assertEqual((status, reply["parent_id"]), (202, parent["id"]))
        status, nested = self.call("reply", self.viewer, {"comment_id": reply["id"], "text": "Thanks"})
        self.assertEqual(nested["parent_id"], parent["id"])
        page = self.call("list", self.other)[1]
        self.assertEqual(page["items"][0]["visible_reply_count"], 2)
        replies = self.call("replies", self.other, {"comment_id": parent["id"]})[1]
        self.assertEqual(len(replies["items"]), 2)

    def test_edit_within_the_window_with_version_and_history_for_moderators_only(self):
        body = self.post(text="first")
        status, edited = self.call("edit", self.viewer, {"comment_id": body["id"], "text": "second", "version": 1})
        self.assertEqual((status, edited["text"], edited["version"]), (200, "second", 2))
        self.assertEqual(self.call("edit", self.viewer, {"comment_id": body["id"], "text": "x", "version": 1})[1]
                         ["code"], "version_conflict")
        self.assertEqual(self.call("edit", self.other, {"comment_id": body["id"], "text": "x", "version": 2})[0], 404)
        self.assertEqual(Comment.objects.get().history[0]["text"], "first")
        later = timezone.now() + comments.edit_window() + timedelta(minutes=1)
        with patch("django.utils.timezone.now", return_value=later):
            self.assertEqual(self.call("edit", self.viewer, {"comment_id": body["id"], "text": "x", "version": 2})[1]
                             ["code"], "edit_window_closed")

    def test_deleted_parent_keeps_its_replies_under_a_placeholder(self):
        parent = self.post(text="parent")
        self.call("reply", self.other, {"comment_id": parent["id"], "text": "reply"})
        self.assertEqual(self.call("delete", self.viewer, {"comment_id": parent["id"]})[0], 204)
        item = self.call("list", self.other)[1]["items"][0]
        self.assertEqual((item["state"], item["text"], item["author"], item["removal_source"]),
                         ("deleted", None, None, "author"))
        self.assertIsNone(Comment.objects.get(pk=parent["id"]).text)
        lone = self.post(text="lonely")
        self.call("delete", self.viewer, {"comment_id": lone["id"]})
        self.assertNotIn(lone["id"], [i["id"] for i in self.call("list", self.other)[1]["items"]])

    def test_creator_controls_off_remove_pin_word_list_and_release(self):
        body = self.post(text="nice")
        self.assertFalse(self.call("list", self.other)[1]["comments_off"])
        status, settings = self.call("settings", self.owner, {"enabled": False})
        self.assertEqual((status, settings["enabled"]), (200, False))
        self.assertEqual(self.call("list", self.other)[1], {"items": [], "next_cursor": None, "comments_off": True})
        self.assertEqual(self.call("post", self.other, {"text": "x"})[1]["code"], "comments_off")
        self.assertEqual(self.call("settings", self.viewer, {"enabled": True})[0], 404)  # not the video's owner
        self.call("settings", self.owner, {"enabled": True, "word_list": ["Spam"]})
        version = VideoCommentSettings.objects.get().version
        status, pinned = self.call("pin", self.owner, {"comment_id": body["id"], "version": version})
        self.assertEqual((status, pinned["comment_id"]), (200, body["id"]))
        held = self.post(who=self.other, text="buy SPAM now")
        self.assertEqual(held["state"], "held")
        self.assertNotIn(held["id"], [i["id"] for i in self.call("list", actor())[1]["items"]])
        self.assertIn(held["id"], [i["id"] for i in self.call("list", self.other)[1]["items"]])  # its author
        self.assertEqual([i["id"] for i in self.call("held", self.owner)[1]["items"]], [held["id"]])
        first = self.call("list", actor())[1]["items"][0]
        self.assertEqual((first["id"], first["pinned"]), (body["id"], True))
        # The pin counts toward the first page: a page never exceeds the requested limit (contract maxItems 50).
        self.post(who=actor(), text="another")
        page = self.call("list", actor(), {"limit": 2})[1]
        self.assertEqual((len(page["items"]), page["items"][0]["id"]), (2, body["id"]))
        status, released = self.call("release", self.owner, {"comment_id": held["id"], "version": 1})
        self.assertEqual((status, released["state"]), (200, "published"))
        self.assertEqual(self.call("creator_remove", self.owner, {"comment_id": body["id"]})[0], 204)
        removed = Comment.objects.get(pk=body["id"])
        self.assertEqual((removed.state, removed.removal_source, removed.text), ("removed", "creator", None))
        mine = [i for i in self.call("list", self.viewer)[1]["items"] if i["id"] == body["id"]][0]
        self.assertEqual((mine["removal_source"], mine["appeal_allowed"], mine["pinned"]), ("creator", False, False))

    def test_blocks_hide_both_directions_and_stop_replies(self):
        mine = self.post(text="mine")
        theirs = self.post(who=self.other, text="theirs")
        public = CommentAuthor.objects.get(account_id=self.other["account_id"]).public_id
        status, receipt = self.call("block", self.viewer, {"account_id": str(public)})
        self.assertEqual((status, receipt["account_id"]), (202, str(public)))
        self.assertEqual([i["id"] for i in self.call("list", self.viewer)[1]["items"]], [mine["id"]])
        self.assertEqual([i["id"] for i in self.call("list", self.other)[1]["items"]], [theirs["id"]])
        self.assertEqual(self.call("reply", self.other, {"comment_id": mine["id"], "text": "hi"})[0], 404)
        listing = self.call("blocks", self.viewer)[1]
        self.assertEqual(listing, {"items": [{"account_id": str(public), "display_name": "Kofi",
                                              "created_at": receipt["created_at"]}], "next_cursor": None})
        third = actor("Esi")
        self.post(who=third, text="third")
        self.call("block", self.viewer, {"account_id": str(CommentAuthor.objects.get(
            account_id=third["account_id"]).public_id)})
        first = self.call("blocks", self.viewer, {"limit": 1})[1]
        self.assertEqual(len(first["items"]), 1)
        rest = self.call("blocks", self.viewer, {"limit": 1, "cursor": first["next_cursor"]})[1]
        self.assertEqual((len(rest["items"]), rest["next_cursor"]), (1, None))
        self.assertNotEqual(first["items"][0]["account_id"], rest["items"][0]["account_id"])
        self.assertEqual(self.call("blocks", self.other, {"cursor": first["next_cursor"]})[1]["code"],
                         "invalid_cursor")  # a cursor is bound to its account
        self.assertEqual(self.call("blocks", self.viewer, {"limit": 101})[0], 400)
        self.call("unblock", self.viewer, {"account_id": rest["items"][0]["account_id"]})
        self.call("unblock", self.viewer, {"account_id": first["items"][0]["account_id"]})
        self.call("block", self.viewer, {"account_id": str(public)})
        self.assertEqual(self.call("unblock", self.viewer, {"account_id": str(public)})[0], 204)
        self.assertEqual(self.call("block", self.viewer, {"account_id": str(
            CommentAuthor.objects.get(account_id=self.viewer["account_id"]).public_id)})[1]["code"],
            "cannot_block_self")

    def test_pagination_newest_and_top_is_stable_and_bound_to_the_viewer(self):
        now = timezone.now()
        made = []
        for minute in range(5):
            with patch("django.utils.timezone.now", return_value=now - timedelta(minutes=minute)):
                made.append(self.post(who=actor(), text=f"c{minute}")["id"])
        page = self.call("list", self.viewer, {"limit": 2})[1]
        seen = [i["id"] for i in page["items"]]
        while page["next_cursor"]:
            page = self.call("list", self.viewer, {"limit": 2, "cursor": page["next_cursor"]})[1]
            seen += [i["id"] for i in page["items"]]
        self.assertEqual(seen, made)
        cursor = self.call("list", self.viewer, {"limit": 2})[1]["next_cursor"]
        self.assertEqual(self.call("list", self.other, {"limit": 2, "cursor": cursor})[0], 400)
        self.call("reply", self.other, {"comment_id": made[3], "text": "reply"})
        top = self.call("list", self.viewer, {"order": "top", "limit": 2})[1]
        self.assertEqual(top["items"][0]["id"], made[3])
        rest = self.call("list", self.viewer, {"order": "top", "limit": 10, "cursor": top["next_cursor"]})[1]
        self.assertEqual(len(top["items"]) + len(rest["items"]), 5)

    def test_only_the_gateway_may_call_and_only_moderation_reads_restricted_context(self):
        self.assertEqual(self.call("list", self.viewer, caller="moderation")[0], 403)
        body = self.post()
        request = self.factory.post("/x", b"", content_type="application/json")
        request.service_caller = "moderation"
        response = comments.moderation_comment(request, uuid.UUID(body["id"]))
        self.assertEqual(json.loads(response.content)["text"], "Great video")
        request.service_caller = "gateway"
        self.assertEqual(comments.moderation_comment(request, uuid.UUID(body["id"])).status_code, 403)

    def moderate(self, comment_id, operation, **data):
        request = self.factory.post("/x", json.dumps({"operation": operation, "data": data}),
                                    content_type="application/json")
        request.service_caller = "moderation"
        response = comments.moderation_comment(request, uuid.UUID(comment_id))
        return response.status_code, json.loads(response.content)

    def test_the_author_account_goes_to_moderation_only_and_never_in_the_comment_view(self):
        body = self.post()
        self.assertEqual(self.moderate(body["id"], "author"),
                         (200, {"author_account_id": self.viewer["account_id"]}))
        self.assertNotIn(self.viewer["account_id"], json.dumps(self.moderate(body["id"], "read")[1]))
        self.assertEqual(self.moderate(body["id"], "author", account_id=self.viewer["account_id"])[0], 400)
        Comment.objects.filter(pk=body["id"]).update(author_account_id=None)
        self.assertEqual(self.moderate(body["id"], "author")[1], {"author_account_id": None})

    def test_reportable_only_when_the_reporter_can_see_it_and_not_their_own(self):
        body = self.post()
        self.assertEqual(self.moderate(body["id"], "reportable", reporter_account_id=self.other["account_id"]),
                         (200, {"comment_id": body["id"], "video_id": VIDEO["video_id"], "version": 1}))
        self.assertEqual(self.moderate(body["id"], "reportable", reporter_account_id=self.viewer["account_id"])[1]
                         ["code"], "cannot_report_own")
        public = CommentAuthor.objects.get(account_id=self.viewer["account_id"]).public_id
        self.call("block", self.other, {"account_id": str(public)})
        self.assertEqual(self.moderate(body["id"], "reportable", reporter_account_id=self.other["account_id"])[0],
                         404)
        self.assertEqual(self.moderate(body["id"], "reportable", other=1)[0], 400)

    def test_platform_hide_remove_restore_are_idempotent_and_appealable_only_by_the_author(self):
        body = self.post()
        hide, remove, restore = (str(uuid.uuid4()) for _ in range(3))
        self.assertEqual(self.moderate(body["id"], "apply", action="hide", decision_id=hide)[1]["version"], 2)
        self.assertEqual(self.moderate(body["id"], "apply", action="hide", decision_id=hide)[1]["version"], 2)
        self.assertEqual(self.call("list", self.other)[1]["items"], [])  # hidden pending review
        self.assertEqual(self.moderate(body["id"], "apply", action="remove", decision_id=remove, version=1)[1]
                         ["code"], "version_conflict")
        self.assertEqual(self.moderate(body["id"], "apply", action="remove", decision_id=remove, version=2)[0], 200)
        mine = self.call("list", self.viewer)[1]["items"][0]
        self.assertEqual((mine["state"], mine["text"], mine["removal_source"], mine["appeal_allowed"],
                          mine["decision_id"]), ("removed", None, "platform", True, remove))
        self.assertEqual(self.call("edit", self.viewer, {"comment_id": body["id"], "text": "x", "version": 3})[1]
                         ["code"], "comment_not_editable")
        self.assertEqual(self.moderate(body["id"], "read")[1]["text"], "Great video")  # kept for the appeal
        self.assertEqual(self.moderate(body["id"], "apply", action="unhide", decision_id=str(uuid.uuid4()))[0], 200)
        self.assertEqual(self.call("list", self.other)[1]["items"], [])  # a dismissal never undoes a removal
        self.assertEqual(self.moderate(body["id"], "appealable", account_id=self.other["account_id"],
                                       decision_id=remove)[0], 404)
        self.assertEqual(self.moderate(body["id"], "appealable", account_id=self.viewer["account_id"],
                                       decision_id=remove)[0], 200)
        self.assertEqual(self.moderate(body["id"], "apply", action="restore", decision_id=restore,
                                       restores=hide)[1]["code"], "decision_not_current")
        self.assertEqual(self.moderate(body["id"], "apply", action="restore", decision_id=restore,
                                       restores=remove)[0], 200)
        self.assertEqual([i["text"] for i in self.call("list", self.other)[1]["items"]], ["Great video"])
        self.assertEqual(self.moderate(body["id"], "appealable", account_id=self.viewer["account_id"],
                                       decision_id=remove)[0], 404)
        self.call("delete", self.viewer, {"comment_id": body["id"]})
        self.assertEqual(self.moderate(body["id"], "apply", action="hide", decision_id=str(uuid.uuid4()))[1]
                         ["code"], "comment_not_moderatable")

    def test_configuration_needs_an_administrator_with_mfa_and_keeps_approved_values_fixed(self):
        admin = actor(role="administrator", mfa_verified=True)
        status, config = self.call("configuration", admin)
        self.assertEqual((status, config["max_length"], config["version"]), (200, 500, 1))
        self.assertEqual(self.call("configuration", actor(role="administrator"))[0], 403)
        body = {**config, "per_video_flood_limit": 30, "retention_policy_id": str(uuid.uuid4()),
                "reason_code": "owner_value_set"}
        status, saved = self.call("configure", admin, body)
        self.assertEqual((status, saved["per_video_flood_limit"], saved["version"]), (200, 30, 2))
        status, error = self.call("configure", admin, {**body, "version": 2, "rate_per_day": 1000})
        self.assertEqual((status, error["code"]), (409, "approved_value_fixed"))


class CommentNotificationFactTests(CommentBase):
    def facts_of(self, event_type):
        return [call.kwargs for call in self.facts.call_args_list if call.args == (event_type,)]

    def test_a_published_comment_records_one_ids_only_fact(self):
        from service.events import COMMENT_CREATED

        body = self.post(text="secret words")
        self.assertEqual(self.facts_of(COMMENT_CREATED), [{
            "aggregate_id": uuid.UUID(body["id"]), "aggregate_version": 1,
            "data": {"comment_id": body["id"], "video_id": VIDEO["video_id"], "parent_id": None}}])
        self.assertNotIn("secret", repr(self.facts.call_args_list))  # never the comment text

    def test_a_held_comment_notifies_only_when_released(self):
        from service.events import COMMENT_CREATED

        self.call("settings", self.owner, {"enabled": True, "word_list": ["spoiler"]})
        held = self.post(text="a spoiler here")
        self.assertEqual(held["state"], "held")
        self.assertEqual(self.facts_of(COMMENT_CREATED), [])
        self.assertEqual(self.call("release", self.owner, {"comment_id": held["id"], "version": 1})[0], 200)
        self.assertEqual([fact["aggregate_version"] for fact in self.facts_of(COMMENT_CREATED)], [2])

    def test_creator_removal_records_a_removed_fact(self):
        from service.events import COMMENT_REMOVED

        body = self.post()
        self.assertEqual(self.call("creator_remove", self.owner, {"comment_id": body["id"]})[0], 204)
        self.assertEqual([fact["data"]["reason_code"] for fact in self.facts_of(COMMENT_REMOVED)],
                         ["creator_removed"])


class CommentPrivacyTests(CommentBase):
    def test_erasure_leaves_placeholders_and_export_lists_own_comments(self):
        parent = self.post(text="mine")
        self.call("reply", self.other, {"comment_id": parent["id"], "text": "reply"})
        self.call("block", self.viewer, {"account_id": str(
            CommentAuthor.objects.get(account_id=self.other["account_id"]).public_id)})
        rows, _ = privacy._comment_rows(self.viewer["account_id"])
        self.assertEqual([row["text"] for row in rows], ["mine"])
        counts = privacy.erase_comments(self.viewer["account_id"])
        self.assertEqual(counts, {"comments": 1, "comment_blocks": 1})
        item = Comment.objects.get(pk=parent["id"])
        self.assertEqual((item.state, item.text, item.author_account_id), ("deleted", None, None))
        self.assertFalse(CommentAuthor.objects.filter(account_id=self.viewer["account_id"]).exists())
        self.assertFalse(CommentBlock.objects.exists())
        self.assertEqual(self.call("list", self.other)[1]["items"][0]["state"], "deleted")
