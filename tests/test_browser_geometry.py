"""Guard the browser gate against the width-only false positive seen at 320px."""
import copy
import unittest

from browser_layout import layout, scroll_layout, scroll_to_edge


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


class ChangingScrollOwner:
    def __init__(self, page):
        self.page = page
        self.top = 0
        self.height = 1000
        self.viewport = 400
        self.keys = []
        self.observer = None
        self.animation_pending = False
        self.completions = 0

    def focus(self):
        pass

    def metrics(self):
        return {"top": self.top, "height": self.height, "viewport": self.viewport,
                "max": max(0, self.height - self.viewport)}

    def press(self, key, **_options):
        self.keys.append(key)
        if self.observer is not None:
            self.observer["keys"] = [
                {"type": kind, "key": key, "trusted": True, "owner": True,
                 "defaultPrevented": self.page.consume_keys}
                for kind in ("keydown", "keyup")
            ]
        if self.page.stuck:
            return
        previous = self.top
        if key == "End":
            self.top = self.height - self.viewport
            if self.keys.count("End") == 1:
                # A delayed native content/layout update changes the endpoint
                # after the key was handled. The first End is now stale.
                self.height += 100
        elif key == "Home":
            if self.animation_pending:
                # Reversing at the numeric endpoint is not a completion signal.
                # The browser can still be finishing the previous native input.
                return
            self.top = 0
        if self.top != previous:
            self.animation_pending = self.page.defer_end
            if self.observer is not None:
                self.observer["scrollEvents"] += 1
                self.observer["settled"] = not self.animation_pending
                self.observer["scrollEnds"] += int(not self.animation_pending)

    def evaluate(self, script, _arg=None):
        if "new AbortController()" in script:
            self.observer = {"supported": True, "focused": True, "keys": [],
                             "scrollEvents": 0, "scrollEnds": 0, "settled": False}
            return True
        if "delete element.__tessKeyboardScroll" in script:
            self.observer = None
            return None
        if "element.__tessKeyboardScroll?.snapshot()" in script:
            return copy.deepcopy(self.observer)
        if "element.scrollHeight" in script:
            return self.metrics()
        if script == "element => element.scrollTop":
            return self.top
        raise AssertionError(f"Unexpected owner evaluation: {script}")


class ChangingScrollPage(SnapshotPage):
    def __init__(self, stuck=False, defer_end=False, emit_scrollend=True,
                 consume_keys=False):
        super().__init__(phone_snapshot())
        self.stuck = stuck
        self.defer_end = defer_end
        self.emit_scrollend = emit_scrollend
        self.consume_keys = consume_keys
        self.owner = ChangingScrollOwner(self)

    def get_by_role(self, role, **options):
        if (role, options.get("name")) != ("main", "Page content"):
            raise AssertionError("The existing main must own keyboard scrolling")
        return self.owner

    def wait_for_function(self, _script, arg=None, **_options):
        if arg and arg.get("waitForEnd"):
            if not self.emit_scrollend:
                raise TimeoutError("native scrollend never arrived")
            if self.owner.animation_pending:
                self.owner.animation_pending = False
                self.owner.completions += 1
                self.owner.observer["scrollEnds"] += 1
                self.owner.observer["settled"] = True
        current = self.owner.metrics()
        key = self.owner.keys[-1]
        reached = current["top"] >= current["max"] - 1 if key == "End" else current["top"] <= 1
        changed = arg is not None and any(current[k] != arg["previous"][k] for k in ("height", "viewport"))
        if not reached and not changed:
            raise TimeoutError("native owner did not reach the requested scroll edge")


class BrowserScrollLifecycleTests(unittest.TestCase):
    def test_extent_change_requires_another_real_key_before_strict_endpoint_proof(self):
        page = ChangingScrollPage()
        receipt = scroll_layout(page)
        self.assertEqual(page.owner.keys, ["End", "End", "Home"])
        self.assertEqual(receipt["scrolledTo"], 700)
        self.assertEqual(page.owner.top, 0)

    def test_a_stuck_owner_still_fails_with_phase_and_vertical_evidence(self):
        page = ChangingScrollPage(stuck=True)
        with self.assertRaisesRegex(AssertionError, 'End.*"top": 0.*"max": 600'):
            scroll_layout(page)
        self.assertEqual(page.owner.keys, ["End"])

    def test_numeric_endpoint_does_not_allow_reversal_before_native_scrollend(self):
        page = ChangingScrollPage(defer_end=True)
        receipt = scroll_layout(page)
        self.assertEqual(page.owner.top, 0)
        self.assertGreaterEqual(page.owner.completions, 2)
        self.assertTrue(receipt["end"]["attempts"][-1]["input"]["settled"])
        self.assertIsNone(page.owner.observer)

    def test_missing_native_completion_remains_a_failure_at_the_end_phase(self):
        page = ChangingScrollPage(defer_end=True, emit_scrollend=False)
        with self.assertRaisesRegex(AssertionError, "Native End.*scrollend"):
            scroll_layout(page)
        self.assertIsNone(page.owner.observer)

    def test_consumed_keyboard_input_is_rejected_even_without_scroll_range(self):
        page = ChangingScrollPage(consume_keys=True)
        page.owner.height = page.owner.viewport
        # Avoid this fixture's unrelated delayed-extent update.
        page.owner.keys.append("End")
        with self.assertRaisesRegex(AssertionError, "Native End.*defaultPrevented"):
            scroll_layout(page)
        self.assertIsNone(page.owner.observer)

    def test_fractional_near_edge_motion_still_requires_native_completion(self):
        for key in ("End", "Home"):
            with self.subTest(key=key):
                page = ChangingScrollPage(defer_end=True)
                page.owner.keys.append("End")
                page.owner.top = (page.owner.height - page.owner.viewport - 0.5
                                  if key == "End" else 0.5)
                receipt = scroll_to_edge(page, page.owner, key)
                self.assertEqual(page.owner.completions, 1)
                self.assertTrue(receipt["attempts"][-1]["input"]["settled"])
                self.assertIsNone(page.owner.observer)


if __name__ == "__main__":
    unittest.main()
