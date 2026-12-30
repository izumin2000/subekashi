"""
lib/song_search.py のテスト

song_search() のページネーション・統計情報・バリデーションエラー処理を検証する。
"""
import math
from datetime import datetime, timezone
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.exceptions import ValidationError
from subekashi.models import Author, AuthorAlias, Song, SongLink, SongTimeline
from subekashi.lib.song_search import song_search, DEFAULT_SIZE


def _create_songs(count, prefix="テスト曲"):
    return [Song.objects.create(title=f"{prefix}{i}") for i in range(count)]


class SongSearchStatisticsTest(TestCase):
    """song_search() の統計情報テスト"""

    def setUp(self):
        _create_songs(10)

    def test_statistics_contains_required_keys(self):
        _, stats = song_search({})
        self.assertIn("count", stats)
        self.assertIn("page", stats)
        self.assertIn("size", stats)
        self.assertIn("max_page", stats)

    def test_count_matches_total_songs(self):
        _, stats = song_search({})
        self.assertEqual(stats["count"], 10)

    def test_default_page_is_1(self):
        _, stats = song_search({})
        self.assertEqual(stats["page"], 1)

    def test_default_size_is_DEFAULT_SIZE(self):
        _, stats = song_search({})
        self.assertEqual(stats["size"], DEFAULT_SIZE)

    def test_max_page_calculated_correctly(self):
        _, stats = song_search({"size": "3"})
        expected = math.ceil(10 / 3)
        self.assertEqual(stats["max_page"], expected)

    def test_max_page_is_0_when_no_songs(self):
        # math.ceil(0 / size) = 0 が正しい動作
        Song.objects.all().delete()
        _, stats = song_search({})
        self.assertEqual(stats["max_page"], 0)


class SongSearchPaginationTest(TestCase):
    """song_search() のページネーションテスト"""

    def setUp(self):
        _create_songs(25)

    def test_page1_size10_returns_10_songs(self):
        qs, _ = song_search({"page": "1", "size": "10"})
        self.assertEqual(len(list(qs)), 10)

    def test_page3_size10_returns_5_songs(self):
        qs, _ = song_search({"page": "3", "size": "10"})
        self.assertEqual(len(list(qs)), 5)

    def test_page_exceeds_max_returns_empty(self):
        qs, _ = song_search({"page": "99", "size": "10"})
        self.assertEqual(len(list(qs)), 0)

    def test_invalid_page_defaults_to_page1(self):
        _, stats = song_search({"page": "abc"})
        self.assertEqual(stats["page"], 1)

    def test_invalid_size_defaults_to_DEFAULT_SIZE(self):
        _, stats = song_search({"size": "xyz"})
        self.assertEqual(stats["size"], DEFAULT_SIZE)

    def test_size_zero_defaults_to_DEFAULT_SIZE(self):
        _, stats = song_search({"size": "0"})
        self.assertEqual(stats["size"], DEFAULT_SIZE)

    def test_negative_size_defaults_to_DEFAULT_SIZE(self):
        _, stats = song_search({"size": "-1"})
        self.assertEqual(stats["size"], DEFAULT_SIZE)

    def test_negative_page_defaults_to_page1(self):
        _, stats = song_search({"page": "-5"})
        self.assertEqual(stats["page"], 1)

    def test_list_value_for_page_is_handled(self):
        _, stats = song_search({"page": ["2", "3"]})
        self.assertIsInstance(stats["page"], int)
        # clean_query_params はリストの先頭要素 "2" を使用する
        self.assertEqual(stats["page"], 2)


class SongSearchFilterTest(TestCase):
    """song_search() のフィルタリングテスト"""

    def setUp(self):
        self.target = Song.objects.create(title="検索対象曲タイトル")
        self.other = Song.objects.create(title="関係ない曲")

    def test_keyword_filter_narrows_results(self):
        qs, stats = song_search({"keyword": "検索対象"})
        titles = [s.title for s in qs]
        self.assertIn("検索対象曲タイトル", titles)
        self.assertNotIn("関係ない曲", titles)
        self.assertEqual(stats["count"], 1)

    def test_title_filter_narrows_results(self):
        qs, stats = song_search({"title": "検索対象"})
        self.assertEqual(stats["count"], 1)

    def test_is_deleted_filter(self):
        deleted = Song.objects.create(title="削除済み曲", is_deleted=True)
        _, stats = song_search({"is_deleted": "true"})
        self.assertEqual(stats["count"], 1)


class SongSearchIsLackFilterTest(TestCase):
    """is_lack フィルターのテスト（True・False・フィルタなしの3値）

    is_lack=False は filter_by_lack() を exclude() で否定するため、多値リレーション(imitates)や
    Exists を含む各条件で、True の結果と互いに素になり、合わせると全件になることを確認する。
    """

    def setUp(self):
        def add_link(song, url):
            SongLink.objects.create(url=url).songs.add(song)

        # 完成した曲（URLあり・歌詞あり・オリジナル模倣曲）。重複しないことを確認するためURLを2つ持たせる
        self.complete = Song.objects.create(title="完成曲", lyrics="歌詞あり", is_original=True)
        add_link(self.complete, "https://youtu.be/complete001")
        add_link(self.complete, "https://youtu.be/complete003")
        # 模倣元を持つ完成した曲（imitates の JOIN で判定がずれないことを確認する）
        self.complete_imitate = Song.objects.create(title="模倣元あり曲", lyrics="歌詞あり")
        self.complete_imitate.imitates.add(self.complete)
        add_link(self.complete_imitate, "https://youtu.be/complete002")
        # 歌詞なしのインスト曲（完成）
        self.complete_inst = Song.objects.create(title="インスト曲", lyrics="", is_inst=True, is_original=True)
        add_link(self.complete_inst, "https://youtu.be/complete004")
        # URLなしだが非公開/削除済みの曲（完成）
        self.complete_deleted = Song.objects.create(title="削除済み曲", lyrics="歌詞あり", is_original=True, is_deleted=True)
        # 未完成の曲: URLなしで非公開/削除済みでない
        self.lack = Song.objects.create(title="未完成曲", lyrics="歌詞あり", is_original=True)
        # 未完成の曲: 模倣元が無いすべあな界隈曲（imitates が空）
        self.lack_no_imitate = Song.objects.create(title="模倣元なし曲", lyrics="歌詞あり")
        add_link(self.lack_no_imitate, "https://youtu.be/lacksong001")
        # 未完成の曲: 歌詞が空文字列でインスト曲でない
        self.lack_no_lyrics = Song.objects.create(title="歌詞なし曲", lyrics="", is_original=True)
        add_link(self.lack_no_lyrics, "https://youtu.be/lacksong002")

        self.complete_ids = {self.complete.id, self.complete_imitate.id, self.complete_inst.id, self.complete_deleted.id}
        self.lack_ids = {self.lack.id, self.lack_no_imitate.id, self.lack_no_lyrics.id}

    def _search_ids(self, params):
        qs, _ = song_search({**params, "size": "100"})
        ids = [s.id for s in qs]
        self.assertEqual(len(ids), len(set(ids)))
        return set(ids)

    def test_is_lack_true_returns_only_lack_songs(self):
        self.assertEqual(self._search_ids({"is_lack": "True"}), self.lack_ids)

    def test_is_lack_false_excludes_lack_songs(self):
        self.assertEqual(self._search_ids({"is_lack": "False"}), self.complete_ids)

    def test_is_lack_not_specified_returns_all_songs(self):
        self.assertEqual(self._search_ids({}), self.complete_ids | self.lack_ids)

    def test_is_lack_true_and_false_are_disjoint_and_cover_all(self):
        lack_ids = self._search_ids({"is_lack": "True"})
        not_lack_ids = self._search_ids({"is_lack": "False"})
        self.assertTrue(lack_ids.isdisjoint(not_lack_ids))
        self.assertEqual(lack_ids | not_lack_ids, set(Song.objects.values_list("id", flat=True)))


class SongSearchWhitespaceTest(TestCase):
    """空白のみの検索語でもフィルタが適用されることのテスト（#1125）"""

    def setUp(self):
        Song.objects.create(title="全角　スペース")
        Song.objects.create(title="半角 スペース")
        Song.objects.create(title="空白なし", lyrics="歌詞　全角")

    def _titles(self, query):
        qs, _ = song_search(query)
        return {s.title for s in qs}

    def test_keyword_fullwidth_space_only(self):
        self.assertEqual(self._titles({"keyword": "　"}), {"全角　スペース", "空白なし"})

    def test_keyword_halfwidth_space_only(self):
        self.assertEqual(self._titles({"keyword": " "}), {"半角 スペース"})

    def test_title_fullwidth_space_only(self):
        titles = self._titles({"title": "　"})
        self.assertIn("全角　スペース", titles)
        self.assertNotIn("空白なし", titles)

    def test_lyrics_fullwidth_space_only(self):
        self.assertEqual(self._titles({"lyrics": "　"}), {"空白なし"})

    def test_keyword_surrounding_spaces_are_stripped(self):
        self.assertEqual(self._titles({"keyword": "　空白なし "}), {"空白なし"})

    def test_empty_keyword_does_not_filter(self):
        _, stats = song_search({"keyword": ""})
        self.assertEqual(stats["count"], 3)


class SongSearchIsSpecialFilterTest(TestCase):
    """is_special フィルターのテスト（True・False・フィルタなしの3値、#939）"""

    def setUp(self):
        self.special = Song.objects.create(title="スペシャルデザイン曲", is_special=True)
        self.normal = Song.objects.create(title="通常デザイン曲")

    def _search_ids(self, params):
        qs, _ = song_search({**params, "size": "100"})
        return [s.id for s in qs]

    def test_is_special_true_returns_only_special_songs(self):
        for value in ["True", "true"]:
            with self.subTest(value=value):
                self.assertEqual(self._search_ids({"is_special": value}), [self.special.id])

    def test_is_special_false_excludes_special_songs(self):
        for value in ["False", "false"]:
            with self.subTest(value=value):
                self.assertEqual(self._search_ids({"is_special": value}), [self.normal.id])

    def test_is_special_not_specified_returns_all_songs(self):
        self.assertCountEqual(self._search_ids({}), [self.special.id, self.normal.id])


class SongSearchIsCollabFilterTest(TestCase):
    """is_collab フィルターのテスト（True・False・フィルタなしの3値、#943）"""

    def setUp(self):
        self.author_a = Author.objects.create(name="合作検索作者A")
        self.author_b = Author.objects.create(name="合作検索作者B")
        self.collab = Song.objects.create(title="合作曲")
        self.collab.authors.add(self.author_a, self.author_b)
        self.single = Song.objects.create(title="単独曲")
        self.single.authors.add(self.author_a)

    def _search_ids(self, params):
        qs, _ = song_search({**params, "size": "100"})
        return [s.id for s in qs]

    def test_is_collab_true_returns_only_collab_songs(self):
        for value in ["True", "true"]:
            with self.subTest(value=value):
                self.assertEqual(self._search_ids({"is_collab": value}), [self.collab.id])

    def test_is_collab_false_excludes_collab_songs(self):
        for value in ["False", "false"]:
            with self.subTest(value=value):
                self.assertEqual(self._search_ids({"is_collab": value}), [self.single.id])

    def test_is_collab_not_specified_returns_all_songs(self):
        self.assertCountEqual(self._search_ids({}), [self.collab.id, self.single.id])

    def test_is_collab_with_author_filter_does_not_duplicate(self):
        """作者のフィルタ（authorsをJOINする）と組み合わせても合作の曲が重複しないこと"""
        self.assertEqual(self._search_ids({"is_collab": "True", "author": "合作検索作者"}), [self.collab.id])


class SongSearchIsOnTimelineFilterTest(TestCase):
    """is_on_timeline フィルターのテスト（指定した場合はis_subeanaを強制的にTrueにする、#1336）"""

    def setUp(self):
        self.listed = Song.objects.create(title="年表掲載の界隈曲", is_subeana=True)
        self.listed_xx = Song.objects.create(title="年表掲載の界隈外の曲", is_subeana=False)
        self.unlisted = Song.objects.create(title="年表未掲載の界隈曲", is_subeana=True)
        self.unlisted_xx = Song.objects.create(title="年表未掲載の界隈外の曲", is_subeana=False)
        for row, song in enumerate([self.listed, self.listed_xx], start=2):
            SongTimeline.objects.create(song=song, year=2024, sheet_id=1, row=row)

    def _search_ids(self, params):
        qs, _ = song_search({**params, "size": "100"})
        return [s.id for s in qs]

    def test_is_on_timeline_true_returns_only_listed_subeana_songs(self):
        for value in ["True", "true"]:
            with self.subTest(value=value):
                self.assertEqual(self._search_ids({"is_on_timeline": value}), [self.listed.id])

    def test_is_on_timeline_false_returns_only_unlisted_subeana_songs(self):
        for value in ["False", "false"]:
            with self.subTest(value=value):
                self.assertEqual(self._search_ids({"is_on_timeline": value}), [self.unlisted.id])

    def test_is_on_timeline_forces_is_subeana_true(self):
        for value, expected in [("True", self.listed), ("False", self.unlisted)]:
            with self.subTest(value=value):
                self.assertEqual(self._search_ids({"is_on_timeline": value, "is_subeana": "False"}), [expected.id])

    def test_is_on_timeline_not_specified_or_invalid_keeps_is_subeana(self):
        for params in [{}, {"is_on_timeline": ""}, {"is_on_timeline": "abc"}]:
            with self.subTest(params=params):
                self.assertCountEqual(
                    self._search_ids({**params, "is_subeana": "False"}),
                    [self.listed_xx.id, self.unlisted_xx.id],
                )

    def test_is_on_timeline_with_distinct_filter(self):
        """querysetを作り直すフィルタ（keyword）と組み合わせても絞り込まれること"""
        self.assertEqual(self._search_ids({"is_on_timeline": "True", "keyword": "年表"}), [self.listed.id])


class SongSearchImitateCountSortTest(TestCase):
    """模倣元の数・模倣曲の数のソートのテスト（#542）"""

    def setUp(self):
        # 模倣元の数: a=2, d=1, b=0, c=0 / 模倣曲の数: b=2, c=1, a=0, d=0
        self.song_a = Song.objects.create(title="模倣ソートA")
        self.song_b = Song.objects.create(title="模倣ソートB")
        self.song_c = Song.objects.create(title="模倣ソートC")
        self.song_d = Song.objects.create(title="模倣ソートD")
        self.song_a.imitates.add(self.song_b, self.song_c)
        self.song_d.imitates.add(self.song_b)

    def _search_titles(self, params):
        qs, _ = song_search({**params, "size": "100"})
        return [s.title for s in qs]

    def test_sort_by_imitate_count(self):
        # 数が同じ曲は登録日の遅い順
        cases = [
            ("-imitate_count", ["模倣ソートA", "模倣ソートD", "模倣ソートC", "模倣ソートB"]),
            ("imitate_count", ["模倣ソートC", "模倣ソートB", "模倣ソートD", "模倣ソートA"]),
            ("-imitated_count", ["模倣ソートB", "模倣ソートC", "模倣ソートD", "模倣ソートA"]),
            ("imitated_count", ["模倣ソートD", "模倣ソートA", "模倣ソートC", "模倣ソートB"]),
        ]
        for sort, expected in cases:
            with self.subTest(sort=sort):
                self.assertEqual(self._search_titles({"sort": sort}), expected)

    def test_sort_by_imitate_count_excludes_removed_songs(self):
        # ユーザーが削除した曲（#1239）は模倣元・模倣曲の数に数えず、結果にも含めない
        removed_1 = Song.objects.create(title="模倣ソート削除1", is_removed=True)
        removed_2 = Song.objects.create(title="模倣ソート削除2", is_removed=True)
        self.song_d.imitates.add(removed_1, removed_2)
        removed_1.imitates.add(self.song_c)
        removed_2.imitates.add(self.song_c)
        cases = [
            ("-imitate_count", ["模倣ソートA", "模倣ソートD", "模倣ソートC", "模倣ソートB"]),
            ("-imitated_count", ["模倣ソートB", "模倣ソートC", "模倣ソートD", "模倣ソートA"]),
        ]
        for sort, expected in cases:
            with self.subTest(sort=sort):
                self.assertEqual(self._search_titles({"sort": sort}), expected)

    def test_sort_by_imitate_count_with_distinct_filter(self):
        """distinctが適用されるフィルタと組み合わせても、重複せずソート順が維持されること"""
        cases = [
            ({"keyword": "模倣ソート", "sort": "-imitate_count"}, ["模倣ソートA", "模倣ソートD", "模倣ソートC", "模倣ソートB"]),
            ({"imitate": str(self.song_b.id), "sort": "-imitate_count"}, ["模倣ソートA", "模倣ソートD"]),
            ({"imitated": str(self.song_a.id), "sort": "-imitated_count"}, ["模倣ソートB", "模倣ソートC"]),
        ]
        for params, expected in cases:
            with self.subTest(params=params):
                self.assertEqual(self._search_titles(params), expected)

    def test_count_query_does_not_sort(self):
        """distinctが適用される場合、件数の取得では模倣曲の数を数えず、並び替えもしないこと（#1124）"""
        with CaptureQueriesContext(connection) as context:
            song_search({"keyword": "模倣ソート", "sort": "-imitated_count", "count": True})
        count_sqls = [query["sql"] for query in context.captured_queries if "COUNT(*)" in query["sql"]]
        self.assertEqual(len(count_sqls), 1)
        self.assertNotIn("subekashi_song_imitates", count_sqls[0])
        self.assertNotIn("ORDER BY", count_sqls[0])


class SongSearchSortWithFilterTest(TestCase):
    """sort と他フィルターを組み合わせた場合のソート順テスト（distinct適用後も維持されることを確認）"""

    def setUp(self):
        self.song_a = Song.objects.create(title="Aaa共通ワード")
        self.song_b = Song.objects.create(title="Bbb共通ワード")
        self.song_c = Song.objects.create(title="Ccc共通ワード")

    def test_keyword_with_sort_title_asc(self):
        qs, _ = song_search({"keyword": "共通ワード", "sort": "title", "size": "100"})
        titles = [s.title for s in qs]
        self.assertEqual(titles, ["Aaa共通ワード", "Bbb共通ワード", "Ccc共通ワード"])

    def test_keyword_with_sort_title_desc(self):
        qs, _ = song_search({"keyword": "共通ワード", "sort": "-title", "size": "100"})
        titles = [s.title for s in qs]
        self.assertEqual(titles, ["Ccc共通ワード", "Bbb共通ワード", "Aaa共通ワード"])

    def test_keyword_with_sort_id_asc(self):
        qs, _ = song_search({"keyword": "共通ワード", "sort": "id", "size": "100"})
        ids = [s.id for s in qs]
        self.assertEqual(len(ids), 3)
        self.assertEqual(ids, sorted(ids))

    def test_keyword_with_sort_id_desc(self):
        qs, _ = song_search({"keyword": "共通ワード", "sort": "-id", "size": "100"})
        ids = [s.id for s in qs]
        self.assertEqual(len(ids), 3)
        self.assertEqual(ids, sorted(ids, reverse=True))

    def test_title_filter_with_sort_title_asc(self):
        qs, _ = song_search({"title": "共通ワード", "sort": "title", "size": "100"})
        titles = [s.title for s in qs]
        self.assertEqual(titles, ["Aaa共通ワード", "Bbb共通ワード", "Ccc共通ワード"])

    def test_title_filter_with_sort_title_desc(self):
        qs, _ = song_search({"title": "共通ワード", "sort": "-title", "size": "100"})
        titles = [s.title for s in qs]
        self.assertEqual(titles, ["Ccc共通ワード", "Bbb共通ワード", "Aaa共通ワード"])


class SongSearchSortViewWithFilterTest(TestCase):
    """sort=view / sort=-view とフィルターの組み合わせテスト"""

    def setUp(self):
        # YouTube URL を持ち view 値が異なる3曲を作成（sort=view は YouTube フィルターと view>=1 を自動適用）
        for title, view, url_id in [
            ("共通ワードA", 300, "viewsorttest01"),
            ("共通ワードB", 100, "viewsorttest02"),
            ("共通ワードC", 200, "viewsorttest03"),
        ]:
            song = Song.objects.create(title=title, view=view)
            link = SongLink.objects.create(url=f"https://youtu.be/{url_id}")
            link.songs.add(song)

    def test_keyword_with_sort_view_asc(self):
        qs, _ = song_search({"keyword": "共通ワード", "sort": "view", "size": "100"})
        views = [s.view for s in qs]
        self.assertEqual(views, [100, 200, 300])

    def test_keyword_with_sort_view_desc(self):
        qs, _ = song_search({"keyword": "共通ワード", "sort": "-view", "size": "100"})
        views = [s.view for s in qs]
        self.assertEqual(views, [300, 200, 100])


class SongSearchSortUploadTimeExcludesNullTest(TestCase):
    """sort=upload_time / sort=-upload_time 使用時に upload_time が null の曲を除外するテスト（issue #1072）"""

    def setUp(self):
        self.with_time = Song.objects.create(
            title="共通ワードUpload時刻あり",
            upload_time=datetime(2024, 1, 1, tzinfo=timezone.utc),
        )
        link = SongLink.objects.create(url="https://youtu.be/uploadtimetest01")
        link.songs.add(self.with_time)

        self.without_time = Song.objects.create(title="共通ワードUpload時刻なし")
        link2 = SongLink.objects.create(url="https://youtu.be/uploadtimetest02")
        link2.songs.add(self.without_time)

    def test_sort_upload_time_asc_excludes_null(self):
        qs, stats = song_search({"keyword": "共通ワード", "sort": "upload_time", "size": "100"})
        song_ids = [s.id for s in qs]
        self.assertEqual(stats["count"], 1)
        self.assertIn(self.with_time.id, song_ids)
        self.assertNotIn(self.without_time.id, song_ids)

    def test_sort_upload_time_desc_excludes_null(self):
        qs, stats = song_search({"keyword": "共通ワード", "sort": "-upload_time", "size": "100"})
        song_ids = [s.id for s in qs]
        self.assertEqual(stats["count"], 1)
        self.assertIn(self.with_time.id, song_ids)
        self.assertNotIn(self.without_time.id, song_ids)


class SongSearchSortWithAuthorFilterTest(TestCase):
    """author フィルターと sort の組み合わせテスト（author も distinct() を引き起こす）"""

    def setUp(self):
        author = Author.objects.create(name="共通作者")
        self.song_a = Song.objects.create(title="Aaa曲")
        self.song_b = Song.objects.create(title="Bbb曲")
        self.song_c = Song.objects.create(title="Ccc曲")
        for song in [self.song_a, self.song_b, self.song_c]:
            song.authors.add(author)

    def test_author_filter_with_sort_title_asc(self):
        qs, _ = song_search({"author": "共通作者", "sort": "title", "size": "100"})
        titles = [s.title for s in qs]
        self.assertEqual(titles, ["Aaa曲", "Bbb曲", "Ccc曲"])

    def test_author_filter_with_sort_title_desc(self):
        qs, _ = song_search({"author": "共通作者", "sort": "-title", "size": "100"})
        titles = [s.title for s in qs]
        self.assertEqual(titles, ["Ccc曲", "Bbb曲", "Aaa曲"])


class SongSearchAuthorAliasBidirectionalTest(TestCase):
    """author/author_exact/keywordフィルターの別名（双方向）対応の結合テスト

    issue #969本文のシナリオ（foo/foo_sub）に準じるが、owner/targetの名前は
    互いに部分文字列関係にならないものを使う。片方がもう片方を含む名前だと、
    素の作者名一致（icontains/contains）だけで逆方向テストが偶然パスしてしまい、
    別名解決コードを経由したかどうかを検証できないため。
    """

    def setUp(self):
        self.owner = Author.objects.create(name="検索ヤマダ")
        self.target = Author.objects.create(name="検索ササキ")
        self.song1 = Song.objects.create(title="検索Song1")
        self.song1.authors.add(self.owner)
        self.song2 = Song.objects.create(title="検索Song2")
        self.song2.authors.add(self.target)
        AuthorAlias.objects.create(name="検索ササキ", author=self.owner, alias_type="past")

    def test_author_filter_forward_alias_matches_both_songs(self):
        qs, stats = song_search({"author": "検索ササキ", "size": "100"})
        titles = {s.title for s in qs}
        self.assertEqual(stats["count"], 2)
        self.assertIn("検索Song1", titles)
        self.assertIn("検索Song2", titles)

    def test_author_filter_reverse_alias_matches_both_songs(self):
        # "検索ヤマダ"は"検索ササキ"の部分文字列ではないため、逆方向ロジックが
        # なければ検索Song2はヒットしない
        qs, stats = song_search({"author": "検索ヤマダ", "size": "100"})
        titles = {s.title for s in qs}
        self.assertEqual(stats["count"], 2)
        self.assertIn("検索Song1", titles)
        self.assertIn("検索Song2", titles)

    def test_author_exact_reverse_alias_matches_both_songs(self):
        qs, stats = song_search({"author_exact": "検索ヤマダ", "size": "100"})
        titles = {s.title for s in qs}
        self.assertEqual(stats["count"], 2)
        self.assertIn("検索Song1", titles)
        self.assertIn("検索Song2", titles)

    def test_keyword_filter_reverse_alias_matches_both_songs(self):
        qs, stats = song_search({"keyword": "検索ヤマダ", "size": "100"})
        titles = {s.title for s in qs}
        self.assertEqual(stats["count"], 2)
        self.assertIn("検索Song1", titles)
        self.assertIn("検索Song2", titles)


class SongSearchValidationErrorTest(TestCase):
    """song_search() のバリデーションエラーテスト"""

    def test_invalid_sort_raises_validation_error(self):
        with self.assertRaises(ValidationError):
            song_search({"sort": "invalid_field_xyz"})

    def test_zero_view_gte_raises_validation_error(self):
        # バリデーターは1以上を要求するため、0はエラーになる
        with self.assertRaises(ValidationError):
            song_search({"view_gte": "0"})

    def test_zero_like_gte_raises_validation_error(self):
        # バリデーターは1以上を要求するため、0はエラーになる
        with self.assertRaises(ValidationError):
            song_search({"like_gte": "0"})

    def test_title_too_long_raises_validation_error(self):
        with self.assertRaises(ValidationError):
            song_search({"title": "あ" * 501})


class SongSearchAutoYoutubeFilterDuplicateTest(TestCase):
    """auto YouTube フィルター適用時に複数リンクを持つ曲が重複しないことを検証"""

    def setUp(self):
        self.song_a = Song.objects.create(
            title="YouTube曲A（リンク2本）",
            upload_time=datetime(2024, 1, 1, tzinfo=timezone.utc),
            view=100,
        )
        self.song_b = Song.objects.create(
            title="YouTube曲B（リンク1本）",
            upload_time=datetime(2024, 1, 2, tzinfo=timezone.utc),
            view=200,
        )
        # song_a に YouTube リンクを2本追加（重複の原因となるケース）
        link1 = SongLink.objects.create(url="https://youtu.be/aaa111")
        link1.songs.add(self.song_a)
        link2 = SongLink.objects.create(url="https://youtu.be/aaa222")
        link2.songs.add(self.song_a)
        # song_b に YouTube リンクを1本追加
        link3 = SongLink.objects.create(url="https://youtu.be/bbb111")
        link3.songs.add(self.song_b)

    def _assert_no_duplicate(self, params):
        """返ってきた曲に重複がなく、期待する2曲が含まれることを検証するヘルパー"""
        songs, stats = song_search({**params, "size": "100"})
        song_ids = [s.id for s in songs]
        self.assertEqual(stats["count"], 2)
        self.assertEqual(len(song_ids), 2)
        self.assertEqual(len(set(song_ids)), 2)
        self.assertIn(self.song_a.id, song_ids)
        self.assertIn(self.song_b.id, song_ids)

    def test_sort_upload_time_no_duplicate(self):
        """has_youtube_sort パス: sort=upload_time のみ指定時に重複しない"""
        self._assert_no_duplicate({"sort": "upload_time"})

    def test_sort_upload_time_same_count_as_explicit_mediatypes(self):
        """sort=upload_time と sort=upload_time&mediatypes=youtube の件数が一致する"""
        _, stats_auto = song_search({"sort": "upload_time", "size": "100"})
        _, stats_explicit = song_search({"sort": "upload_time", "mediatypes": "youtube", "size": "100"})
        self.assertEqual(stats_auto["count"], 2)
        self.assertEqual(stats_auto["count"], stats_explicit["count"])

    def test_upload_time_gte_filter_no_duplicate(self):
        """has_youtube_filter パス: upload_time_gte 指定時に重複しない"""
        self._assert_no_duplicate({"upload_time_gte": "2024-01-01T00:00:00Z"})

    def test_view_lte_filter_no_duplicate(self):
        """has_youtube_filter パス: view_lte 指定時に重複しない"""
        self._assert_no_duplicate({"view_lte": "500"})
