"""FP-NT: Engagement answers Identity's recipient read from current state, ids only."""
import json
import uuid
from unittest.mock import patch

from django.test import RequestFactory, TestCase, override_settings

from service import events, notification_context as nc
from service.models import Comment, CommentBlock, CreatorFollow

CREATOR, CREATOR_ACCOUNT, VIDEO = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


class NotificationContextTests(TestCase):
    def setUp(self):
        self.facts = {}
        self.enterContext(patch.object(events, "published_fact", side_effect=lambda ident, kind: self.facts.get(
            (str(ident), kind))))
        self.creator = self.enterContext(patch.object(nc, "creator_account", return_value=CREATOR_ACCOUNT))

    def fact(self, kind, resource_key, resource, version=1, **data):
        ident = str(uuid.uuid4())
        self.facts[(ident, kind)] = {"aggregate_version": version, "data": {resource_key: str(resource), **data}}
        return ident

    def comment(self, **fields):
        text = None if fields.get("state") in (Comment.State.REMOVED, Comment.State.DELETED) else "private words"
        return Comment.objects.create(video_id=VIDEO, video_creator_id=CREATOR, author_account_id=uuid.uuid4(),
                                      text=text, **fields)

    def ask(self, resource, body, caller="identity", query=""):
        request = RequestFactory().post("/internal/engagement/notification-context/x" + query, json.dumps(body),
                                        content_type="application/json")
        request.service_caller = caller
        response = nc.notification_context(request, resource)
        return response.status_code, json.loads(response.content), response

    def body(self, ident, kind, version=1, cursor=None):
        return {"event_id": ident, "event_type": kind, "aggregate_version": version, "cursor": cursor}

    def recipients(self, resource, ident, kind):
        status, answer, _ = self.ask(resource, self.body(ident, kind))
        self.assertEqual(status, 200, answer)
        return answer

    def test_a_reply_notifies_the_creator_and_the_parent_author_without_text(self):
        parent = self.comment()
        reply = self.comment(parent=parent)
        ident = self.fact(events.COMMENT_CREATED, "comment_id", reply.id)
        answer = self.recipients(reply.id, ident, events.COMMENT_CREATED)
        self.assertEqual([row["account_id"] for row in answer["recipient_page"]],
                         [str(CREATOR_ACCOUNT), str(parent.author_account_id)])
        self.assertEqual(answer["recipient_page"][0], {
            "account_id": str(CREATOR_ACCOUNT), "category": "activity", "template_key": "NT-CM",
            "target": {"type": "comment", "id": str(reply.id), "context": {"video_id": str(VIDEO)}}})
        self.assertEqual((answer["next_cursor"], answer["aggregate_version"]), (None, 1))
        self.assertNotIn("private", json.dumps(answer))

    def test_self_duplicates_blocks_and_invisible_comments_notify_nobody(self):
        own = Comment.objects.create(video_id=VIDEO, video_creator_id=CREATOR, author_account_id=CREATOR_ACCOUNT,
                                     text="mine")
        reply = Comment.objects.create(video_id=VIDEO, video_creator_id=CREATOR, author_account_id=CREATOR_ACCOUNT,
                                       parent=own, text="also mine")
        ident = self.fact(events.COMMENT_CREATED, "comment_id", reply.id)
        self.assertEqual(self.recipients(reply.id, ident, events.COMMENT_CREATED)["recipient_page"], [])
        blocked = self.comment()
        CommentBlock.objects.create(blocker_account_id=CREATOR_ACCOUNT, blocked_account_id=blocked.author_account_id)
        ident = self.fact(events.COMMENT_CREATED, "comment_id", blocked.id)
        self.assertEqual(self.recipients(blocked.id, ident, events.COMMENT_CREATED)["recipient_page"], [])
        for fields in ({"state": Comment.State.HELD}, {"platform_hidden": True},
                       {"removal_source": "platform"}, {"state": Comment.State.DELETED}):
            item = self.comment(**fields)
            ident = self.fact(events.COMMENT_CREATED, "comment_id", item.id)
            self.assertEqual(self.recipients(item.id, ident, events.COMMENT_CREATED)["recipient_page"], [], fields)

    def test_removal_tells_the_author_only_while_it_stays_removed(self):
        removed = self.comment(state=Comment.State.REMOVED)
        ident = self.fact(events.COMMENT_REMOVED, "comment_id", removed.id, version=2)
        status, answer, _ = self.ask(removed.id, self.body(ident, events.COMMENT_REMOVED, version=2))
        self.assertEqual([row["account_id"] for row in answer["recipient_page"]], [str(removed.author_account_id)])
        item = self.comment(removal_source="platform")  # a platform removal keeps the row, so an appeal can restore it
        ident = self.fact(events.COMMENT_REMOVED, "comment_id", item.id)
        self.assertEqual(len(self.recipients(item.id, ident, events.COMMENT_REMOVED)["recipient_page"]), 1)
        item.removal_source = ""
        item.save()
        status, answer, _ = self.ask(item.id, self.body(ident, events.COMMENT_REMOVED))
        self.assertEqual((status, answer["recipient_page"]), (200, []))

    def test_a_follow_notifies_the_creator_until_it_is_undone(self):
        follower = uuid.uuid4()
        CreatorFollow.objects.create(creator_id=CREATOR, account_id=follower)
        ident = self.fact(events.FOLLOW_CREATED, "creator_id", CREATOR, follower_id=str(follower))
        page = self.recipients(CREATOR, ident, events.FOLLOW_CREATED)["recipient_page"]
        self.assertEqual(page, [{"account_id": str(CREATOR_ACCOUNT), "category": "activity",
                                 "template_key": "NT-EN-FOLLOW",
                                 "target": {"type": "creator", "id": str(CREATOR), "context": {}}}])
        CreatorFollow.objects.all().delete()
        self.assertEqual(self.recipients(CREATOR, ident, events.FOLLOW_CREATED)["recipient_page"], [])

    def test_only_identity_with_a_real_matching_fact_and_version(self):
        item = self.comment()
        ident = self.fact(events.COMMENT_CREATED, "comment_id", item.id)
        good = self.body(ident, events.COMMENT_CREATED)
        self.assertEqual(self.ask(item.id, good, caller="gateway")[0], 403)
        self.assertEqual(self.ask(uuid.uuid4(), good)[0], 404)  # the fact names another resource
        self.assertEqual(self.ask(item.id, self.body(str(uuid.uuid4()), events.COMMENT_CREATED))[0], 404)
        self.assertEqual(self.ask(item.id, self.body(ident, events.COMMENT_REMOVED))[0], 404)  # wrong type
        self.assertEqual(self.ask(item.id, self.body(ident, events.COMMENT_CREATED, version=2))[0], 409)
        for bad in ({**good, "cursor": "next"}, {**good, "aggregate_version": True}, {**good, "extra": 1},
                    {**good, "event_type": "privacy.erasure_requested"}, {**good, "event_id": "nope"}, []):
            self.assertEqual(self.ask(item.id, bad)[0], 400, bad)
        self.assertEqual(self.ask(item.id, good, query="?a=1")[0], 400)  # the query string is never signed
        status, _, response = self.ask(item.id, good)
        self.assertEqual(status, 200)
        self.assertIn("no-store", response["Cache-Control"])

    def test_an_unreachable_creators_service_answers_503_never_fewer_recipients(self):
        self.creator.side_effect = nc.Unavailable
        item = self.comment()
        ident = self.fact(events.COMMENT_CREATED, "comment_id", item.id)
        self.assertEqual(self.ask(item.id, self.body(ident, events.COMMENT_CREATED))[0], 503)


class CreatorAccountReadTests(TestCase):
    class Answer:
        def __init__(self, status, body):
            self.status, self.body = status, json.dumps(body).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, limit):
            return self.body[:limit]

    def read(self, answer):
        with patch("service.internal_client.signed_internal_request", return_value=answer) as call:
            result = nc.creator_account(CREATOR)
        self.assertEqual(call.call_args.args, ("creators", "/internal/creators/notification-recipient"))
        self.assertEqual(json.loads(call.call_args.kwargs["payload"]), {"creator_id": str(CREATOR)})
        return result

    def test_the_answer_must_name_the_asked_creator(self):
        account = uuid.uuid4()
        self.assertEqual(self.read(self.Answer(200, {"creator_id": str(CREATOR), "account_id": str(account)})),
                         account)
        for body in ({"creator_id": str(uuid.uuid4()), "account_id": str(account)},
                     {"creator_id": str(CREATOR), "account_id": str(account), "email": "x"}, []):
            with self.assertRaises(nc.Unavailable):
                self.read(self.Answer(200, body))

    def test_unknown_is_none_and_failures_are_unavailable(self):
        from io import BytesIO
        from urllib.error import HTTPError

        def failing(code):
            return HTTPError("u", code, "x", {}, BytesIO(b""))

        with patch("service.internal_client.signed_internal_request", side_effect=failing(404)):
            self.assertIsNone(nc.creator_account(CREATOR))
        for error in (failing(500), OSError(), KeyError("KOLOVIBE_SERVICE_NAME")):
            with patch("service.internal_client.signed_internal_request", side_effect=error):
                with self.assertRaises(nc.Unavailable):
                    nc.creator_account(CREATOR)


@override_settings(ENVIRONMENT="local")
class NotificationContextRouteTests(TestCase):
    def test_identity_alone_is_granted_the_route(self):
        from service.service_auth import CALLER_PATHS

        self.assertEqual([caller for caller, paths in CALLER_PATHS.items()
                          if any(p.startswith("/internal/engagement/notification-context/") for p in paths)],
                         ["identity"])
