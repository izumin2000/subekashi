"""
song_title テンプレートタグのテスト

visible_title(): 結合文字で始まるタイトルに、土台の点線の丸（◌）を付けることを検証する（#1371）。
"""
from django.template import Context, Template
from django.test import SimpleTestCase

from subekashi.templatetags.song_title import visible_title


class VisibleTitleTest(SimpleTestCase):
    """visible_title() のテスト"""

    def test_title_of_only_combining_mark_gets_base(self):
        self.assertEqual(visible_title("\u0307"), "\u25cc\u0307")

    def test_other_combining_marks_get_base(self):
        self.assertEqual(visible_title("\u0323"), "\u25cc\u0323")
        self.assertEqual(visible_title("\u0307\u0307"), "\u25cc\u0307\u0307")

    def test_title_starting_with_combining_mark_gets_base(self):
        self.assertEqual(visible_title("\u0307[short]"), "\u25cc\u0307[short]")

    def test_normal_title_is_unchanged(self):
        self.assertEqual(visible_title("鏡"), "鏡")
        self.assertEqual(visible_title("[short]"), "[short]")

    def test_combining_mark_after_base_is_unchanged(self):
        self.assertEqual(visible_title("e\u0301"), "e\u0301")
        self.assertEqual(visible_title("鏡\u0307"), "鏡\u0307")

    def test_empty_title_is_unchanged(self):
        self.assertEqual(visible_title(""), "")

    def test_title_is_escaped_in_template(self):
        template = Template("{% load song_title %}{{ title|visible_title }}")
        self.assertEqual(template.render(Context({"title": "\u0307<b>"})), "\u25cc\u0307&lt;b&gt;")
