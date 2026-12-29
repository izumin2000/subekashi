"""
lib/timeline_import.py のテスト（すべあな界隈年表から曲を登録・更新する、#52）

モチーフ列から模倣元のタイトルを取り出す処理と、年表の行から曲を新規作成・更新する処理を検証する。
行のURL（URL列・URL2列）が登録されている曲を更新し、どのURLも登録されていなければ新規作成する。
どのURLも登録されていなくても、歌詞列の曲とタイトルか作者が一致すればその曲を更新する。
タイトル・作者は更新せず、URL・模倣は追加のみ、カテゴリは年表の値にする。ロックされた曲は更新しない。Historyの編集者はid=1のEditor。
"""
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase

from subekashi.lib.timeline import TimelineRow
from subekashi.lib.timeline_import import (
    get_author_names,
    get_motif1_title,
    get_motif2_titles,
    get_song_urls,
    import_timeline,
)
from subekashi.models import Author, Editor, History, Prush, Song, SongLink, SongTimeline


def make_row(**fields):
    values = {
        "year": 2024, "row": 2, "date": None, "premiere_rush": "", "title": "曲", "author": "作者", "badge": "",
        "category": "曲", "motif1": "", "motif2": "", "urls": ["https://youtu.be/aaaaaaaaaaa"], "decode_date": "",
        "decode_urls": [], "lyrics_url": "", "distribution": "", "distribution2": "", "distribution_urls": [], "notes": [],
        "sheet_id": 1000,
    }
    values.update(fields)
    return TimelineRow(**values)


def create_song(title, author="作者", urls=(), **fields):
    song = Song.objects.create(title=title, **fields)
    song.authors.add(Author.objects.get_or_create(name=author)[0])
    for url in urls:
        SongLink.objects.get_or_create(url=url)[0].songs.add(song)
    return song


def song_urls(song):
    return list(song.links.order_by("id").values_list("url", flat=True))


class GetMotifTitleTest(SimpleTestCase):
    def test_motif1_removes_waku(self):
        self.assertEqual(get_motif1_title("教育枠"), "教育")
        self.assertEqual(get_motif1_title(".[short]枠"), ".[short]")
        self.assertEqual(get_motif1_title("本家以外模倣"), "本家以外模倣")
        self.assertEqual(get_motif1_title(""), "")

    def test_motif2_arrow_form(self):
        # 先頭の矢印を除き、末尾の作者のバッジ（絵文字1文字分）を削る前と後の順に候補にする
        self.assertEqual(get_motif2_titles("→.[short]👤"), [".[short]👤", ".[short]"])
        self.assertEqual(get_motif2_titles("→0⁰🔩"), ["0⁰🔩", "0⁰"])
        self.assertEqual(get_motif2_titles("→春ノ海"), ["春ノ海"])
        # 異体字セレクタ付きの絵文字・ZWJで繋がった絵文字も1文字分
        self.assertEqual(get_motif2_titles("→曲🌧️")[-1], "曲")
        self.assertEqual(get_motif2_titles("→曲👨‍👩‍👧")[-1], "曲")
        # 1文字分を削った候補の後に、作者のバッジ（絵文字と「+」）を全て削った候補を加える（合作の曲）
        self.assertEqual(get_motif2_titles("→曲🍁🔩"), ["曲🍁🔩", "曲🍁", "曲"])
        self.assertEqual(get_motif2_titles("→生合成🔢😥"), ["生合成🔢😥", "生合成🔢", "生合成"])
        self.assertEqual(get_motif2_titles("→天秤にかけて🍁+"), ["天秤にかけて🍁+", "天秤にかけて"])
        # 末尾が絵文字でない記号は削らない
        self.assertEqual(get_motif2_titles("→曲^"), ["曲^"])
        # 記号1文字のタイトル（削ると空になる）
        self.assertEqual(get_motif2_titles("→❁"), ["❁"])

    def test_motif2_imitate_form(self):
        # 末尾の「模倣」と、その前の作者のバッジ（絵文字と「+」）を削る前と後の順に候補にする
        self.assertEqual(get_motif2_titles("鵺🔢模倣"), ["鵺🔢模倣", "鵺🔢", "鵺"])
        self.assertEqual(get_motif2_titles("天秤にかけて🍁+模倣")[-1], "天秤にかけて")
        self.assertEqual(get_motif2_titles("蝕🍁🌌🌧️模倣")[-1], "蝕")
        self.assertEqual(get_motif2_titles("᠈[short]📺️模倣")[-1], "᠈[short]")
        # 「模倣」で終わるタイトル
        self.assertEqual(get_motif2_titles("全てが適当すぎた.模倣"), ["全てが適当すぎた.模倣", "全てが適当すぎた."])

    def test_motif2_without_arrow(self):
        self.assertEqual(get_motif2_titles("名の無い星"), ["名の無い星"])
        self.assertEqual(get_motif2_titles("K²🔩"), ["K²🔩", "K²"])
        self.assertEqual(get_motif2_titles(""), [])


class GetAuthorNamesTest(SimpleTestCase):
    def test_splits_lines(self):
        self.assertEqual(get_author_names("作者"), ["作者"])
        # 合作は改行で区切り、2人目以降の先頭に「+」が付くことがある
        self.assertEqual(get_author_names("作者A\n+作者B"), ["作者A", "作者B"])
        # 「+」で始まる作者もいるため、1人目の「+」は削らない
        self.assertEqual(get_author_names("+SSBA"), ["+SSBA"])
        self.assertEqual(get_author_names("+SSBA\n+作者B"), ["+SSBA", "作者B"])
        self.assertEqual(get_author_names("作者A \n\n作者B"), ["作者A", "作者B"])
        # 「、」「/」は名前の一部として使われているため区切らない
        self.assertEqual(get_author_names("全て魚の所為で、"), ["全て魚の所為で、"])
        self.assertEqual(get_author_names("あんくらげ / Ankurage"), ["あんくらげ / Ankurage"])
        # 空白文字のみの作者名はそのまま返す
        self.assertEqual(get_author_names("\u3000"), ["\u3000"])
        self.assertEqual(get_author_names(""), [])


class GetSongUrlsTest(SimpleTestCase):
    def test_cleans_and_filters_urls(self):
        urls = get_song_urls([
            "https://www.youtube.com/watch?v=aaaaaaaaaaa&t=91s",
            "https://m.youtube.com/watch?v=aaaaaaaaaaa",
            "https://www.nicovideo.jp/watch/sm1",
            "https://twitter.com/user/status/1?s=20",
            # ライブのURLは短縮URLにする
            "https://www.youtube.com/live/bbbbbbbbbbb?si=xxxx",
            # 「https://」の無いURL
            "youtu.be/ccccccccccc",
            # 登録できないURL
            "https://www.youtube.com/post/Ugz2NFeQm6RobFzqwPB4AaABCQ",
            "https://discord.com/channels/1/2/3",
            ".be/ddddddddddd",
            "DSC_0006.avi - ニコニコ動画",
            "https://nicovideo.jp/watch/" + "a" * 300,
        ])

        self.assertEqual(urls, [
            "https://youtu.be/aaaaaaaaaaa", "https://nico.ms/sm1", "https://x.com/user/status/1",
            "https://youtu.be/bbbbbbbbbbb", "https://youtu.be/ccccccccccc",
        ])


@patch.dict("sys.modules", {"subekashi.constants.dynamic.reject": MagicMock(REJECT_LIST=["掲載拒否の作者"])})
class ImportTimelineTest(TestCase):
    def setUp(self):
        self.editor = Editor.objects.create(pk=1, ip="")
        Author.objects.create(pk=1, name="全てあなたの所為です。")

    def test_creates_song(self):
        education = create_song("教育", "全てあなたの所為です。")
        k2 = create_song("K²", "全てあなたの所為です。")
        result = import_timeline([make_row(
            title="新しい曲", author="作者A\n作者B", category="DSC", motif1="教育枠", motif2="→K²🔩",
            urls=["https://www.youtube.com/watch?v=aaaaaaaaaaa", "https://www.nicovideo.jp/watch/sm1"],
        )])

        song = Song.objects.get(title="新しい曲")
        self.assertEqual(result.created, [song])
        self.assertEqual(sorted(song.authors.values_list("name", flat=True)), ["作者A", "作者B"])
        self.assertEqual(song.category, "song")
        self.assertEqual(song_urls(song), ["https://youtu.be/aaaaaaaaaaa", "https://nico.ms/sm1"])
        self.assertEqual(set(song.imitates.all()), {education, k2})

        history = song.histories.get()
        self.assertEqual(history.editor, self.editor)
        self.assertEqual(history.history_type, "new")
        self.assertEqual(history.title, "新しい曲を新規作成")
        self.assertIn(["URL", "https://youtu.be/aaaaaaaaaaa,https://nico.ms/sm1"], history.changes)
        self.assertIn(["カテゴリ", "曲"], history.changes)
        self.assertIn(["模倣", "教育\nK²"], history.changes)

    def test_category_map(self):
        cases = {
            "曲": "song", "DSC": "song", "逆再生枠": "song", "アレンジ": "arrange", "音mad": "otomad",
            "メドレー": "medley", "総集編": "omnibus", "予告": "notice", "オフボ": "offv", "カバー": "cover", "ネタ": "meme",
            "": "song",
        }
        rows = [
            make_row(title=f"カテゴリ{category}", category=category, urls=[f"https://www.nicovideo.jp/watch/sm{i}"])
            for i, category in enumerate(cases)
        ]
        import_timeline(rows)

        for category, value in cases.items():
            with self.subTest(category=category):
                self.assertEqual(Song.objects.get(title=f"カテゴリ{category}").category, value)

    def test_excluded_categories_are_not_imported(self):
        rows = [
            make_row(category=category, urls=[f"https://www.nicovideo.jp/watch/sm{i}"])
            for i, category in enumerate(["解読", "その他", "配信", "企画", "出来事", "不明"])
        ]
        result = import_timeline(rows)

        self.assertEqual(result.excluded, 6)
        self.assertEqual(result.unknown_categories, [])
        self.assertFalse(Song.objects.exists())

    def test_unknown_category_is_reported(self):
        row = make_row(category="新カテゴリ")
        result = import_timeline([row])

        self.assertEqual(result.unknown_categories, [row])
        self.assertFalse(Song.objects.exists())

    def test_skips_rows_without_song_urls(self):
        rows = [
            make_row(urls=[]),
            make_row(urls=["https://discord.com/channels/1/2/3"]),
            make_row(urls=["https://www.youtube.com/post/Ugz2NFeQm6RobFzqwPB4AaABCQ"]),
        ]
        result = import_timeline(rows)

        # URLで照合できず、毎日新規作成されてしまうため登録しない
        self.assertEqual([reason for _, reason in result.skipped], ["登録できるURLが無い"] * 3)
        self.assertFalse(Song.objects.exists())

    def test_skips_new_song_with_invalid_title_or_author(self):
        rows = [
            make_row(title=""),
            make_row(title="a" * 501),
            make_row(author=""),
            make_row(author="a" * 256),
            make_row(author="作者\n掲載拒否の作者"),
        ]
        result = import_timeline(rows)

        self.assertEqual(
            [reason for _, reason in result.skipped],
            ["タイトルが空", "タイトルが長すぎる", "作者が空", "作者名が長すぎる", "掲載拒否の作者"],
        )
        self.assertFalse(Song.objects.exists())
        # 掲載拒否の作者の行で作った作者は残さない
        self.assertFalse(Author.objects.filter(name__in=["作者", "掲載拒否の作者"]).exists())

    def test_creates_song_with_whitespace_only_title_and_author(self):
        # 0文字でなければ、空白文字のみのタイトル・作者でも登録する
        result = import_timeline([make_row(title="\u3000", author="\t")])

        song = result.created[0]
        self.assertEqual(song.title, "\u3000")
        self.assertEqual(song.authors_str(), "\t")

    def test_skips_url_of_deleted_song(self):
        # deleteコマンドで削除した曲のURL（is_removed=True）は、再び登録しない
        SongLink.objects.create(url="https://youtu.be/aaaaaaaaaaa", is_removed=True)
        result = import_timeline([make_row()])

        self.assertEqual([reason for _, reason in result.skipped], ["削除された曲のURL"])
        self.assertFalse(Song.objects.exists())

    def test_skips_url_of_song_removed_by_user(self):
        # ユーザーが削除した曲（#1239）だけに紐づくURLも、削除を取り消さないよう再び登録しない
        removed = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"], is_removed=True)
        result = import_timeline([make_row(category="アレンジ")])

        self.assertEqual([reason for _, reason in result.skipped], ["削除された曲のURL"])
        self.assertEqual(Song.all_objects.count(), 1)
        removed.refresh_from_db()
        self.assertEqual(removed.category, "song")

    def test_url_of_song_removed_by_user_is_not_used_to_match(self):
        # ユーザーが削除した曲（#1239）のURLは照合に使わず、削除していない曲を更新する。削除した曲のURLは追加しない
        create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"], is_removed=True)
        song = create_song("曲", urls=["https://youtu.be/bbbbbbbbbbb"])
        result = import_timeline([make_row(category="アレンジ", urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"])])

        self.assertEqual(result.skipped, [])
        song.refresh_from_db()
        self.assertEqual(song.category, "arrange")
        self.assertEqual(song_urls(song), ["https://youtu.be/bbbbbbbbbbb"])

    def test_reuses_link_without_songs(self):
        link = SongLink.objects.create(url="https://youtu.be/aaaaaaaaaaa")
        import_timeline([make_row()])

        self.assertEqual(list(link.songs.all()), [Song.objects.get(title="曲")])
        self.assertEqual(SongLink.objects.count(), 1)

    def test_updates_song(self):
        aaa = create_song("AAA", "原曲の作者")
        bbb = create_song("BBB", "原曲の作者")
        ccc = create_song("CCC", "原曲の作者")
        song = create_song("曲", "作者", ["https://youtu.be/AAAAAAAAAAC", "https://youtu.be/AAAAAAAAAAB"])
        song.imitates.add(aaa, ccc)
        # Windowsの時計は分解能が約15.6msで、作成と更新が同じ時刻になることがあるため、作成日時を前日にしておく
        post_time = song.post_time - timedelta(days=1)
        Song.objects.filter(pk=song.pk).update(post_time=post_time)

        result = import_timeline([make_row(
            title="年表のタイトル", author="年表の作者", category="カバー", motif1="AAA", motif2="→BBB",
            urls=["https://youtu.be/AAAAAAAAAAA", "https://youtu.be/AAAAAAAAAAB"],
        )])

        song.refresh_from_db()
        self.assertEqual(result.created, [])
        self.assertEqual(result.updated[0][0], song)
        # タイトル・作者は更新しない
        self.assertEqual(song.title, "曲")
        self.assertEqual(song.authors_str(), "作者")
        self.assertEqual(song.category, "cover")
        self.assertEqual(
            song_urls(song),
            ["https://youtu.be/AAAAAAAAAAC", "https://youtu.be/AAAAAAAAAAB", "https://youtu.be/AAAAAAAAAAA"],
        )
        self.assertEqual(set(song.imitates.all()), {aaa, bbb, ccc})
        self.assertGreater(song.post_time, post_time)

        history = song.histories.get()
        self.assertEqual(history.editor, self.editor)
        self.assertEqual(history.history_type, "edit")
        self.assertEqual(history.title, "曲のURLとカテゴリと模倣を編集")
        self.assertEqual(history.changes, [
            ["種類", "編集前", "編集後"],
            ["URL", "https://youtu.be/AAAAAAAAAAC,https://youtu.be/AAAAAAAAAAB",
             "https://youtu.be/AAAAAAAAAAC,https://youtu.be/AAAAAAAAAAB,https://youtu.be/AAAAAAAAAAA"],
            ["カテゴリ", "曲", "カバー"],
            ["模倣", "AAA\nCCC", "AAA\nBBB\nCCC"],
        ])

    def test_unchanged_song_has_no_history(self):
        create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"])
        result = import_timeline([make_row()])

        self.assertEqual(result.unchanged, 1)
        self.assertEqual(result.updated, [])
        self.assertFalse(History.objects.exists())

    def test_second_run_changes_nothing(self):
        create_song("原曲")
        rows = [
            make_row(title="曲1", motif1="原曲枠", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(title="曲2", category="アレンジ", urls=["https://youtu.be/bbbbbbbbbbb", "https://nicovideo.jp/watch/sm1"]),
        ]
        import_timeline(rows)
        song_count = Song.objects.count()
        history_count = History.objects.count()

        result = import_timeline(rows)

        self.assertEqual((result.created, result.updated, result.unchanged), ([], [], 2))
        self.assertEqual(Song.objects.count(), song_count)
        self.assertEqual(History.objects.count(), history_count)

    def test_matches_url_with_different_format(self):
        # DBには「www.」付き・http・大文字小文字の違うURLが登録されていることがある
        song = create_song("曲", urls=["http://www.nicovideo.jp/watch/SM1", "https://x.com/SubeKashi/status/1"])
        result = import_timeline([make_row(urls=["https://nicovideo.jp/watch/sm1", "https://x.com/subekashi/status/1"])])

        self.assertEqual(result.unchanged, 1)
        self.assertEqual(song_urls(song), ["http://www.nicovideo.jp/watch/SM1", "https://x.com/SubeKashi/status/1"])

    def test_matches_nicovideo_url_for_smartphone_and_query(self):
        # スマホ版（sp.nicovideo.jp）や「?ref=」の付いたニコニコ動画のURLも、同じ動画のURLとして照合する
        song = create_song("曲", urls=["https://nicovideo.jp/watch/sm1"])
        result = import_timeline([
            make_row(urls=["https://sp.nicovideo.jp/watch/sm1?ref=user_video"]),
            make_row(urls=["https://nicovideo.jp/watch/sm1?ref=nicoiphone_other"]),
        ])

        self.assertEqual((result.created, result.unchanged), ([], 2))
        self.assertEqual(song_urls(song), ["https://nicovideo.jp/watch/sm1"])

    def test_matches_nico_ms_url_with_nicovideo_url(self):
        # #1374: ニコニコ動画の動画のURLはnico.msの短縮URLで保存するため、nicovideo.jpのURLの行も、nico.msで登録された曲に照合する
        song = create_song("曲", urls=["https://nico.ms/sm1"])
        result = import_timeline([
            make_row(urls=["https://www.nicovideo.jp/watch/sm1"]),
            make_row(urls=["https://sp.nicovideo.jp/watch/sm1?ref=user_video"]),
            make_row(urls=["https://nico.ms/sm1"]),
        ])

        self.assertEqual((result.created, result.unchanged), ([], 3))
        self.assertEqual(song_urls(song), ["https://nico.ms/sm1"])

    def test_youtube_id_is_case_sensitive(self):
        # YouTubeの動画IDは大文字小文字を区別するため、大文字小文字のみ違う動画は別の曲にする
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"])
        result = import_timeline([make_row(title="別の曲", urls=["https://youtu.be/AAAAAAAAAAA"])])

        self.assertEqual([created.title for created in result.created], ["別の曲"])
        self.assertEqual(song_urls(song), ["https://youtu.be/aaaaaaaaaaa"])

    def test_bilibili_url_matches_av_and_bv(self):
        # ビリビリ動画のURLはclean_urlでBV番号のURLに揃えるため、av番号や「www.」・クエリの違うURLも同じ動画として照合する（#1246）
        song = create_song("曲", urls=["https://bilibili.com/video/BV1qV411J7Kq"])
        result = import_timeline([
            make_row(urls=["https://www.bilibili.com/video/av417727107/"]),
            make_row(urls=["https://www.bilibili.com/video/BV1qV411J7Kq/?spm_id_from=333.1387"]),
        ])

        self.assertEqual((result.created, result.unchanged), ([], 2))
        self.assertEqual(song_urls(song), ["https://bilibili.com/video/BV1qV411J7Kq"])

    def test_bilibili_id_is_case_sensitive(self):
        # BV番号は大文字小文字を区別するため、大文字小文字のみ違う動画は別の曲にする
        create_song("曲", urls=["https://bilibili.com/video/BV1qV411J7Kq"])
        result = import_timeline([make_row(title="別の曲", urls=["https://bilibili.com/video/BV1QV411J7KQ"])])

        self.assertEqual([created.title for created in result.created], ["別の曲"])

    def test_does_not_send_to_external_services(self):
        # --dry-runではDBの変更はロールバックされるが、外部への送信は取り消せないため、取り込みでは送信しない
        create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"])
        with patch("subekashi.lib.discord.requests.post") as mock_post, patch("subekashi.lib.url.send_discord") as mock_send_discord:
            import_timeline([
                make_row(category="アレンジ", urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"]),
                make_row(title="新しい曲", urls=["https://youtu.be/ccccccccccc"]),
            ])

        mock_post.assert_not_called()
        mock_send_discord.assert_not_called()

    def test_shared_url_does_not_identify_song(self):
        # 複数の曲で共有しているURL（allow_dup=True）は、紐づいている曲が1曲でもその曲の行とは決めない
        shared = SongLink.objects.create(url="https://youtu.be/sssssssssss", allow_dup=True)
        medley = create_song("メドレー")
        shared.songs.add(medley)
        result = import_timeline([make_row(title="新しい曲", urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/sssssssssss"])])

        song = result.created[0]
        self.assertEqual(song_urls(song), ["https://youtu.be/sssssssssss", "https://youtu.be/aaaaaaaaaaa"])
        self.assertEqual(set(shared.songs.all()), {medley, song})
        medley.refresh_from_db()
        self.assertEqual(medley.category, "song")

    def test_shared_url_linked_to_multiple_songs_is_ignored(self):
        shared = SongLink.objects.create(url="https://youtu.be/sssssssssss", allow_dup=True)
        shared.songs.add(create_song("曲A"), create_song("曲B"))
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"])
        import_timeline([make_row(category="アレンジ", urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/sssssssssss"])])

        song.refresh_from_db()
        self.assertEqual(song.category, "arrange")
        self.assertIn("https://youtu.be/sssssssssss", song_urls(song))

    def test_skips_row_with_only_shared_url(self):
        # 共有しているURLしか無い行は、次の実行でもURLで照合できず毎日新規作成されてしまうため登録しない
        shared = SongLink.objects.create(url="https://youtu.be/sssssssssss", allow_dup=True)
        shared.songs.add(create_song("メドレー"))
        result = import_timeline([make_row(title="新しい曲", urls=["https://youtu.be/sssssssssss"])])

        self.assertEqual([reason for _, reason in result.skipped], ["複数の曲で共有しているURLのみ"])
        self.assertFalse(Song.objects.filter(title="新しい曲").exists())

    def test_skips_url_linked_to_multiple_songs(self):
        song1 = create_song("曲1", urls=["https://youtu.be/aaaaaaaaaaa"])
        create_song("曲2", urls=["https://youtu.be/bbbbbbbbbbb"])
        result = import_timeline([make_row(category="アレンジ", urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"])])

        self.assertEqual([reason for _, reason in result.skipped], ["複数の曲に一致"])
        song1.refresh_from_db()
        self.assertEqual(song1.category, "song")

    def test_skips_update_of_locked_song(self):
        # ロックされた曲は、年表からカテゴリ・URL・模倣・プレラを更新せず、Historyも作らない
        create_song("原曲")
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"], is_lock=True)
        post_time = song.post_time - timedelta(days=1)
        Song.objects.filter(pk=song.pk).update(post_time=post_time)
        result = import_timeline([make_row(
            category="アレンジ", motif1="原曲枠", premiere_rush="年末プレラ５",
            urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"],
        )])

        song.refresh_from_db()
        self.assertEqual(song.category, "song")
        self.assertEqual(song_urls(song), ["https://youtu.be/aaaaaaaaaaa"])
        self.assertFalse(song.imitates.exists())
        self.assertIsNone(song.prush_id)
        self.assertEqual(song.post_time, post_time)
        self.assertFalse(History.objects.exists())
        self.assertEqual(result.lock, 1)
        self.assertEqual((result.created, result.updated, result.unchanged, result.skipped), ([], [], 0, []))

    def test_counts_locked_songs_for_each_row(self):
        # 変更の有無によらず、ロックされた曲に一致した行を1行ずつ数え、ロックされていない曲の更新は止めない
        create_song("ロックされた曲1", urls=["https://youtu.be/aaaaaaaaaaa"], is_lock=True)
        create_song("ロックされた曲2", urls=["https://youtu.be/aaaaaaaaaaB"], is_lock=True)
        unlocked = create_song("ロックされていない曲", urls=["https://youtu.be/aaaaaaaaaaC"])
        result = import_timeline([
            make_row(row=2, urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(row=3, category="アレンジ", urls=["https://youtu.be/aaaaaaaaaaB"]),
            make_row(row=4, category="アレンジ", urls=["https://youtu.be/aaaaaaaaaaC"]),
        ])

        unlocked.refresh_from_db()
        self.assertEqual(unlocked.category, "arrange")
        self.assertEqual((result.lock, len(result.updated), result.unchanged), (2, 1, 0))

    def test_does_not_add_imitates_to_questionable_song(self):
        # 界隈曲?の曲は、編集画面と同様に模倣を登録しない
        create_song("原曲")
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"], is_questionable=True)
        import_timeline([make_row(motif1="原曲枠")])

        self.assertFalse(song.imitates.exists())

    def test_does_not_add_url_of_deleted_song_to_existing_song(self):
        SongLink.objects.create(url="https://youtu.be/bbbbbbbbbbb", is_removed=True)
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"])
        import_timeline([make_row(urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"])])

        self.assertEqual(song_urls(song), ["https://youtu.be/aaaaaaaaaaa"])

    def test_motif2_prefers_subeana_song(self):
        # 同じタイトルのアレンジなども登録されているため、モチーフ2も同じタイトルの曲が複数あればすべあなの曲にする
        subeana = create_song("エヌ", "全てあなたの所為です。")
        create_song("エヌ", "別の作者")
        result = import_timeline([make_row(motif2="→エヌ👤")])

        self.assertEqual(list(result.created[0].imitates.all()), [subeana])

    def test_motif2_with_same_title_songs_without_subeana_is_not_added(self):
        create_song(".", "別の作者A")
        create_song(".", "別の作者B")
        result = import_timeline([make_row(motif2="→.👤")])

        self.assertFalse(result.created[0].imitates.exists())

    def test_motif2_with_multiple_badges(self):
        # 合作の曲は「→生合成🔢😥」のように作者のバッジが複数付く
        collaboration = create_song("生合成", "全て十五の所為です。")
        result = import_timeline([
            make_row(motif2="→生合成🔢😥", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(motif2="→生合成🔢+", urls=["https://youtu.be/bbbbbbbbbbb"]),
        ])

        self.assertEqual([list(song.imitates.all()) for song in result.created], [[collaboration], [collaboration]])

    def test_motif1_prefers_subeana_song(self):
        # モチーフ1（模倣の枠）はすべあなの曲のため、同じタイトルの曲が複数あってもすべあなの曲にする
        subeana = create_song(".", "全てあなたの所為です。")
        create_song(".", "別の作者")
        result = import_timeline([make_row(motif1=".枠")])

        self.assertEqual(list(result.created[0].imitates.all()), [subeana])

    def test_motif1_prefers_subeana_song_created_in_same_run(self):
        create_song("原曲", "別の作者")
        result = import_timeline([
            make_row(title="原曲", author="全てあなたの所為です。", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(title="模倣曲", motif1="原曲枠", urls=["https://youtu.be/bbbbbbbbbbb"]),
        ])

        self.assertEqual(list(result.created[1].imitates.all()), [result.created[0]])

    def test_motif1_without_subeana_song(self):
        # すべあなの曲が無ければ、モチーフ2と同様にタイトルが一致する曲が1曲のときのみ追加する
        other = create_song("無題です。", "別の作者")
        create_song("..", "別の作者A")
        create_song("..", "別の作者B")
        result = import_timeline([
            make_row(motif1="無題です。枠", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(motif1="..枠", urls=["https://youtu.be/bbbbbbbbbbb"]),
        ])

        self.assertEqual(list(result.created[0].imitates.all()), [other])
        self.assertFalse(result.created[1].imitates.exists())

    def test_motif_titles_alias(self):
        hyouri = create_song("表/裏", "全てあなたの所為です。")
        create_song("表裏", "別の作者")
        star = create_song("名の無い星が空に堕ちたら", "全てあなたの所為です。")
        result = import_timeline([make_row(motif1="表裏枠", motif2="名の無い星")])

        self.assertEqual(set(result.created[0].imitates.all()), {hyouri, star})

    def test_motif2_prefers_unstripped_title(self):
        # 記号で終わるタイトルの曲は、記号を削らずに探す
        symbol = create_song("❁", "別の作者")
        star = create_song("曲★", "別の作者")
        create_song("曲", "別の作者")
        mohou = create_song("全てが適当すぎた.模倣", "別の作者")
        result = import_timeline([
            make_row(motif2="→❁", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(motif2="→曲★", urls=["https://youtu.be/bbbbbbbbbbb"]),
            make_row(motif2="全てが適当すぎた.模倣", urls=["https://youtu.be/ccccccccccc"]),
        ])

        self.assertEqual([list(song.imitates.all()) for song in result.created], [[symbol], [star], [mohou]])

    def test_motif_does_not_add_self(self):
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"])
        import_timeline([make_row(motif2="→曲👤")])

        self.assertFalse(song.imitates.exists())

    def test_motif_can_be_song_created_in_same_run(self):
        result = import_timeline([
            make_row(title="原曲", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(title="模倣曲", motif1="原曲枠", urls=["https://youtu.be/bbbbbbbbbbb"]),
        ])

        self.assertEqual(list(result.created[1].imitates.all()), [result.created[0]])

    def test_rows_sharing_url_update_created_song(self):
        result = import_timeline([
            make_row(title="先行公開", category="音mad", urls=["https://soundcloud.com/user/song"]),
            make_row(title="本公開", category="曲", urls=["https://nicovideo.jp/watch/sm1", "https://soundcloud.com/user/song"]),
        ])

        song = result.created[0]
        self.assertEqual(len(result.created), 1)
        self.assertEqual(song_urls(song), ["https://soundcloud.com/user/song", "https://nico.ms/sm1"])
        # 複数の行に一致する曲は、カテゴリが毎回行ごとに入れ替わらないよう最初の行のカテゴリにする
        song.refresh_from_db()
        self.assertEqual(song.category, "otomad")

    def test_empty_category_does_not_change_category(self):
        # カテゴリが空欄の行は、サイトで設定されたカテゴリを変えない（新規作成では曲にする）
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"], category="arrange")
        result = import_timeline([make_row(category="")])

        song.refresh_from_db()
        self.assertEqual(song.category, "arrange")
        self.assertEqual(result.unchanged, 1)

    def test_category_row_after_empty_category_row(self):
        # カテゴリが空欄の行はカテゴリを決めないため、後の行のカテゴリにする
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"])
        import_timeline([
            make_row(category="", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(category="カバー", urls=["https://youtu.be/bbbbbbbbbbb"]),
        ])

        song.refresh_from_db()
        self.assertEqual(song.category, "cover")

    def test_category_of_song_matched_by_rows_does_not_flip(self):
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"])
        rows = [
            make_row(category="アレンジ", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(category="カバー", urls=["https://youtu.be/bbbbbbbbbbb"]),
        ]
        import_timeline(rows)
        import_timeline(rows)

        song.refresh_from_db()
        self.assertEqual(song.category, "arrange")
        self.assertEqual(song.histories.count(), 1)

    def test_updates_lyrics_song_with_same_title_or_author(self):
        same_title = create_song("曲", "サイトの作者")
        same_author = create_song("サイトのタイトル", "作者")
        result = import_timeline([
            make_row(urls=["https://youtu.be/aaaaaaaaaaa"], lyrics_url=f"https://lyrics.imicomweb.com/songs/{same_title.id}"),
            make_row(urls=["https://youtu.be/bbbbbbbbbbb"], lyrics_url=f"https://lyrics.imicomweb.com/songs/{same_author.id}/"),
        ])

        self.assertEqual(result.created, [])
        self.assertEqual(song_urls(same_title), ["https://youtu.be/aaaaaaaaaaa"])
        self.assertEqual(song_urls(same_author), ["https://youtu.be/bbbbbbbbbbb"])

    def test_skips_lyrics_song_with_only_author_and_different_version(self):
        # full版の行の歌詞列がshort版の曲を指していることがあるため、作者だけが一致する場合はshort版かどうかも同じ曲に限る
        short = create_song("曲[short]", "作者")
        result = import_timeline([make_row(title="曲", lyrics_url=f"https://lyrics.imicomweb.com/songs/{short.id}")])

        self.assertEqual([reason for _, reason in result.skipped], ["歌詞列の曲とshort版かどうかが異なる"])
        self.assertEqual(song_urls(short), [])

    def test_updates_lyrics_song_with_only_author_and_same_version(self):
        short = create_song("曲[Short]", "作者")
        import_timeline([make_row(title="曲[short]", lyrics_url=f"https://lyrics.imicomweb.com/songs/{short.id}")])

        self.assertEqual(song_urls(short), ["https://youtu.be/aaaaaaaaaaa"])

    def test_skips_lyrics_song_with_different_title_and_author(self):
        song = create_song("別の曲", "別の作者")
        result = import_timeline([make_row(lyrics_url=f"https://lyrics.imicomweb.com/songs/{song.id}")])

        self.assertEqual([reason for _, reason in result.skipped], ["歌詞列の曲とタイトル・作者が一致しない"])
        self.assertEqual(Song.objects.count(), 1)

    def test_lyrics_song_not_found_creates_song(self):
        result = import_timeline([make_row(lyrics_url="https://lyrics.imicomweb.com/songs/999999")])

        self.assertEqual(len(result.created), 1)

    def test_skips_lyrics_song_removed_by_user(self):
        # 歌詞列がユーザーが削除した曲（#1239）を指す行は、削除した曲を作り直さないよう登録しない
        removed = create_song("曲", is_removed=True)
        result = import_timeline([make_row(lyrics_url=f"https://lyrics.imicomweb.com/songs/{removed.id}")])

        self.assertEqual([reason for _, reason in result.skipped], ["歌詞列の曲が削除されている"])
        self.assertEqual(Song.all_objects.count(), 1)

    def test_url_match_takes_priority_over_lyrics(self):
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"])
        other = create_song("曲", "作者")
        import_timeline([make_row(category="アレンジ", lyrics_url=f"https://lyrics.imicomweb.com/songs/{other.id}")])

        song.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(song.category, "arrange")
        self.assertEqual(other.category, "song")

    def test_creates_song_with_prush(self):
        # プ列のプレラを曲に登録する。プレラの日付はその行の日付（#1064）
        result = import_timeline([make_row(premiere_rush="年末プレラ５", date=date(2024, 12, 31))])

        song = result.created[0]
        self.assertEqual(song.prush.name, "年末プレラ５")
        self.assertEqual(song.prush.date, date(2024, 12, 31))
        self.assertIn(["プレラ", "年末プレラ５"], song.histories.get().changes)

    def test_rows_share_prush(self):
        result = import_timeline([
            make_row(title="曲1", premiere_rush="年末プレラ５", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(title="曲2", premiere_rush="年末プレラ５", urls=["https://youtu.be/bbbbbbbbbbb"]),
        ])

        self.assertEqual(result.created[0].prush, result.created[1].prush)
        self.assertEqual(Prush.objects.count(), 1)

    def test_prush_date_is_earliest_row(self):
        # プレラの日付は、年表でそのプレラが最初に出てくる行の日付にする。曲を登録しない行（対象外のカテゴリ）の日付も使う
        prush = Prush.objects.create(name="年末プレラ５", date=date(2024, 12, 31))
        import_timeline([
            make_row(premiere_rush="年末プレラ５", category="企画", date=date(2024, 12, 30)),
            make_row(premiere_rush="年末プレラ５", date=date(2025, 1, 1)),
        ])

        prush.refresh_from_db()
        self.assertEqual(prush.date, date(2024, 12, 30))

    def test_prush_date_without_row_date(self):
        prush = Prush.objects.create(name="年末プレラ５")
        import_timeline([make_row(premiere_rush="年末プレラ５"), make_row(premiere_rush="年末プレラ５", date=date(2025, 1, 1), urls=[])])

        prush.refresh_from_db()
        self.assertEqual(prush.date, date(2025, 1, 1))

    def test_prush_matches_full_and_half_width(self):
        # 年末のプレラが翌年まで続くと、全角・半角が違うことがある（「年末プレラ３」と「年末プレラ3」）
        prush = Prush.objects.create(name="年末プレラ３")
        result = import_timeline([make_row(premiere_rush="年末プレラ3")])

        self.assertEqual(result.created[0].prush, prush)
        self.assertEqual(Prush.objects.count(), 1)

    def test_prush_uses_first_registered_of_same_key(self):
        # 全角・半角だけが違うプレラが複数登録されている場合は、先に登録されたプレラを使う
        first = Prush.objects.create(name="年末プレラ３")
        Prush.objects.create(name="年末プレラ3")
        result = import_timeline([make_row(premiere_rush="年末プレラ3")])

        self.assertEqual(result.created[0].prush, first)

    def test_warns_prush_far_from_first_date_on_create(self):
        # 年表の同名の別の開催（2022年の「年末プレラ３」と2026年の「年末プレラ3」）が同じプレラになったときに気づけるよう警告する（#1381）
        prush = Prush.objects.create(name="年末プレラ３", date=date(2022, 12, 29))
        row = make_row(premiere_rush="年末プレラ3", date=date(2026, 12, 25))
        result = import_timeline([row])

        self.assertEqual(result.created[0].prush, prush)
        self.assertEqual(len(result.prush_gap_warnings), 1)
        warning = result.prush_gap_warnings[0]
        self.assertEqual((warning.prush_name, warning.prush_date, warning.row, warning.count), ("年末プレラ３", date(2022, 12, 29), row, 1))

    def test_warns_prush_far_from_first_date_on_update(self):
        prush = Prush.objects.create(name="年末プレラ３", date=date(2022, 12, 29))
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"], prush=Prush.objects.create(name="年末プレラ7", date=date(2026, 12, 25)))
        result = import_timeline([make_row(premiere_rush="年末プレラ3", date=date(2026, 12, 26))])

        song.refresh_from_db()
        self.assertEqual(song.prush, prush)
        self.assertEqual([(warning.prush_name, warning.count) for warning in result.prush_gap_warnings], [("年末プレラ３", 1)])

    def test_prush_gap_warning_is_one_per_prush(self):
        # 同じ実行で同じプレラに付けた曲は、最初の行で1件にまとめ、付けた曲の数を数える
        Prush.objects.create(name="年末プレラ３", date=date(2022, 12, 29))
        Prush.objects.create(name="夏プレラ", date=date(2022, 8, 1))
        rows = [
            make_row(premiere_rush="年末プレラ3", date=date(2026, 12, 25), title="曲1", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(premiere_rush="年末プレラ3", date=date(2026, 12, 26), title="曲2", urls=["https://youtu.be/bbbbbbbbbbb"]),
            make_row(premiere_rush="夏プレラ", date=date(2026, 8, 1), title="曲3", urls=["https://youtu.be/ccccccccccc"]),
        ]
        result = import_timeline(rows)

        self.assertEqual(
            [(warning.prush_name, warning.row.title, warning.count) for warning in result.prush_gap_warnings],
            [("年末プレラ３", "曲1", 2), ("夏プレラ", "曲3", 1)],
        )

    def test_prush_gap_warning_threshold(self):
        # 90日以上離れた行から警告する。2022年の年末プレラ３は、2023年1月1日の行（3日後）まで続く
        first_date = date(2022, 12, 29)
        for days, warns in [(3, False), (89, False), (90, True)]:
            with self.subTest(days=days):
                name = f"プレラ{days}"
                Prush.objects.create(name=name, date=first_date)
                result = import_timeline([make_row(
                    premiere_rush=name, date=first_date + timedelta(days=days), urls=[f"https://youtu.be/aaaaaaaa{days:03d}"],
                )])

                self.assertEqual(len(result.prush_gap_warnings), 1 if warns else 0)

    def test_no_prush_gap_warning_without_date(self):
        # プレラの日付か行の日付が無いときは、離れているか分からないため警告しない
        Prush.objects.create(name="年末プレラ３")
        Prush.objects.create(name="夏プレラ", date=date(2022, 8, 1))
        result = import_timeline([
            make_row(premiere_rush="年末プレラ3", date=date(2026, 12, 25), title="曲1", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(premiere_rush="夏プレラ", title="曲2", urls=["https://youtu.be/bbbbbbbbbbb"]),
        ])

        self.assertEqual(result.prush_gap_warnings, [])

    def test_no_prush_gap_warning_for_new_prush(self):
        result = import_timeline([make_row(premiere_rush="年末プレラ3(Scratch)", date=date(2026, 12, 25))])

        self.assertEqual(result.prush_gap_warnings, [])

    def test_no_prush_gap_warning_after_prush_is_set(self):
        # プレラを付け終わった曲では警告を繰り返さない（Discordの通知を1回で済ませる）
        Prush.objects.create(name="年末プレラ３", date=date(2022, 12, 29))
        row = make_row(premiere_rush="年末プレラ3", date=date(2026, 12, 25))

        self.assertEqual(len(import_timeline([row]).prush_gap_warnings), 1)
        self.assertEqual(import_timeline([row]).prush_gap_warnings, [])

    def test_updates_prush(self):
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"])
        import_timeline([make_row(premiere_rush="年末プレラ５")])

        song.refresh_from_db()
        self.assertEqual(song.prush.name, "年末プレラ５")
        history = song.histories.get()
        self.assertEqual(history.title, "曲のプレラを編集")
        self.assertEqual(history.changes, [["種類", "編集前", "編集後"], ["プレラ", "", "年末プレラ５"]])

    def test_changes_prush(self):
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"], prush=Prush.objects.create(name="夏プレラ"))
        import_timeline([make_row(premiere_rush="晩夏プレラ6")])

        song.refresh_from_db()
        self.assertEqual(song.prush.name, "晩夏プレラ6")
        self.assertIn(["プレラ", "夏プレラ", "晩夏プレラ6"], song.histories.get().changes)

    def test_empty_prush_does_not_clear_prush(self):
        # プ列が空欄の行は、登録されているプレラを消さない
        prush = Prush.objects.create(name="夏プレラ")
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"], prush=prush)
        result = import_timeline([make_row()])

        song.refresh_from_db()
        self.assertEqual(song.prush, prush)
        self.assertEqual(result.unchanged, 1)

    def test_creates_song_without_prush_for_excluded_row(self):
        # プ列が「︙」の行は、プレラ期間内でもプレラに参加していない曲のため、プレラを登録しない。プレラや日付も作らない（#1363）
        result = import_timeline([make_row(premiere_rush_excluded=True, date=date(2024, 12, 31))])

        song = result.created[0]
        self.assertIsNone(song.prush_id)
        self.assertFalse(Prush.objects.exists())
        self.assertNotIn("プレラ", [change[0] for change in song.histories.get().changes])

    def test_excluded_row_clears_prush(self):
        # 以前に「︙」の行を直前の行のプレラとして登録した曲は、プレラを消す。プレラ自体は他の曲が使うため消さない
        prush = Prush.objects.create(name="夏プレラ")
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"], prush=prush)
        result = import_timeline([make_row(premiere_rush_excluded=True)])

        song.refresh_from_db()
        self.assertIsNone(song.prush_id)
        self.assertTrue(Prush.objects.filter(pk=prush.pk).exists())
        history = song.histories.get()
        self.assertEqual(history.title, "曲のプレラを編集")
        self.assertEqual(history.changes, [["種類", "編集前", "編集後"], ["プレラ", "夏プレラ", ""]])
        self.assertEqual(len(result.updated), 1)

    def test_excluded_row_without_prush_is_unchanged(self):
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"])
        result = import_timeline([make_row(premiere_rush_excluded=True)])

        song.refresh_from_db()
        self.assertIsNone(song.prush_id)
        self.assertFalse(song.histories.exists())
        self.assertEqual((result.updated, result.unchanged), ([], 1))

    def test_excluded_row_does_not_clear_prush_of_locked_song(self):
        prush = Prush.objects.create(name="夏プレラ")
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa"], prush=prush, is_lock=True)
        result = import_timeline([make_row(premiere_rush_excluded=True)])

        song.refresh_from_db()
        self.assertEqual(song.prush, prush)
        self.assertEqual(result.lock, 1)

    def test_prush_row_before_excluded_row_is_used(self):
        # プレラの行と「︙」の行の両方に一致する曲は、プレラが毎回入れ替わらないよう最初の行（プレラの行）にする
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"])
        rows = [
            make_row(premiere_rush="夏プレラ", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(premiere_rush_excluded=True, urls=["https://youtu.be/bbbbbbbbbbb"]),
        ]
        import_timeline(rows)
        import_timeline(rows)

        song.refresh_from_db()
        self.assertEqual(song.prush.name, "夏プレラ")
        self.assertEqual(song.histories.count(), 1)

    def test_excluded_row_before_prush_row_is_used(self):
        # 「︙」の行が最初の行なら、後ろのプレラの行のプレラは付けず、毎回付けたり外したりしない
        prush = Prush.objects.create(name="夏プレラ")
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"], prush=prush)
        rows = [
            make_row(premiere_rush_excluded=True, urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(premiere_rush="夏プレラ", urls=["https://youtu.be/bbbbbbbbbbb"]),
        ]
        import_timeline(rows)
        import_timeline(rows)

        song.refresh_from_db()
        self.assertIsNone(song.prush_id)
        self.assertEqual(song.histories.count(), 1)

    def test_prush_row_after_excluded_row_does_not_prush_created_song(self):
        # 「︙」の行で新規作成した曲に、後ろの行（同じURL）のプレラを付けず、次の実行でも変わらない
        rows = [
            make_row(premiere_rush_excluded=True),
            make_row(premiere_rush="夏プレラ"),
        ]
        result = import_timeline(rows)
        import_timeline(rows)

        song = result.created[0]
        song.refresh_from_db()
        self.assertIsNone(song.prush_id)
        self.assertEqual(song.histories.count(), 1)
        self.assertFalse(Prush.objects.exists())

    def test_prush_of_first_row_is_used(self):
        # 複数の行に一致する曲は、プレラが毎回入れ替わらないよう最初の行のプレラにする
        song = create_song("曲", urls=["https://youtu.be/aaaaaaaaaaa", "https://youtu.be/bbbbbbbbbbb"])
        rows = [
            make_row(premiere_rush="夏プレラ", urls=["https://youtu.be/aaaaaaaaaaa"]),
            make_row(premiere_rush="晩夏プレラ6", urls=["https://youtu.be/bbbbbbbbbbb"]),
        ]
        import_timeline(rows)
        import_timeline(rows)

        song.refresh_from_db()
        self.assertEqual(song.prush.name, "夏プレラ")
        self.assertEqual(song.histories.count(), 1)
        self.assertFalse(Prush.objects.filter(name="晩夏プレラ6").exists())

    def test_skipped_row_does_not_create_prush(self):
        result = import_timeline([make_row(author="掲載拒否の作者", premiere_rush="夏プレラ")])

        self.assertEqual([reason for _, reason in result.skipped], ["掲載拒否の作者"])
        self.assertFalse(Prush.objects.exists())

    def test_recreates_deleted_editor(self):
        self.editor.delete()
        import_timeline([make_row()])

        history = History.objects.get()
        self.assertEqual(history.editor_id, 1)


class SaveSongTimelinesTest(TestCase):
    """年表で曲が載っている行（SongTimeline）の保存（曲のページの「年表で見る」「年表に登録する」ボタンに使う、#1269）"""

    def setUp(self):
        Editor.objects.create(pk=1, ip="")
        Author.objects.create(pk=1, name="全てあなたの所為です。")

    def get_timeline(self, song):
        return SongTimeline.objects.values_list("year", "sheet_id", "row", "is_lyrics_blank").get(song=song)

    def test_created_song(self):
        # 行のURLで新規作成した曲の行は、歌詞列が空なら「年表に登録する」にする
        result = import_timeline([make_row(year=2024, row=5, sheet_id=123)])

        self.assertEqual(self.get_timeline(result.created[0]), (2024, 123, 5, True))

    def test_updated_and_unchanged_songs(self):
        updated = create_song("更新する曲", urls=["https://youtu.be/AAAAAAAAAAA"])
        unchanged = create_song("変更なしの曲", urls=["https://youtu.be/AAAAAAAAAAB"])
        result = import_timeline([
            make_row(row=2, urls=["https://youtu.be/AAAAAAAAAAA"], category="カバー", lyrics_url=f"https://lyrics.imicomweb.com/songs/{updated.id}"),
            make_row(row=3, urls=["https://youtu.be/AAAAAAAAAAB"], category=""),
        ])

        self.assertEqual(len(result.updated), 1)
        self.assertEqual(result.unchanged, 1)
        self.assertEqual(self.get_timeline(updated), (2024, 1000, 2, False))
        self.assertEqual(self.get_timeline(unchanged), (2024, 1000, 3, True))

    def test_locked_song(self):
        # ロックされた曲は更新しなくても、年表の行は保存する（スキップ扱いにすると、既にある年表の行が削除されてしまう）
        locked = create_song("ロックされた曲", urls=["https://youtu.be/AAAAAAAAAAA"], is_lock=True)
        moved = create_song("行が移動したロックされた曲", urls=["https://youtu.be/AAAAAAAAAAB"], is_lock=True)
        SongTimeline.objects.create(song=moved, year=2024, sheet_id=1000, row=10, is_lyrics_blank=True)
        result = import_timeline([
            make_row(row=2, urls=["https://youtu.be/AAAAAAAAAAA"], category="カバー"),
            make_row(row=3, urls=["https://youtu.be/AAAAAAAAAAB"], lyrics_url=f"https://lyrics.imicomweb.com/songs/{moved.id}"),
        ])

        self.assertEqual(result.lock, 2)
        self.assertEqual(self.get_timeline(locked), (2024, 1000, 2, True))
        self.assertEqual(self.get_timeline(moved), (2024, 1000, 3, False))
        self.assertEqual(SongTimeline.objects.count(), 2)

    def test_lyrics_column_is_not_blank(self):
        # 歌詞列が空でなければ、別の曲のURLなどが書かれていても「年表に登録する」にしない
        song = create_song("曲", urls=["https://youtu.be/AAAAAAAAAAA"])
        other = create_song("別の曲")
        scratch = create_song("Scratchの曲", urls=["https://youtu.be/AAAAAAAAAAB"])
        import_timeline([
            make_row(row=2, urls=["https://youtu.be/AAAAAAAAAAA"], lyrics_url=f"https://lyrics.imicomweb.com/songs/{other.id}"),
            make_row(row=3, urls=["https://youtu.be/AAAAAAAAAAB"], lyrics_url="https://scratch.mit.edu/projects/1/"),
        ])

        self.assertFalse(self.get_timeline(song)[3])
        self.assertFalse(self.get_timeline(scratch)[3])
        self.assertFalse(SongTimeline.objects.filter(song=other).exists())

    def test_song_matched_by_lyrics_column(self):
        # URLが登録されておらず、歌詞列で一致した曲の行は、歌詞列が空ではない
        song = create_song("曲")
        import_timeline([make_row(title="曲", lyrics_url=f"https://lyrics.imicomweb.com/songs/{song.id}/")])

        self.assertEqual(self.get_timeline(song), (2024, 1000, 2, False))

    def test_first_row_of_multiple_rows(self):
        # カテゴリ・プレラと同様に、複数の行に一致する曲は最初の行にする
        song = create_song("曲", urls=["https://youtu.be/AAAAAAAAAAA"])
        import_timeline([
            make_row(year=2023, row=10, sheet_id=23, urls=["https://youtu.be/AAAAAAAAAAA"]),
            make_row(year=2024, row=2, sheet_id=24, urls=["https://youtu.be/AAAAAAAAAAA"], lyrics_url=f"https://lyrics.imicomweb.com/songs/{song.id}"),
        ])

        self.assertEqual(self.get_timeline(song), (2023, 23, 10, True))

    def test_skipped_and_excluded_rows(self):
        create_song("曲A", urls=["https://youtu.be/AAAAAAAAAAA"])
        create_song("曲B", urls=["https://youtu.be/AAAAAAAAAAB"])
        create_song("解読", urls=["https://youtu.be/AAAAAAAAAAC"])
        import_timeline([
            make_row(urls=["https://youtu.be/AAAAAAAAAAA", "https://youtu.be/AAAAAAAAAAB"]),
            make_row(category="解読", urls=["https://youtu.be/AAAAAAAAAAC"]),
        ])

        self.assertFalse(SongTimeline.objects.exists())

    def test_updates_moved_row_and_lyrics_url(self):
        # 年表の歌詞列に曲のページのURLが書かれた後の実行では、「年表に登録する」ではなくなる
        song = create_song("曲", urls=["https://youtu.be/AAAAAAAAAAA"])
        SongTimeline.objects.create(song=song, year=2024, sheet_id=1000, row=2, is_lyrics_blank=True)
        import_timeline([make_row(row=3, urls=["https://youtu.be/AAAAAAAAAAA"], lyrics_url=f"https://lyrics.imicomweb.com/songs/{song.id}")])

        self.assertEqual(self.get_timeline(song), (2024, 1000, 3, False))
        self.assertEqual(SongTimeline.objects.count(), 1)

    def test_deletes_rows_only_in_read_years(self):
        # 読み取った年の行に一致しなくなった曲の行は削除し、読み取っていない年（--yearオプション）の行は残す
        song = create_song("曲", urls=["https://youtu.be/AAAAAAAAAAA"])
        removed_row_song = create_song("年表から消えた曲")
        other_year_song = create_song("2023年の曲")
        SongTimeline.objects.create(song=removed_row_song, year=2024, sheet_id=1000, row=3)
        SongTimeline.objects.create(song=other_year_song, year=2023, sheet_id=23, row=3)
        import_timeline([make_row(year=2024, urls=["https://youtu.be/AAAAAAAAAAA"])])

        self.assertEqual(set(SongTimeline.objects.values_list("song", flat=True)), {song.id, other_year_song.id})
