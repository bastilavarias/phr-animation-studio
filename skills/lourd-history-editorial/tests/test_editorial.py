import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from editorial import alignment,validate
class EditingTests(unittest.TestCase):
    def test_repeat(self):
        r=alignment("AI is changing jobs.\nImportant evidence.",{"segments":[{"start":0,"end":2,"text":"AI is changing jobs"},{"start":3,"end":5,"text":"AI is changing jobs"},{"start":6,"end":8,"text":"A new point"}]})
        self.assertGreaterEqual(len(r["script_lines"][0]["candidates"]),2)
        self.assertEqual(r["script_lines"][1]["candidates"],[])
        self.assertTrue(r["unmatched_recording_retained_for_review"])
    def test_plan(self):
        p=Path(__file__).resolve().parents[1]/"templates/edit-plan.example.json"
        d=validate(p);self.assertEqual(len(d["edits"]),3)
        d["edits"].append(d["edits"][0])
        with tempfile.TemporaryDirectory(dir=p.parent) as tmp:
            q=Path(tmp)/"bad.json";q.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,"overlap"):validate(q)
            d["review_blockers"]=["missing source"];q.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,"blockers"):validate(q)
if __name__=="__main__":unittest.main()