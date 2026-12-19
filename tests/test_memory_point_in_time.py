"""Synthetic replay and owner/mode isolation for encrypted long-term memory."""
from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock, patch

from pydantic import ValidationError

from stock_predict_mailer.control.memory import MemoryEntry
from stock_predict_mailer.control.modes import PROFESSIONAL, STANDARD
from test_private_knowledge import Fixture

BEFORE = "2025-03-01T08:59:59+08:00"
ISSUED = "2025-03-01T01:00:00Z"
AFTER = "2025-03-01T09:00:00.000001+08:00"
SUBJECT = "SYNTHETIC.SZ"


class MemoryPointInTimeTests(TestCase):
    def setUp(self):
        self.fixture = Fixture()
        self.addCleanup(self.fixture.close)
        self.mem, self.owner = self.fixture.memory, self.fixture.owner
        self.cid = self.mem.new(self.owner)["id"]
        self.request = {
            "goal": "overview", "message": "检查预测", "conversation_id": self.cid,
            "prediction": {"subject": SUBJECT, "generated_at": ISSUED},
            "evaluation_definition": {"timezone": "Asia/Shanghai"},
        }

    def save(self, text, when=BEFORE, *, owner=None, mode=STANDARD, cid=None, **values):
        entry = MemoryEntry.model_validate({
            "kind": "user_statement", "content": text, "tags": [text], "subject": SUBJECT, **values,
        }).model_dump()
        if cid:
            entry.update(source_conversation=cid, source_message=1)
        with self.mem.store.db() as con, patch("stock_predict_mailer.control.memory.utcnow", return_value=datetime.fromisoformat(when)):
            return self.mem._write_vector(con, owner or self.owner, entry, mode=mode)

    def texts(self, **request):
        return {row["content"] for row in self.mem.recall(self.owner, {**self.request, **request})}

    def test_cutoff_precedes_similarity_limit_and_covers_every_kind(self):
        self.save("历史证据", ISSUED, applies_at=BEFORE)
        for kind in ("user_statement", "constraint", "preference", "watchlist", "prediction", "inference"):
            self.save("事后" + kind, AFTER, kind=kind, applies_at=BEFORE, data_version="v1", importance=5)
            self.save("未生效" + kind, kind=kind, applies_at=AFTER, data_version="v1", importance=5)
        self.assertEqual(self.texts(), {"历史证据"})
        self.assertEqual(len(self.mem.entries(self.owner)), 13)

    def test_corrected_or_deleted_memory_never_reappears_in_replay(self):
        item = self.save("事前原文")
        self.assertEqual(self.texts(), {"事前原文"})
        corrected = {"kind": "user_statement", "content": "事后更正", "subject": SUBJECT, "tags": ["更正"]}
        self.mem.update(self.owner, item["id"], corrected)
        self.assertEqual(self.texts(), set())
        self.assertEqual(self.texts(evaluation_definition=None), {"事后更正"})
        self.mem.delete(self.owner, item["id"])
        self.assertEqual(self.texts(evaluation_definition=None), set())

    def test_disabled_recall_and_foreign_owner_or_flow_never_share_context(self):
        scope = self.mem.flow_conversation(self.owner, "synthetic-workflow")
        self.save("普通内容")
        self.save("他人内容", owner=self.fixture.other)
        self.save("流程内容", cid=scope, mode=PROFESSIONAL)
        self.save("专业内容", mode=PROFESSIONAL)
        self.assertEqual(self.texts(), {"普通内容"})
        self.assertEqual(self.texts(_mode=PROFESSIONAL, conversation_id=scope), {"流程内容"})
        self.mem.settings(self.owner, {"enabled": False})
        self.assertEqual(self.texts(), set())
        self.assertEqual(len(self.mem.entries(self.owner)), 3)

    def test_explicit_historical_dates_allow_adjacent_chinese_text(self):
        self.save("早期", kind="prediction", applies_at="2025-02-25T08:00:00Z", data_version="v1")
        self.save("后期", kind="inference", applies_at="2025-02-26T08:00:00Z", data_version="v2")
        self.assertEqual(self.texts(message="只复核2025-02-25的预测"), {"早期"})
        self.assertEqual(self.texts(evaluation_definition=None), {"早期", "后期"})

    def test_deleting_during_similarity_ranking_never_returns_stale_text(self):
        item = self.save("即将删除的原文")
        original = self.mem.open
        deleted = False

        def concurrent_delete(blob):
            nonlocal deleted
            result = original(blob)
            if not deleted and result.get("id") == item["id"]:
                deleted = True
                self.mem.delete(self.owner, item["id"])
            return result

        with patch.object(self.mem, "open", side_effect=concurrent_delete):
            self.assertFalse(self.texts())
        self.assertTrue(deleted)

    def test_unverified_or_future_summary_facts_are_excluded_without_altering_history(self):
        recorded = {"recorded_at": BEFORE, "prediction": self.request["prediction"]}
        summary = [
            {**recorded, "source_message": 1, "facts": [{"observed_at": BEFORE, "available_at": BEFORE}]},
            {**recorded, "source_message": 2, "facts": [{"observed_at": BEFORE, "available_at": AFTER}]},
            {**recorded, "source_message": 3, "facts": [{"observed_at": BEFORE}]},
            {**recorded, "source_message": 4, "prediction": {"generated_at": AFTER}, "facts": []},
        ]
        self.mem.save(self.owner, self.cid, {"summary": summary})
        result = self.mem.context(self.owner, self.cid, self.request, 0, None)
        self.assertEqual(result["summary"], summary[:1])
        self.assertEqual(self.mem.state(self.owner, self.cid)["summary"], summary)

    def test_timezone_date_matches_and_current_expiry_overrides_old_snapshot(self):
        self.save("跨日", kind="prediction", applies_at="2025-02-28T22:00:00Z", data_version="v1")
        self.save("已失效", kind="prediction", applies_at="2025-02-28T22:00:00Z", expires_at=AFTER, data_version="v1")
        self.assertEqual(self.texts(message="请只看2025-03-01的预测"), {"跨日"})
        self.assertEqual(self.texts(message="请只看2025-02-28的预测"), set())

    def test_memory_intervals_must_be_nonempty_and_timezoned(self):
        for start, end in ((AFTER, ISSUED), (ISSUED, ISSUED), ("", AFTER), (BEFORE, ""), ("2025-03-01", AFTER)):
            with self.subTest(start=start, end=end), self.assertRaises(ValidationError):
                MemoryEntry(content="约束", kind="constraint", tags=["约束"], applies_at=start, expires_at=end)

    def test_current_message_survives_replay_but_later_history_and_legacy_summary_do_not(self):
        self.mem.save(self.owner, self.cid, {"summary": [{"requirements": ["无时间原摘要"]}]})
        for n, (stamp, text) in enumerate(((BEFORE, "事前输入"), (AFTER, "复盘后消息"), (AFTER, "本次提问"))):
            req = {**self.request, "message": text}
            with patch("stock_predict_mailer.control.memory.utcnow", return_value=datetime.fromisoformat(stamp)):
                self.mem.begin(self.owner, self.cid, "task" + str(n), req, {"status": {"state": "completed"}})
        progress = Mock(tid="task2")
        current = self.mem.context(self.owner, self.cid, req, 0, progress)
        self.assertEqual([r["message"] for r in current["recent"]], ["事前输入", "本次提问"])
        self.assertFalse(current["summary"])
        live = self.mem.context(self.owner, self.cid, {**req, "evaluation_definition": None}, 0, progress)
        self.assertEqual([r["message"] for r in live["recent"]], ["事前输入", "复盘后消息", "本次提问"])
        self.assertEqual(live["summary"][0]["requirements"], ["无时间原摘要"])

    def test_historical_workflow_preserves_direct_constraints_and_excludes_backfill(self):
        self.save("事后回填", AFTER)
        req = {**self.request, "evaluation_definition": None, "constraints": ["按合成口径"]}
        context = self.mem.context(self.owner, self.cid, req, 0, None, historical=True)
        self.assertEqual(context["constraints"], req["constraints"])
        self.assertFalse(context["recalled"])
        self.assertEqual(self.texts(evaluation_definition=None), {"事后回填"})
