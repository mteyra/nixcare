"""Window accounting regressions with explicit expected durations."""

import itertools
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "modules"))
import activity_intersector as ai


def event(start, end, **data):
    return {"timestamp": start, "duration": end - start, "data": data}


class ActivityWindowsTests(unittest.TestCase):
    def test_newer_afk_survives_window_clipping_in_any_response_order(self):
        events = [
            event(0, 200, status="not-afk"),
            event(50, 150, status="afk"),
            event(150, 200, status="not-afk"),
        ]
        for order in itertools.permutations(events):
            with self.subTest(order=order):
                summary = ai.compute_screen_time_summary(
                    order, [event(0, 200, app="firefox")], {}, 100, 200
                )
                self.assertEqual(summary["total_tracked_seconds"], 100)
                self.assertEqual(summary["active_screen_seconds"], 50)
                self.assertEqual(summary["apps"], [{"app": "firefox", "seconds": 50}])

    def test_latest_window_and_tab_crossing_boundary_keep_their_priority(self):
        summary = ai.compute_screen_time_summary(
            [event(0, 200, status="not-afk")],
            [event(50, 200, app="firefox"), event(0, 200, app="kitty")],
            {"firefox": [event(60, 200, url="https://new.example"),
                         event(0, 200, url="https://old.example")]},
            100, 200,
        )
        self.assertEqual(summary["apps"], [{"app": "firefox", "seconds": 100}])
        self.assertEqual(summary["browser_tabs"][0]["site"], "new.example")
        self.assertEqual(summary["browser_tabs"][0]["seconds"], 100)
        self.assertEqual(len(summary["browser_tabs"]), 1)

    def test_missing_idle_evidence_does_not_turn_open_window_into_active_time(self):
        summary = ai.compute_screen_time_summary(
            [], [event(0, 100, app="firefox")],
            {"firefox": [event(0, 100, url="https://example.org")]}, 0, 100
        )
        self.assertEqual(summary["total_tracked_seconds"], 100)
        self.assertFalse(summary["active_measurement_available"])
        self.assertEqual(summary["active_screen_seconds"], 0)
        self.assertEqual(summary["apps"], [])
        self.assertEqual(summary["browser_tabs"], [])

    def test_whitespace_in_app_names_has_consistent_browser_attribution(self):
        summary = ai.compute_screen_time_summary(
            [event(0, 10, status="not-afk")],
            [event(0, 10, app=" Firefox ")],
            {"firefox": [event(0, 10, url="https://example.org")]}, 0, 10
        )
        self.assertEqual(summary["browser_focus"]["firefox"], 10)
        self.assertEqual(summary["browser_tabs"][0]["seconds"], 10)
        self.assertTrue(ai.is_browser_app(" Firefox "))
        self.assertFalse(ai.is_browser_app({"app": "firefox"}))

    def test_malformed_labels_do_not_discard_valid_intervals(self):
        summary = ai.compute_screen_time_summary(
            [event(0, 10, status="not-afk")],
            [event(0, 5, app=123), event(5, 10, app="firefox")],
            {"firefox": [event(5, 10, url={"bad": True}, title=["bad"])]}, 0, 10
        )
        self.assertEqual(summary["active_screen_seconds"], 10)
        self.assertEqual(summary["browser_tabs"][0]["site"], "(browser)")
        self.assertTrue(summary["invariants_passed"])

    def test_invalid_windows_are_rejected(self):
        for start, end in ((0, float("nan")), (0, float("inf")), (10, 5)):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                ai.compute_screen_time_summary([], [], {}, start, end)

    def test_rounding_cannot_enlarge_a_fractional_window(self):
        summary = ai.compute_screen_time_summary(
            [event(0, 1, status="not-afk")], [event(0, 1, app="firefox")], {}, 0, 0.06
        )
        self.assertEqual(summary["window_seconds"], 0.06)
        self.assertLessEqual(summary["active_screen_seconds"], 0.06)
        self.assertLessEqual(summary["total_tracked_seconds"], 0.06)
        self.assertTrue(ai.verify_invariants(summary, tolerance=0))

    def test_verifier_rejects_nonfinite_negative_and_unattributed_time(self):
        valid = dict(window_seconds=10, total_tracked_seconds=10,
                     active_screen_seconds=10, apps=[], browser_focus={}, browser_tabs=[])
        for value in (float("nan"), float("inf"), -1):
            self.assertFalse(ai.verify_invariants({**valid, "active_screen_seconds": value}))
        self.assertFalse(ai.verify_invariants({
            **valid, "browser_tabs": [{"browser": "firefox", "seconds": 2}]
        }))
        self.assertFalse(ai.verify_invariants({
            **valid, "browser_focus": {"firefox": 10},
            "browser_tabs": [{"browser": "firefox", "seconds": 2, "audible_seconds": 3}],
        }))

    def test_audible_video_exempts_focused_browser_from_3min_afk_cutoff(self):
        # 20-minute video (0..1200) followed by 20 minutes paused/idle (1200..2400).
        # User only touches mouse in the first 3 minutes (0..180).
        afk_events = [
            event(0, 180, status="not-afk"),
            event(180, 2400, status="afk"),
        ]
        win_events = [
            event(0, 2400, app="firefox", title="Lecture - YouTube — Mozilla Firefox"),
        ]
        web_events = {
            "firefox": [
                event(0, 1200, url="https://www.youtube.com/watch?v=abc", title="Lecture - YouTube", audible=True),
                event(1200, 2400, url="https://www.youtube.com/watch?v=abc", title="Lecture - YouTube", audible=False),
            ]
        }
        summary = ai.compute_screen_time_summary(afk_events, win_events, web_events, 0, 2400)
        self.assertTrue(summary["invariants_passed"])
        self.assertEqual(summary["total_tracked_seconds"], 2400)
        self.assertEqual(summary["input_active_seconds"], 180)
        self.assertEqual(summary["media_active_seconds"], 1020)
        self.assertEqual(summary["active_screen_seconds"], 1200)
        self.assertEqual(summary["daytime_idle_seconds"], 1200)
        self.assertEqual(summary["apps"], [{"app": "firefox", "seconds": 1200}])
        self.assertEqual(summary["browser_tabs"][0]["site"], "www.youtube.com")
        self.assertEqual(summary["browser_tabs"][0]["seconds"], 1200)
        self.assertEqual(summary["browser_tabs"][0]["audible_seconds"], 1200)

    def test_audio_only_music_site_does_not_bypass_afk_cutoff(self):
        afk_events = [
            event(0, 180, status="not-afk"),
            event(180, 1200, status="afk"),
        ]
        win_events = [
            event(0, 1200, app="firefox", title="Playlist — Mozilla Firefox"),
        ]
        web_events = {
            "firefox": [
                event(0, 1200, url="https://open.spotify.com/playlist/123", title="Playlist", audible=True),
            ]
        }
        summary = ai.compute_screen_time_summary(afk_events, win_events, web_events, 0, 1200)
        self.assertTrue(summary["invariants_passed"])
        self.assertEqual(summary["input_active_seconds"], 180)
        self.assertEqual(summary["media_active_seconds"], 0)
        self.assertEqual(summary["active_screen_seconds"], 180)
        self.assertEqual(summary["browser_tabs"][0]["site"], "open.spotify.com")
        self.assertEqual(summary["browser_tabs"][0]["seconds"], 180)

    def test_multi_window_zero_duration_heartbeats_recover_focused_tab_and_ignore_background_window(self):
        # Foreground window watches YouTube (0..300) while a second unfocused Firefox window
        # pulses Rommelweb every 60s, causing aw-server to store duration=0 on all heartbeats.
        afk_events = [event(0, 180, status="not-afk"), event(180, 300, status="afk")]
        win_events = [
            event(0, 300, app="firefox", title=" Climbing Film - YouTube — Mozilla Firefox "),
        ]
        heartbeats = []
        for t in (0, 60, 120, 180, 240):
            heartbeats.append({
                "timestamp": t,
                "duration": 0.0,
                "data": {"url": "https://www.youtube.com/watch?v=climb", "title": "Climbing Film - YouTube", "audible": True},
            })
            heartbeats.append({
                "timestamp": t + 5,
                "duration": 0.0,
                "data": {"url": "http://127.0.0.1:4186/rommelweb/", "title": "Rommelweb — Find your people.", "audible": False},
            })
        summary = ai.compute_screen_time_summary(
            afk_events, win_events, {"firefox": heartbeats}, 0, 300
        )
        self.assertTrue(summary["invariants_passed"])
        self.assertEqual(summary["active_screen_seconds"], 300)
        self.assertEqual(summary["media_active_seconds"], 120)
        self.assertEqual(len(summary["browser_tabs"]), 1)
        self.assertEqual(summary["browser_tabs"][0]["site"], "www.youtube.com")
        self.assertEqual(summary["browser_tabs"][0]["seconds"], 300)
        self.assertEqual(summary["browser_tabs"][0]["audible_seconds"], 300)


    def test_labels_split_listed_sites_and_terminals_without_double_counting(self):
        afk = [event(0, 400, status="not-afk")]
        windows = [
            event(0, 100, app="firefox", title="x"),
            event(100, 200, app="kitty", title="Laptop-widget MP8 screen time"),
            event(200, 260, app="kitty", title="git status /e/nixos"),
            event(260, 300, app="kitty", title="ubuntu@fau: ~"),
            event(300, 400, app="Logseq", title="journal"),
        ]
        web = {"firefox": [
            event(0, 40, url="https://www.youtube.com/watch?v=1", title="v"),
            event(40, 70, url="https://claude.ai/chat/1", title="c"),
            event(70, 100, url="https://news.example.org/a", title="n"),
        ]}
        summary = ai.compute_screen_time_summary(afk, windows, web, 0, 400)
        labels = {x["label"]: x["seconds"] for x in summary["labels"]}
        self.assertEqual(labels, {
            "YouTube": 40, "claude.ai": 30, "firefox": 30,
            "Claude Code": 100, "kitty-shell": 100, "Logseq": 100,
        })
        self.assertEqual(sum(labels.values()), summary["active_screen_seconds"])
        self.assertNotIn("news.example.org", labels)

    def test_custom_site_labels_replace_the_defaults(self):
        afk = [event(0, 100, status="not-afk")]
        windows = [event(0, 100, app="firefox", title="x")]
        web = {"firefox": [event(0, 100, url="https://www.studon.fau.de/x", title="s")]}
        summary = ai.compute_screen_time_summary(afk, windows, web, 0, 100, site_labels={"youtube.com": "YouTube"})
        self.assertEqual(summary["labels"], [{"label": "firefox", "seconds": 100}])

    def test_terminal_titles(self):
        for title, label in [
            ("Claude Code", "Claude Code"), ("claude ~", "Claude Code"),
            ("Brain v0 Agentic Secretary build", "Claude Code"),
            ("~", "kitty-shell"), ("fau ~", "kitty-shell"), ("", "kitty-shell"),
            ("health-sync --since /e/nixos", "kitty-shell"), ("og77emaw@cip1e0: ~", "kitty-shell"),
        ]:
            with self.subTest(title=title):
                self.assertEqual(ai.window_label("kitty", title), label)
        self.assertEqual(ai.window_label("firefox", "anything"), "firefox")

    def test_hourly_splits_active_time_at_clock_hours(self):
        import time as _t
        base = _t.mktime((2026, 11, 27, 10, 50, 0, 0, 0, -1))
        afk = [event(base, base + 1200, status="not-afk")]
        summary = ai.compute_screen_time_summary(afk, [event(base, base + 1200, app="kitty", title="~")], {}, base, base + 1200)
        self.assertEqual([h["seconds"] for h in summary["hourly"]], [600, 600])
        self.assertEqual(_t.localtime(summary["hourly"][1]["start"]).tm_hour, 11)

if __name__ == "__main__":
    unittest.main()


class BrowserIntervalScalingTests(unittest.TestCase):
    """Each browser window is intersected with only the tab intervals that can
    overlap it (activity_intersector.overlapping). The answers must be the
    ones the whole list gives, and a day and a half of busy browsing must stay
    far inside the daemon's 20 s budget."""

    @staticmethod
    def busy(hours, seed, switch=8.0, beat=5.0):
        import random
        rnd = random.Random(seed)
        end = 200_000.0
        start = end - hours * 3600
        afk, windows, tabs = [], [], []
        t = start
        while t < end:
            d = rnd.uniform(0.2, 2.0) * switch
            title = f"Page {rnd.randint(1, 60)}"
            if rnd.random() < 0.5:
                shown = title if rnd.random() < 0.5 else "Other " + title
                windows.append(event(t, t + d, app="firefox", title=shown + " — Mozilla Firefox"))
                u = t - rnd.uniform(0, beat)
                while u < t + d:
                    length = 0.0 if rnd.random() < 0.2 else rnd.uniform(0, 2 * beat)
                    tabs.append(event(u, u + length, url=f"https://s{rnd.randint(1, 9)}.example/", title=title,
                                      audible=rnd.random() < 0.1))
                    u += beat
            else:
                windows.append(event(t, t + d, app="kitty", title="fish"))
            afk.append(event(t, t + d, status="afk" if rnd.random() < 0.1 else "not-afk"))
            t += d
        return afk, windows, {"firefox": tabs}, start, end

    def test_same_answers_as_intersecting_with_every_tab_interval(self):
        whole = lambda ivs, ends, start, end: ivs  # noqa: E731 (the old behaviour)
        for seed in range(6):
            with self.subTest(seed=seed):
                args = self.busy(2, seed)
                fast = ai.compute_screen_time_summary(*args)
                original = ai.overlapping
                ai.overlapping = whole
                try:
                    slow = ai.compute_screen_time_summary(*args)
                finally:
                    ai.overlapping = original
                self.assertEqual(fast, slow)

    def test_a_day_and_a_half_of_busy_browsing_stays_fast(self):
        import time
        args = self.busy(39, 1)
        started = time.monotonic()
        ai.compute_screen_time_summary(*args)
        # quadratic before the fix: about 8 s on the same machine as 0.25 s now
        self.assertLess(time.monotonic() - started, 4.0)
