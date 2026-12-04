"""公開ページの回帰テスト（headless Chromium）。

正解データを取り込んだ DB から JSON を書き出し、今の HTML/JS と組み合わせて表示結果を取り出す。
その結果が、DB 化する前の画面の結果（fixtures/expected/frontend.json）と一致することを確かめる。
Chromium がない環境では skip する。
"""
import copy
import json
import re
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from django.test import tag

from catalog.exporter import write_all

from .e2e import runner
from .helpers import LegacyDataTestCase


@tag("e2e")
@unittest.skipUnless(runner.chromium_path(), "Chromium がないので画面のテストを飛ばします")
@unittest.skipUnless((runner.SITE_DIR / "index.html").exists(),
                     f"公開サイトのリポジトリ（{runner.SITE_DIR}）がないので画面のテストを飛ばします")
class FrontendRegressionTests(LegacyDataTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        with tempfile.TemporaryDirectory() as json_dir, tempfile.TemporaryDirectory() as site_dir:
            write_all(json_dir)
            runner.build_site(site_dir, json_dir=json_dir)
            cls.actual = runner.collect(site_dir)
            lives = json.loads((Path(json_dir) / "setlist.json").read_text(encoding="utf-8"))
            songs = json.loads((Path(json_dir) / "song.json").read_text(encoding="utf-8"))
        # オンラインの公演で聴いた曲は、未回収チェックでいつも未回収にした（以前は回収済み）
        cls.online = {live["id"] for live in lives if live.get("venue") == "オンライン開催"}
        cls.catalog_size = Counter(s["artist"] for s in songs if not s.get("same_as") and not s.get("cover"))
        cls.expected = json.loads(runner.EXPECTED_FILE.read_text(encoding="utf-8"))
        # DB 化で意図して変わる点：月がゼロ埋め（"03"）されていたイベントが、カレンダーに出るようになる
        cls.expected = copy.deepcopy(cls.expected)
        cls.expected["calendar"]["events"] += 1
        # 披露回数は、1 公演で同じ曲を 2 回歌ったら 2 回と数えるようにした（以前は公演の数）。増える分を足す
        extra = Counter()
        for live in lives:
            titles = [t for key in ("setlist", "encore", "Wencore") for item in live.get(key) or []
                      for t in (item["medley"] if isinstance(item, dict) else [item])]
            for title, n in Counter(titles).items():
                extra[title] += n - 1
        for rows in cls.expected["index"].values():
            for row in rows:
                row[1] = str(int(row[1]) + extra[row[0]])
        for key, text in cls.expected["sub"].items():
            if key.startswith("search:"):
                title = key[len("search:"):]
                cls.expected["sub"][key] = re.sub(r"(\d+)回$", lambda m: f"{int(m.group(1)) + extra[title]}回", text)

    def test_index_counts(self):
        self.assertEqual(self.actual["index"], self.expected["index"])

    def test_tour_options_and_tables(self):
        self.assertEqual(self.actual["tour"], self.expected["tour"])

    def test_checklists(self):
        for page in ("my.html", "my_c.html", "my_f.html"):
            with self.subTest(page=page):
                expected = self.expected[page]
                # 旧版の my_c.html にあった存在しない公演ID（取り込みで除外している）
                expected["items"] = [i for i in expected["items"] if i["id"] != "2020120501"]
                expected["missing"].pop("2020120501", None)
                artist = {"my.html": "小倉唯", "my_c.html": "石原夏織", "my_f.html": "ゆいかおり"}[page]
                for live_id in self.online & expected["missing"].keys():
                    expected["missing"][live_id] = f"未回収楽曲数: {self.catalog_size[artist]}"
                self.assertEqual(self.actual[page]["items"], expected["items"])
                self.assertEqual(self.actual[page]["missing"], expected["missing"])

    def test_calendar_and_event(self):
        self.assertEqual(self.actual["calendar"], self.expected["calendar"])
        self.assertEqual(self.actual["event"], self.expected["event"])
        self.assertEqual(self.actual["event"]["absoluteLinks"], 0)

    def test_sub_pages(self):
        self.assertEqual(self.actual["sub"], self.expected["sub"])
