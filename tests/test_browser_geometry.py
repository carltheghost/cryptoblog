"""Guard the browser gate against the width-only false positive seen at 320px."""
import copy
import unittest

from browser_layout import layout


class SnapshotPage:
    def __init__(self, snapshot):
        self.snapshot = snapshot

    def evaluate(self, _script):
        return copy.deepcopy(self.snapshot)


def phone_snapshot():
    return {
        "viewport": 320, "page": 320, "main": 320, "mainScroll": 320,
        "windowScrollX": 0, "outOfBounds": [],
        "owners": [{"name": "MAIN", "bounds": {"left": 0, "right": 320},
                    "clientWidth": 320, "scrollWidth": 320, "scrollLeft": 0}],
        "nav": {"left": 0, "right": 320, "bottom": 740},
    }


class BrowserGeometryTests(unittest.TestCase):
    def test_fitting_phone_and_sidebar_offset_desktop_are_accepted(self):
        self.assertEqual(layout(SnapshotPage(phone_snapshot()))["viewport"], 320)
        desktop = phone_snapshot()
        desktop.update(viewport=1440, page=1440, main=1376, mainScroll=1376)
        desktop["owners"][0].update(bounds={"left": 64, "right": 1440},
                                     clientWidth=1376, scrollWidth=1376)
        self.assertEqual(layout(SnapshotPage(desktop))["main"], 1376)

    def test_same_width_can_hide_a_shifted_content_owner(self):
        snapshot = phone_snapshot()
        snapshot["owners"][0]["bounds"] = {"left": -66, "right": 254}
        with self.assertRaises(AssertionError):
            layout(SnapshotPage(snapshot))

    def test_hidden_ancestor_scroll_is_rejected_even_if_widths_fit(self):
        snapshot = phone_snapshot()
        snapshot["owners"].append({"name": "DIV", "bounds": {"left": 0, "right": 320},
                                   "clientWidth": 320, "scrollWidth": 320, "scrollLeft": 66})
        with self.assertRaises(AssertionError):
            layout(SnapshotPage(snapshot))

    def test_right_edge_controls_and_header_overflow_are_rejected(self):
        for change in ("control", "header"):
            with self.subTest(change=change):
                snapshot = phone_snapshot()
                if change == "control":
                    snapshot["outOfBounds"].append({"name": "Mode", "left": 230, "right": 356})
                else:
                    snapshot["owners"].append({"name": "HEADER", "bounds": {"left": 0, "right": 320},
                        "clientWidth": 320, "scrollWidth": 356, "scrollLeft": 0})
                with self.assertRaises(AssertionError):
                    layout(SnapshotPage(snapshot))


if __name__ == "__main__":
    unittest.main()
