import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import daily_pipeline as producer

REQUEST_ID = "125bc01e-248f-4c03-a83e-7c8fbb2d0c48"
SCRIPT = "\n".join([
    "(Mara) [curious; eyes on the prop] {MEDIUM CLOSE-UP} It came back to the room.",
    "(Eli) [skeptical; glances at the floor] {OVER-THE-SHOULDER} Or we left the door open.",
    "(Mara) [amused; looks to Eli] {WIDE TWO-SHOT} That is not the same thing.",
    "(Eli) [thoughtful; eyes on the prop] {INSERT} It is exactly the same thing to the door.",
    "(Mara) [surprised; gaze toward the doorway] {LOW ANGLE} Then it can explain itself.",
    "(Eli) [welcoming; eyes on Mara] {WIDE SHOT} Let us hear the whole story.",
])


class DailyPipelineTests(unittest.TestCase):
    def test_parse_fenced_json(self):
        episode = producer.parse_model_json('```json\n{"title":"A Door","script":"ok"}\n```')
        self.assertEqual(episode["title"], "A Door")

    def test_validates_script_and_deduplicates_known_request_ids(self):
        raw = {
            "title": "The Door Has a Memory",
            "logline": "A room debates who gets to leave first.",
            "prop": "ball",
            "script": SCRIPT,
            "requestIdsUsed": [REQUEST_ID, REQUEST_ID, "invented-id"],
        }
        result = producer.validate_episode(raw, {REQUEST_ID}, require_request=True)
        self.assertEqual(result["requestIdsUsed"], [REQUEST_ID])
        self.assertEqual(len(result["script"].splitlines()), 6)

    def test_friday_requires_at_least_one_real_request_reference(self):
        raw = {"title": "A Door", "logline": "A story.", "prop": "none", "script": SCRIPT, "requestIdsUsed": []}
        with self.assertRaisesRegex(ValueError, "at least one visitor request"):
            producer.validate_episode(raw, {REQUEST_ID}, require_request=True)

    def test_unrequested_day_prompt_invents_a_story(self):
        prompt = producer.build_prompt("2027-01-02", [])
        self.assertIn("Invent a fresh premise", prompt)
        self.assertNotIn("Visitor requests JSON", prompt)

    def test_rejects_unrenderable_lines(self):
        raw = {"title": "A Door", "logline": "A story.", "prop": "none", "script": SCRIPT.replace("(Mara)", "(NARRATOR)", 1)}
        with self.assertRaisesRegex(ValueError, "outside the required SimplyTV format"):
            producer.validate_episode(raw, set())

    def test_s3_region_detects_backblaze_endpoint(self):
        previous = producer.os.environ.pop("R2_REGION", None)
        try:
            self.assertEqual(producer.s3_region("https://s3.us-west-004.backblazeb2.com"), "us-west-004")
            self.assertEqual(producer.s3_region("https://s3.eu-central-003.backblazeb2.com"), "eu-central-003")
            self.assertEqual(producer.s3_region("https://example.r2.cloudflarestorage.com"), "auto")
            producer.os.environ["R2_REGION"] = "us-east-1"
            self.assertEqual(producer.s3_region("https://s3.us-west-004.backblazeb2.com"), "us-east-1")
        finally:
            producer.os.environ.pop("R2_REGION", None)
            if previous is not None:
                producer.os.environ["R2_REGION"] = previous

    def test_retention_prunes_oldest_episode_files(self):
        keys = ["episodes/2026-12-31/2026-12-31-10bc6626.mp4", "episodes/2026-12-31/2026-12-31-10bc6626.webm"]
        for i in range(4):
            base = f"episodes/2027-01-01/2027-01-01-00000{i}-abcdef"
            keys.extend([base + ".mp4", base + ".webm"])
        excess = producer.select_keys_to_prune(keys, 8)  # keep newest four episodes = eight objects
        self.assertEqual(excess, sorted(keys)[:2])
        self.assertEqual(producer.select_keys_to_prune(keys[:4], 4), [])
        self.assertEqual(producer.select_keys_to_prune(keys, 0), [])

    def test_prune_media_batches_deletes_beyond_retention(self):
        keys = [{"Key": f"episodes/2027-01-01/2027-01-01-00000{i}-abcdef.{ext}"} for i in range(3) for ext in ("mp4", "webm")]
        deleted = []
        class FakeClient:
            def get_paginator(self, _name):
                class Paginator:
                    def paginate(self, **_kwargs):
                        return [{"Contents": keys}]
                return Paginator()
            def delete_objects(self, **kwargs):
                deleted.extend(obj["Key"] for obj in kwargs["Delete"]["Objects"])
        with mock.patch.object(producer, "s3_client", return_value=FakeClient()):
            count = producer.prune_media(2)
        self.assertEqual(count, 2)
        self.assertEqual(deleted, sorted(obj["Key"] for obj in keys)[:2])

    def test_episode_ids_are_time_ordered(self):
        tz = ZoneInfo("America/Chicago")
        first = producer.make_episode_id("2027-01-01", datetime(2027, 1, 1, 0, 5, 9, tzinfo=tz))
        second = producer.make_episode_id("2027-01-01", datetime(2027, 1, 1, 0, 5, 10, tzinfo=tz))
        self.assertRegex(first, r"^2027-01-01-000509-[0-9a-f]{6}$")
        self.assertLess(first, second)

    def test_configured_limits_for_scheduled_and_manual_runs(self):
        names = ("SIMPLYTV_SCHEDULED", "SIMPLYTV_MAX_EPISODES", "SIMPLYTV_MAX_RUNTIME_MINUTES")
        saved = {name: producer.os.environ.get(name) for name in names}
        try:
            for name in names:
                producer.os.environ.pop(name, None)
            producer.os.environ["SIMPLYTV_SCHEDULED"] = "true"
            self.assertEqual(producer.configured_limits(), (0, 315.0))
            producer.os.environ["SIMPLYTV_SCHEDULED"] = "false"
            producer.os.environ["SIMPLYTV_MAX_EPISODES"] = "2"
            producer.os.environ["SIMPLYTV_MAX_RUNTIME_MINUTES"] = "10"
            self.assertEqual(producer.configured_limits(), (2, 10.0))
            producer.os.environ.pop("SIMPLYTV_MAX_EPISODES", None)
            producer.os.environ.pop("SIMPLYTV_MAX_RUNTIME_MINUTES", None)
            self.assertEqual(producer.configured_limits(), (1, 0.0))
        finally:
            for name, value in saved.items():
                if value is None:
                    producer.os.environ.pop(name, None)
                else:
                    producer.os.environ[name] = value

    def test_continuous_producer_runs_back_to_back(self):
        calls = []
        def fake(now, publish_enabled):
            calls.append(len(calls) + 1)
            return {"id": f"id-{len(calls)}", "title": f"Episode {len(calls)}", "duration": 20.0, "published": True}
        with mock.patch.object(producer, "produce_one", side_effect=fake):
            produced = producer.run_producer(3, 0, 0, True)
        self.assertEqual(produced, 3)
        self.assertEqual(calls, [1, 2, 3])

    def test_transient_failure_retries_then_continues(self):
        outcomes = [RuntimeError("model busy"), {"id": "id-1", "title": "After Retry", "duration": 21.0, "published": False}]
        def fake(now, publish_enabled):
            outcome = outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        with mock.patch.object(producer, "produce_one", side_effect=fake), mock.patch.object(producer.time, "sleep"):
            produced = producer.run_producer(1, 0, 0, False)
        self.assertEqual(produced, 1)
        self.assertEqual(outcomes, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
