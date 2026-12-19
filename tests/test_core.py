import datetime as dt, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import matching as m, sources as s


class Names(unittest.TestCase):
    def test_same_university(self):
        for a, b in [("UCLA", "University of California (UCLA)"), ("UC Berkeley", "University of California, Berkeley (UC Berkeley)"),
                     ("UChicago", "University of Chicago (UChicago)"), ("Harvard", "Harvard University"), ("Cornell University", "cornell"),
                     ("WashU", "Washington University in St. Louis (WashU; WUSTL)"), ("UNC", "University of North Carolina at Chapel Hill")]:
            self.assertTrue(m.same_university(a, b), (a, b))

    def test_different_university(self):
        for a, b in [("University of Chicago", "Loyola University Chicago"), ("Cornell University", "Weill Cornell Medicine"),
                     ("Colorado State University", "University of Colorado Boulder"), ("UCLA", "University of California (UCSD)"),
                     ("University of Washington", "Washington University in St. Louis"), ("University of Chicago", "University of Illinois Chicago (UIC)")]:
            self.assertFalse(m.same_university(a, b), (a, b))

    def test_same_program(self):
        for a, b in [("Committee on Evolutionary Biology", "Evolutionary Biology"), ("Bioinformatics", "Bioscience - Bioinformatics"),
                     ("Organismic and Evolutionary Biology", "OEB"), ("Organismic and Evolutionary Biology", "Organismal and Evolutionary Biology (OEB)"),
                     ("Geophysical Sciences", "Geophysics"), ("Computational Biology", "Computational Biology (CALS)"),
                     ("Ecology and Evolutionary Biology", "Ecology & Evolutionary Biology")]:
            self.assertTrue(m.same_program([a], b), (a, b))

    def test_different_program(self):
        for a, b in [("Evolutionary Biology", "Ecology and Evolutionary Biology"), ("Integrative Biology", "Integrative Biology and Physiology"),
                     ("Computational Biology", "Computational Biology and Medicine (CBM)"), ("Neuroscience", "Computational Neuroscience"),
                     ("Biology", "Cell and Molecular Biology")]:
            self.assertFalse(m.same_program([a], b), (a, b))


class Dates(unittest.TestCase):
    def test_year_is_inferred(self):
        self.assertEqual(s.parse_month_day("Dec 15", dt.date(2026, 1, 12)), dt.date(2025, 12, 15))
        self.assertEqual(s.parse_month_day("Jan 08", dt.date(2026, 1, 13)), dt.date(2026, 1, 8))

    def test_cycle(self):
        self.assertEqual(s.entry_year(dt.date(2026, 12, 18)), 2027)
        self.assertEqual(s.entry_year(dt.date(2027, 2, 1)), 2027)

    def test_sheet_dates(self):
        self.assertEqual(s.sheet_dates("12/14, 12/16/26", 2027), [dt.date(2026, 12, 14), dt.date(2026, 12, 16)])
        self.assertEqual(s.sheet_dates("1/5", 2027), [dt.date(2027, 1, 5)])
        self.assertEqual(s.sheet_dates("13/45 soon", 2027), [])


class Layouts(unittest.TestCase):
    def test_changed_layouts_are_reported_not_hidden(self):
        for f in (s.parse_gradcafe, s.parse_sheet, s.parse_directory):
            with self.assertRaises(s.SourceError):
                f("<html>something new</html>")


if __name__ == "__main__":
    unittest.main()
