import unittest
from matcher import Config, match_records, name_similarity, parse_dob

REF = [{"id":"a", "n":"Alex Sample", "d":"1990-01-01"},
       {"id":"b", "n":"Casey Sample", "d":"2018-08-12"},
       {"id":"c", "n":"Casey Sample", "d":"2018-12-16"}]

def run(rows, refs=None, config=None):
    return match_records(rows, REF if refs is None else refs,
                         "n", "d", "n", "d", "id", config)

class MatchingTests(unittest.TestCase):
    def test_reordered_name(self):
        self.assertEqual(name_similarity("Sample, Alex", "Alex Sample"), 100)
        self.assertLess(name_similarity("Alex Samples", "Alex Sample"), 100)
    def test_exact(self):
        r,_=run([{"n":"Alex Sample","d":"1990-01-01"}])
        self.assertEqual(r[0]["Match Status"], "Confirmed Match")
    def test_duplicate_name_disambiguated(self):
        r,_=run([{"n":"Casey Sample","d":"2018-12-16"}])
        self.assertEqual(r[0]["Suggested Reference ID"], "c")
        self.assertEqual(r[0]["Match Status"], "Confirmed Match")
    def test_invalid_and_distant_dates(self):
        for d in ["", "bad", "1990-01-05"]:
            r,_=run([{"n":"Alex Sample","d":d}])
            self.assertEqual(r[0]["Match Status"], "Review Required")
    def test_near_dob(self):
        r,_=run([{"n":"Alex Sample","d":"1990-01-03"}])
        self.assertEqual(r[0]["Match Status"], "Potential Match")
    def test_missing_name(self):
        r,c=run([{"n":"","d":"1990-01-01"}])
        self.assertEqual(r[0]["Match Status"], "Review Required")
        self.assertFalse(c)
    def test_unrelated(self):
        r,_=run([{"n":"Zyx Qwv","d":"1977-07-07"}])
        self.assertEqual(r[0]["Match Status"], "No Match")
        self.assertEqual(r[0]["Suggested Reference ID"], "")
    def test_duplicate_source(self):
        r,_=run([{"n":"Alex Sample","d":"1990-01-01"}]*2)
        self.assertTrue(all(x["Match Status"]=="Review Required" for x in r))
        self.assertIn("Repeated", r[0]["Review Reason"])
    def test_ambiguity(self):
        refs=REF+[{"id":"d","n":"Alex Sample","d":"1990-01-01"}]
        r,c=run([{"n":"Alex Sample","d":"1990-01-01"}],refs)
        self.assertEqual(r[0]["Match Status"], "Review Required")
        self.assertEqual(len(c),3)
    def test_date_order(self):
        self.assertEqual(parse_dob("03/04/2000","DMY").isoformat(),"2000-04-03")
        self.assertEqual(parse_dob("03/04/2000","MDY").isoformat(),"2000-03-04")
    def test_weight(self):
        r,_=run([{"n":"Alex Sample","d":"1990-01-02"}],config=Config(name_weight=.6))
        self.assertEqual(r[0]["Match Score"],96)
    def test_duplicate_id(self):
        refs=REF+[{"id":"a","n":"Something Unrelated","d":"1980-01-01"}]
        r,_=run([{"n":"Alex Sample","d":"1990-01-01"}],refs)
        self.assertEqual(r[0]["Match Status"],"Review Required")

if __name__=="__main__":
    unittest.main()
