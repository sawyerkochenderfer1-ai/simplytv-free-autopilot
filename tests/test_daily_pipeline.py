import json
import sys
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
