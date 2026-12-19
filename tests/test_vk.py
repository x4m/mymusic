import json
import unittest

from tools.import_vk import parse_duration, parse_page
from tools.match_vk import match
from tools.review import pages


def audio(key, disabled=False):
    duration = '' if disabled else '<span class="vkuiTypography__host">1:02:03</span>'
    return f"""
        <div data-sortable-id="{key}">
          <div data-audio-id="91_{key}" data-testentitytag="audio">
            <div aria-disabled="{str(disabled).lower()}">
              <span class="vkuiTypography__host extra">
                <a href="/unused">A &amp; B | C<span>Live</span></a>
              </span>
              <div class="vkuiTypography__host">
                <span>One, Two</span>, <span>Three</span>
              </div>
              {duration}
              <div role="group"><span class="vkuiTypography__host">Private menu</span></div>
            </div>
          </div>
        </div>
    """


class ImportTests(unittest.TestCase):
    def test_only_visible_music_fields_survive(self):
        page = '<script>' + audio(1) + '</script>' + audio(2) + audio(3, True)
        doc = parse_page(page + '<span class="vkuiTypography__host">Private profile</span>', "vk-1", 2)
        first, second = doc["tracks"]
        self.assertEqual(first["artists"], ["One, Two", "Three"])
        self.assertEqual(first["title"], "A & B | C")
        self.assertEqual(first["version"], "Live")
        self.assertEqual(first["duration_ms"], 3723000)
        self.assertEqual(second["track_id"], "91_3")
        self.assertIsNone(second["duration_ms"])
        self.assertTrue(second["ui_disabled"])
        self.assertNotIn("Private", json.dumps(doc))
        self.assertNotIn("/unused", json.dumps(doc))

    def test_partial_or_misaligned_export_fails(self):
        for html in ("", audio(4).split('role="group"')[0], audio(4).replace("91_4", "91_7")):
            with self.assertRaises(ValueError):
                parse_page(html, "vk-1")
        with self.assertRaises(ValueError):
            parse_page(audio(4), "vk-1", 2)
        with self.assertRaises(ValueError):
            parse_duration("4:70")

    def test_repeat_observations_keep_their_positions(self):
        doc = parse_page(audio(1) * 2, "vk-1")
        self.assertEqual([r["position"] for r in doc["tracks"]], [0, 1])
        report = pages(doc, {"vk:91_1": {"match_status": "unmatched"}})
        self.assertEqual(report["vk-1-unmatched.md"].count("A &amp; B \\| C"), 2)


def entry(key, title="Example", artist="Example Band", version=None, length=180000):
    return {"id": key, "title": title, "version": version, "artists": [artist], "duration_ms": length}


class MatchTests(unittest.TestCase):
    def test_missing_time_version_and_duration_conflicts_need_review(self):
        for other in (entry("ym:1", length=None), entry("ym:1", length=190000),
                      entry("ym:1", version="live"), entry("ym:1", title="Example (live)")):
            vk = entry("vk:1_1")
            match([vk], [other])
            self.assertEqual(vk["match_status"], "review")

    def test_title_only_is_insufficient_and_exact_match_requires_unique_pair(self):
        vk = entry("vk:1_1")
        match([vk], [entry("ym:2", artist="A different band")])
        self.assertEqual(vk["match_status"], "unmatched")
        match([vk], [entry("ym:2", title=" EXAMPLE ", length=183000)])
        self.assertEqual(vk["match_status"], "likely")
        match([vk], [entry("ym:2"), entry("ym:3")])
        self.assertEqual(vk["match_status"], "review")
        match([vk, entry("vk:1_2")], [entry("ym:2")])
        self.assertEqual(vk["match_status"], "review")
