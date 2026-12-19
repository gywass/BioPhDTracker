import datetime as dt, json, os, sys, tempfile, unittest, urllib.error, urllib.request
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import threading
import app, sources, tracker

TODAY = dt.date(2026, 12, 18)


def post(date, kind="Interview", comment="", n=[0]):
    n[0] += 1
    d = dt.date.fromisoformat(date)
    return {"university": "X", "program": "Y", "degree": "PhD", "kind": kind, "date": date, "entry_year": sources.entry_year(d), "origin": "", "comment": comment, "link": f"https://x/{n[0]}"}


class Analysis(unittest.TestCase):
    def run_it(self, posts, **more):
        return tracker.analyse({"gradcafe": posts, **more}, TODAY)["invites"]

    def test_window_from_past_cycles(self):
        a = self.run_it([post("2023-12-22"), post("2024-12-16"), post("2025-12-18")])
        self.assertEqual((a["window"], a["confidence"], a["out"]), (["2026-12-16", "2026-12-22"], "High", False))
        self.assertIn("inside the usual window", a["status"])

    def test_odd_posts_do_not_move_the_window(self):
        a = self.run_it([post("2025-12-18"), post("2025-11-03"), post("2023-01-16", comment="* Please ignore the status here *")])
        self.assertEqual((a["window"], a["confidence"], len(a["unused"])), (["2026-12-15", "2026-12-21"], "Low", 2))

    def test_old_cycles_count_only_without_newer_ones(self):
        a = self.run_it([post("2014-01-27"), post("2013-01-23"), post("2025-12-18")])
        self.assertEqual((a["cycles_used"], a["confidence"]), ([2026], "Low"))
        a = self.run_it([post("2014-01-27"), post("2013-01-23"), post("2012-01-25")])
        self.assertEqual((a["cycles_used"], a["confidence"]), ([2014, 2013, 2012], "Low"))

    def test_no_data(self):
        a = self.run_it([])
        self.assertEqual((a["window"], a["expected"], a["out"]), (None, "No past dates found", False))

    def test_sheet_from_another_year_is_not_this_cycle(self):
        row = {"interviews_out": True, "entry_year": 2026, "dates": ["2025-12-18"], "verified": True, "interview_dates": "", "mode": "", "who": "", "note": ""}
        self.assertFalse(self.run_it([], sheets={"old": row})["out"])
        self.assertTrue(self.run_it([], sheets={"new": {**row, "entry_year": 2027, "dates": []}})["out"])

    def test_rejections_do_not_count_as_invites(self):
        a = tracker.analyse({"gradcafe": [post("2026-12-17", "Rejected"), post("2026-02-12", "Rejected")]}, TODAY)
        self.assertEqual((a["invites"]["out"], a["offers"]["out"], a["rejections"]), (False, False, "Feb 12"))

    def test_acceptances_are_projected_separately(self):
        posts = [post("2024-02-14", "Accepted"), post("2025-01-29", "Accepted"), post("2024-08-23", "Accepted"), post("2025-12-18")]
        row = {"interviews_out": True, "offers_out": True, "entry_year": 2027, "dates": [], "offers": ["2026-12-17"], "offer_verified": True, "interview_dates": "", "mode": "", "who": "", "note": ""}
        a = tracker.analyse({"gradcafe": posts}, TODAY)
        self.assertEqual((a["offers"]["window"], a["offers"]["confidence"], len(a["offers"]["unused"])), (["2027-01-29", "2027-02-14"], "Medium", 1))
        self.assertEqual(a["invites"]["window"], ["2026-12-15", "2026-12-21"])
        b = tracker.analyse({"gradcafe": posts, "sheets": {"s": row}}, TODAY)["offers"]
        self.assertEqual((b["out"], b["verified"], b["status"]), (True, True, "Acceptances out: first reported Dec 17"))

    def test_lists_saved_by_version_1_still_load(self):
        row = {"interviews_out": True, "offers_out": True, "entry_year": 2027, "dates": ["2026-12-18"], "verified": True, "interview_dates": "", "mode": "", "who": "", "note": ""}
        self.assertEqual(tracker.analyse({"gradcafe": [], "sheets": {"s": row}}, TODAY)["offers"]["status"], "Acceptances out (no date given)")


class Store(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.t = tracker.Tracker(self.dir.name)

    def test_add_remove_undo_survive_restart(self):
        a = self.t.add("Yale University", "Genetics")
        self.t.add("Yale University", "Immunobiology")
        with self.assertRaises(ValueError):
            self.t.add("Yale", "Genetics")
        with self.assertRaises(ValueError):
            self.t.add("Yale", " ")
        self.t.remove(a)
        self.assertEqual(len(tracker.Tracker(self.dir.name).data["programs"]), 1)
        self.t.undo()
        self.assertEqual([p["program"] for p in tracker.Tracker(self.dir.name).data["programs"]], ["Genetics", "Immunobiology"])

    def test_failed_source_keeps_old_data(self):
        pid = self.t.add("Yale University", "Genetics")
        self.t.find(pid)["gradcafe"] = [post("2025-12-18")]
        with mock.patch.object(sources, "gradcafe", side_effect=sources.SourceError("down")), mock.patch.object(sources, "gradgossip", return_value=None), mock.patch.object(sources, "sheet_lookup", return_value=None):
            self.t.refresh(pid).join()
        p = self.t.find(pid)
        self.assertEqual((len(p["gradcafe"]), p["errors"], "GradCafe" in p["checked"], "GradGossip" in p["checked"]), (1, {"GradCafe": "down"}, False, True))
        self.assertIsNone(self.t.busy)

    def test_edit(self):
        pid = self.t.add("Yale University", "Genetics")
        self.t.find(pid)["gradcafe"] = [post("2025-12-18")]
        self.assertFalse(self.t.edit(pid, {"notes": "hi", "my_invite": "2026-12-17"}))
        self.assertTrue(self.t.state(TODAY)["programs"][0]["analysis"]["invites"]["out"])
        with self.assertRaises(ValueError):
            self.t.edit(pid, {"my_invite": "soon"})
        self.assertTrue(self.t.edit(pid, {"program": "Genomics"}))
        self.assertEqual(self.t.find(pid)["gradcafe"], [])

    def test_checklist(self):
        t = self.t
        t.check_add("Yale University", "Genetics")
        with self.assertRaises(ValueError):
            t.check_add("yale", "genetics")
        c = t.data["checklist"][0]
        first = c["items"][0]["id"]
        t.item_edit(c["id"], first, done=True)
        self.assertEqual(c["items"][0]["date"], dt.date.today().isoformat())
        t.item_edit(c["id"], first, date="2026-12-10")
        t.item_add(c["id"], "Booked flights")
        with self.assertRaises(ValueError):
            t.item_add(c["id"], "  ")
        again = tracker.Tracker(self.dir.name).data["checklist"][0]["items"]
        self.assertEqual([(i["label"], i["done"], i["date"]) for i in (again[0], again[-1])], [("Interview offer received", True, "2026-12-10"), ("Booked flights", False, "")])
        t.item_edit(c["id"], first, remove=True)
        t.undo()
        self.assertEqual(c["items"][0]["id"], first)
        t.item_edit(c["id"], first, done=False)
        self.assertEqual(c["items"][0]["date"], "")
        t.check_remove(c["id"])
        t.undo()
        self.assertEqual((len(t.data["checklist"]), len(t.data["programs"])), (1, 1))

    def test_your_programs_also_go_on_the_charts(self):
        t = self.t
        pid = t.add("Yale University", "Genetics")
        self.assertEqual(t.check_add("yale", "genetics"), pid)  # already charted: no second copy
        t.check_add("Duke University", "Cell Biology")
        self.assertEqual([p["program"] for p in t.data["programs"]], ["Genetics", "Cell Biology"])
        t.check_remove(t.data["checklist"][0]["id"])
        self.assertEqual(len(t.data["programs"]), 2)

    def test_sections_are_removed_and_cleared_separately(self):
        t, on = self.t, lambda k: [p["program"] for p in self.t.data["programs"] if k not in p.get("off", [])]
        for n in ("Genetics", "Immunology", "Neuroscience"):
            t.check_add("Yale University", n)
        first = t.data["programs"][0]["id"]
        t.remove(first, "invites")
        self.assertEqual((on("invites"), len(on("offers"))), (["Immunology", "Neuroscience"], 3))
        t.clear("invites")
        self.assertEqual((on("invites"), len(on("offers")), len(t.data["checklist"])), ([], 3, 3))
        t.undo()
        self.assertEqual(on("invites"), ["Immunology", "Neuroscience"])
        self.assertEqual(t.add("Yale University", "Genetics", kind="invites"), first)
        with self.assertRaises(ValueError):
            t.add("Yale University", "Genetics", kind="invites")
        t.remove(first, "offers")
        before = json.dumps(t.data)
        t.clear("invites")  # Genetics is now on no chart, so it goes
        self.assertEqual([p["program"] for p in t.data["programs"]], ["Immunology", "Neuroscience"])
        t.undo()
        self.assertEqual(json.dumps(t.data), before)
        t.item_edit(t.data["checklist"][1]["id"], t.data["checklist"][1]["items"][0]["id"], done=True)
        before = json.dumps(t.data)
        t.clear("checklist")
        self.assertEqual((t.data["checklist"], len(on("offers"))), ([], 2))
        t.undo()
        self.assertEqual(json.dumps(t.data), before)
        t.check_remove(t.data["checklist"][0]["id"])
        t.check_add("Yale University", "Genetics")  # adding to Your Programs puts it back on both charts
        self.assertEqual((len(on("invites")), len(on("offers"))), (3, 3))
        with self.assertRaises(ValueError):
            t.clear("about")

    def test_older_lists_are_linked_once(self):
        t = self.t
        t.check_add("Duke University", "Cell Biology")
        t.remove(t.data["programs"][0]["id"])
        t.data["version"] = 1
        t.save()
        t = tracker.Tracker(self.dir.name)
        self.assertEqual(len(t.data["programs"]), 1)
        self.assertEqual(t.unchecked(), [t.data["programs"][0]["id"]])
        t.remove(t.data["programs"][0]["id"])
        self.assertEqual(tracker.Tracker(self.dir.name).data["programs"], [])  # removed stays removed

    def test_programs_added_during_a_lookup_wait_their_turn(self):
        t, gate, seen = self.t, threading.Event(), []
        ids = [t.add("Yale University", n) for n in ("Genetics", "Immunology", "Neuroscience")]

        def one(p, *a, **k):
            gate.wait(5)
            seen.append(p["id"])
        with mock.patch.object(t, "_refresh_one", one):
            thread = t.look_up(ids[0])
            t.look_up(ids[1])
            t.look_up(ids[2])
            self.assertEqual(t.busy["total"], 3)
            gate.set()
            thread.join(5)
        self.assertEqual((seen, t.busy), (ids, None))

    def test_version_1_list_is_carried_over_once(self):
        old, new = os.path.join(self.dir.name, "PhD Interview Tracker"), os.path.join(self.dir.name, "BioPhDTracker")
        tracker.Tracker(old).add("Yale University", "Genetics")
        with mock.patch.object(tracker, "default_dir", return_value=new):
            t = tracker.Tracker()
            self.assertEqual((len(t.data["programs"]), t.data["checklist"]), (1, []))
            t.remove(t.data["programs"][0]["id"])
            self.assertEqual(tracker.Tracker().data["programs"], [])

    def test_damaged_file_is_set_aside(self):
        with open(self.t.path, "w") as f:
            f.write("{oops")
        t = tracker.Tracker(self.dir.name)
        self.assertTrue(t.warning and any("damaged" in n for n in os.listdir(self.dir.name)))


class Server(unittest.TestCase):
    def test_token_and_image(self):
        with tempfile.TemporaryDirectory() as d:
            srv, url = app.make_server(tracker.Tracker(d), image_dir=d)
            self.addCleanup(srv.server_close)
            base, token = url.split("/#")
            call = lambda name, body, tok: json.load(urllib.request.urlopen(urllib.request.Request(f"{base}/api/{name}", json.dumps(body).encode(), {"X-Token": tok})))
            with self.assertRaises(urllib.error.HTTPError) as e:
                call("state", {}, "wrong")
            self.assertEqual(e.exception.code, 403)
            self.assertEqual(call("state", {}, token)["programs"], [])
            for bad in ("file:///etc/passwd", ""):
                with self.assertRaises(urllib.error.HTTPError):
                    call("open", {"url": bad}, token)
            png = "data:image/png;base64,iVBORw0KGgo="
            self.assertNotEqual(call("image", {"png": png}, token)["path"], call("image", {"png": png}, token)["path"])
            srv.shutdown()


    def test_browser_mode_notices_closed_tabs(self):
        with tempfile.TemporaryDirectory() as d:
            srv, url = app.make_server(tracker.Tracker(d))
            self.addCleanup(srv.server_close)
            base, token = url.split("/#")
            tab = urllib.request.urlopen(urllib.request.Request(base + "/api/alive", b"", {"X-Token": token}))
            self.assertEqual(tab.read(1), b".")
            waiting = threading.Thread(target=app.wait_for_pages, args=(srv.pages, 5, 1), daemon=True)
            waiting.start()
            waiting.join(2.5)
            self.assertTrue(waiting.is_alive())  # the tab is still open
            tab.close()
            waiting.join(10)
            self.assertFalse(waiting.is_alive())
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
