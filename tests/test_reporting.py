import io
import unittest
import pandas as pd
from openpyxl import load_workbook
from matcher import match_records
from reporting import combine_results, create_excel, safe_for_export

class ReportingTests(unittest.TestCase):
    def setUp(self):
        self.source=pd.DataFrame([
            {"Full Name":"Alex Sample","DOB":"1990-01-01","Match Status":"source text"},
            {"Full Name":"Alex Sample","DOB":"1990-01-01","Match Status":"source text"},
            {"Full Name":"Taylor Demo","DOB":"1988-03-20","Match Status":"source text"},
        ])
        self.reference=[{"id":"A","n":"Alex Sample","d":"1990-01-01"},
                        {"id":"B","n":"Taylor Demo","d":"1988-03-20"}]
    def run_data(self):
        calls=[]
        r,c=match_records(self.source.to_dict("records"), self.reference,
                           "Full Name","DOB","n","d","id",progress=lambda i,n:calls.append((i,n)))
        return r,c,calls
    def test_duplicate_flags_and_progress(self):
        r,c,calls=self.run_data()
        self.assertEqual(calls,[(1,3),(2,3),(3,3)])
        self.assertEqual(r[0]["Repeated Source"],"Yes")
        self.assertEqual(r[0]["Shared Reference"],"Yes")
        self.assertEqual(r[2]["Repeated Source"],"No")
        self.assertEqual(r[2]["Match Status"],"Confirmed Match")
    def test_output_collision(self):
        r,c,_=self.run_data()
        df,names=combine_results(self.source,r)
        self.assertEqual(df["Match Status"].tolist(),["source text"]*3)
        self.assertNotEqual(names["Match Status"],"Match Status")
        self.assertEqual(len(set(df.columns)),len(df.columns))
    def test_export_and_styles(self):
        r,c,_=self.run_data()
        df,names=combine_results(self.source,r)
        data=create_excel(df,pd.DataFrame(c),pd.DataFrame({"Setting":["threshold"],"Value":[75]}),names)
        book=load_workbook(io.BytesIO(data),data_only=False)
        self.assertEqual(book.sheetnames,["Results","Candidates","Settings","Summary"])
        sheet=book["Results"]
        header=[cell.value for cell in sheet[1]]
        status=header.index(names["Match Status"])+1
        self.assertEqual(sheet.cell(2,status).fill.fgColor.rgb[-6:],"FEF3C7")
        self.assertEqual(sheet.cell(4,status).fill.fgColor.rgb[-6:],"DCFCE7")
        self.assertEqual(sheet.freeze_panes,"A2")
        self.assertEqual(sheet.max_row,4)
        self.assertEqual(book["Summary"]["B2"].value,3)
    def test_formula_injection(self):
        df=pd.DataFrame({"=unsafe":["=1+1","-1","normal"],"ordinary":["+2","@x",""]})
        escaped=safe_for_export(df)
        self.assertTrue(escaped.columns[0].startswith("'"))
        self.assertEqual(escaped.iloc[0,0],"'=1+1")
        self.assertEqual(escaped.iloc[2,0],"normal")
    def test_duplicate_reference_flag(self):
        refs=self.reference+[{"id":"A","n":"Other Name","d":"2000-01-01"}]
        r,_=match_records(self.source.to_dict("records"),refs,"Full Name","DOB","n","d","id")
        self.assertEqual(r[0]["Reference Duplicate"],"Yes")
        self.assertEqual(r[2]["Reference Duplicate"],"No")

if __name__=="__main__":
    unittest.main()
