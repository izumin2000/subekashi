"""
lib/url.py のテスト

URL正規化・判定・メディア情報取得のユーティリティ関数を対象とする。
外部通信は SEND_DISCORD=False のため実際には送信されない。
"""
from unittest.mock import patch, MagicMock
import requests
from django.test import SimpleTestCase
from subekashi.lib.url import (
    is_youtube_url,
    get_youtube_id,
    format_youtube_url,
    get_nicovideo_id,
    format_nicovideo_url,
    format_x_url,
    convert_av_to_bv,
    format_bilibili_url,
    format_soundcloud_url,
    resolve_soundcloud_short_url,
    resolve_soundcloud_short_urls,
    clean_url,
    get_allow_media,
    get_all_media,
)


class IsYoutubeUrlTest(SimpleTestCase):
    """is_youtube_url() のテスト"""

    def test_standard_youtube_url(self):
        self.assertTrue(is_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))

    def test_youtube_url_without_www(self):
        self.assertTrue(is_youtube_url("https://youtube.com/watch?v=dQw4w9WgXcQ"))

    def test_mobile_youtube_url(self):
        self.assertTrue(is_youtube_url("https://m.youtube.com/watch?v=dQw4w9WgXcQ"))

    def test_youtu_be_short_url(self):
        self.assertTrue(is_youtube_url("https://youtu.be/dQw4w9WgXcQ"))

    def test_youtube_shorts_url(self):
        self.assertTrue(is_youtube_url("https://youtube.com/shorts/abcdefghijk"))

    def test_youtube_url_with_extra_params(self):
        self.assertTrue(is_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=30"))

    def test_youtube_live_url(self):
        self.assertTrue(is_youtube_url("https://www.youtube.com/live/dQw4w9WgXcQ?feature=share"))
        self.assertTrue(is_youtube_url("https://youtube.com/live/dQw4w9WgXcQ"))

    def test_youtube_channel_live_page_is_not_video(self):
        # チャンネルのライブのページ・コミュニティ投稿は動画ではない
        self.assertFalse(is_youtube_url("https://www.youtube.com/@subekashi/live"))
        self.assertFalse(is_youtube_url("https://www.youtube.com/post/Ugz2NFeQm6RobFzqwPB4AaABCQ"))

    def test_niconico_url_is_not_youtube(self):
        self.assertFalse(is_youtube_url("https://nicovideo.jp/watch/sm12345678"))

    def test_x_url_is_not_youtube(self):
        self.assertFalse(is_youtube_url("https://x.com/user/status/123"))

    def test_empty_string(self):
        self.assertFalse(is_youtube_url(""))

    def test_plain_text(self):
        self.assertFalse(is_youtube_url("youtube"))


class GetYoutubeIdTest(SimpleTestCase):
    """get_youtube_id() のテスト"""

    def test_standard_url(self):
        self.assertEqual(
            get_youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )

    def test_youtu_be_url(self):
        self.assertEqual(
            get_youtube_id("https://youtu.be/dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )

    def test_shorts_url(self):
        self.assertEqual(
            get_youtube_id("https://youtube.com/shorts/abcdefghijk"),
            "abcdefghijk",
        )

    def test_live_url(self):
        self.assertEqual(
            get_youtube_id("https://www.youtube.com/live/dQw4w9WgXcQ?si=xxxx"),
            "dQw4w9WgXcQ",
        )

    def test_non_youtube_url_returns_original(self):
        url = "https://example.com"
        self.assertEqual(get_youtube_id(url), url)


class FormatYoutubeUrlTest(SimpleTestCase):
    """format_youtube_url() のテスト"""

    def test_standard_url_is_shortened(self):
        self.assertEqual(
            format_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            "https://youtu.be/dQw4w9WgXcQ",
        )

    def test_already_short_url_is_unchanged(self):
        self.assertEqual(
            format_youtube_url("https://youtu.be/dQw4w9WgXcQ"),
            "https://youtu.be/dQw4w9WgXcQ",
        )

    def test_non_youtube_url_is_unchanged(self):
        url = "https://nicovideo.jp/watch/sm12345678"
        self.assertEqual(format_youtube_url(url), url)

    def test_youtube_url_with_timestamp(self):
        self.assertEqual(
            format_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=30"),
            "https://youtu.be/dQw4w9WgXcQ",
        )

    def test_live_url_is_shortened(self):
        self.assertEqual(
            format_youtube_url("https://www.youtube.com/live/dQw4w9WgXcQ?feature=share"),
            "https://youtu.be/dQw4w9WgXcQ",
        )


class FormatXUrlTest(SimpleTestCase):
    """format_x_url() のテスト"""

    def test_twitter_url_query_is_removed(self):
        self.assertEqual(
            format_x_url("https://twitter.com/user/status/123?s=20"),
            "https://x.com/user/status/123",
        )

    def test_x_com_url_unchanged(self):
        self.assertEqual(
            format_x_url("https://x.com/user/status/123"),
            "https://x.com/user/status/123",
        )

    def test_twitter_scheme_normalized_to_https(self):
        result = format_x_url("http://twitter.com/user/status/123")
        self.assertTrue(result.startswith("https://"))

    def test_twitter_domain_normalized_to_x_com(self):
        result = format_x_url("https://twitter.com/user/status/123")
        self.assertIn("x.com", result)

    def test_non_x_url_is_unchanged(self):
        url = "https://example.com/path?q=1"
        self.assertEqual(format_x_url(url), url)

    def test_fragment_is_removed(self):
        result = format_x_url("https://twitter.com/user/status/123#top")
        self.assertNotIn("#top", result)


class GetNicovideoIdTest(SimpleTestCase):
    """get_nicovideo_id() のテスト（#1374）"""

    def test_returns_video_id_for_each_url_form(self):
        for url in [
            "https://nicovideo.jp/watch/sm12345678",
            "https://www.nicovideo.jp/watch/sm12345678",
            "http://nicovideo.jp/watch/sm12345678",
            "https://sp.nicovideo.jp/watch/sm12345678",
            "https://nico.ms/sm12345678",
            "http://nico.ms/sm12345678",
            # 検索のキーワードとして渡される、「https://」の無いURL
            "nicovideo.jp/watch/sm12345678",
            "www.nicovideo.jp/watch/sm12345678",
            "sp.nicovideo.jp/watch/sm12345678",
            "nico.ms/sm12345678",
            # スキーム・ホストの大文字小文字は区別しない
            "HTTPS://WWW.NICOVIDEO.JP/watch/sm12345678",
            "https://NICO.MS/sm12345678",
        ]:
            with self.subTest(url=url):
                self.assertEqual(get_nicovideo_id(url), "sm12345678")

    def test_ignores_surrounding_whitespace(self):
        # clean_urlは前後の空白を取り除かない。/api/songlink/などは、取り除かずにclean_urlへ渡す
        for url in [" https://nicovideo.jp/watch/sm1", "https://nicovideo.jp/watch/sm1 ", "\t www.nicovideo.jp/watch/sm1\n"]:
            with self.subTest(url=url):
                self.assertEqual(get_nicovideo_id(url), "sm1")

    def test_extra_path_after_video_id_is_ignored(self):
        # 動画IDの後ろは「/」「?」「#」か末尾であればよく、余分なパスは無視する（以前の埋め込みの判定と同じ）
        for url in ["https://nicovideo.jp/watch/sm1/foo", "https://nicovideo.jp/watch/sm1/foo/bar?x=1", "https://nico.ms/sm1/foo"]:
            with self.subTest(url=url):
                self.assertEqual(get_nicovideo_id(url), "sm1")

    def test_returns_video_id_with_prefix_nm_so_or_digits_only(self):
        for video_id in ["nm1", "so1", "1234567890"]:
            with self.subTest(video_id=video_id):
                self.assertEqual(get_nicovideo_id(f"https://nicovideo.jp/watch/{video_id}"), video_id)
                self.assertEqual(get_nicovideo_id(f"https://nico.ms/{video_id}"), video_id)

    def test_ignores_query_fragment_and_trailing_path(self):
        for url in [
            "https://nicovideo.jp/watch/sm1?ref=twitter&from=30",
            "https://nicovideo.jp/watch/sm1#comment",
            "https://nicovideo.jp/watch/sm1/",
            "https://nico.ms/sm1?ref=twitter",
        ]:
            with self.subTest(url=url):
                self.assertEqual(get_nicovideo_id(url), "sm1")

    def test_video_id_is_lowercased(self):
        self.assertEqual(get_nicovideo_id("http://www.nicovideo.jp/watch/SM1"), "sm1")

    def test_non_video_url_returns_none(self):
        for url in [
            "https://nicovideo.jp/user/12345",
            "https://nicovideo.jp/mylist/12345",
            "https://nicovideo.jp/series/12345",
            "https://nicovideo.jp/watch/",
            "https://nicovideo.jp/watch/sm12345abc",
            "https://live.nicovideo.jp/watch/lv12345",
            "https://nico.ms/",
            "https://nico.ms/user/12345",
            "https://nico.ms/sm12345abc",
            "https://youtu.be/dQw4w9WgXcQ",
            "",
            "   ",
        ]:
            with self.subTest(url=url):
                self.assertIsNone(get_nicovideo_id(url))

    def test_unsupported_id_prefixes_return_none(self):
        # 動画IDは「sm」「nm」「so」か数字のみ。ショート動画（ss）・生放送（lv）・コミュニティ（co）などは対象外
        for video_id in ["ss46180469", "lv12345", "co12345", "ch12345", "sm", "SS46180469"]:
            with self.subTest(video_id=video_id):
                self.assertIsNone(get_nicovideo_id(f"https://nicovideo.jp/watch/{video_id}"))
                self.assertIsNone(get_nicovideo_id(f"https://nico.ms/{video_id}"))
        self.assertIsNone(get_nicovideo_id("https://nicovideo.jp/shorts/ss46639481"))

    def test_lookalike_host_returns_none(self):
        for url in [
            "https://nicovideo.jp.attacker.example/watch/sm1",
            "https://attacker.example/nicovideo.jp/watch/sm1",
            "https://nicoXms.example.net/sm1",
            "https://attacker-nico.ms/sm1",
            "https://nico.ms.attacker.example/sm1",
        ]:
            with self.subTest(url=url):
                self.assertIsNone(get_nicovideo_id(url))


class FormatNicovideoUrlTest(SimpleTestCase):
    """format_nicovideo_url() のテスト（#1374）"""

    def test_watch_url_is_shortened_to_nico_ms(self):
        self.assertEqual(format_nicovideo_url("https://nicovideo.jp/watch/sm12345678"), "https://nico.ms/sm12345678")

    def test_www_and_smartphone_and_http_are_shortened(self):
        for url in [
            "https://www.nicovideo.jp/watch/sm12345678",
            "http://nicovideo.jp/watch/sm12345678",
            "https://sp.nicovideo.jp/watch/sm12345678",
        ]:
            with self.subTest(url=url):
                self.assertEqual(format_nicovideo_url(url), "https://nico.ms/sm12345678")

    def test_query_and_fragment_and_trailing_slash_are_removed(self):
        for url in [
            "https://nicovideo.jp/watch/sm12345678?ref=twitter&from=30",
            "https://nicovideo.jp/watch/sm12345678#comment",
            "https://nicovideo.jp/watch/sm12345678/",
            "https://nico.ms/sm12345678?ref=twitter",
        ]:
            with self.subTest(url=url):
                self.assertEqual(format_nicovideo_url(url), "https://nico.ms/sm12345678")

    def test_already_short_url_is_unchanged(self):
        self.assertEqual(format_nicovideo_url("https://nico.ms/sm12345678"), "https://nico.ms/sm12345678")

    def test_url_without_scheme_gets_https(self):
        for url in ["nicovideo.jp/watch/sm12345678", "www.nicovideo.jp/watch/sm12345678", "nico.ms/sm12345678"]:
            with self.subTest(url=url):
                self.assertEqual(format_nicovideo_url(url), "https://nico.ms/sm12345678")

    def test_surrounding_whitespace_is_removed(self):
        for url in [" https://www.nicovideo.jp/watch/sm1", "https://nicovideo.jp/watch/sm1\n", " nico.ms/sm1 "]:
            with self.subTest(url=url):
                self.assertEqual(format_nicovideo_url(url), "https://nico.ms/sm1")

    def test_extra_path_after_video_id_is_dropped(self):
        self.assertEqual(format_nicovideo_url("https://nicovideo.jp/watch/sm1/foo?x=1"), "https://nico.ms/sm1")

    def test_http_short_url_gets_https(self):
        self.assertEqual(format_nicovideo_url("http://nico.ms/sm12345678"), "https://nico.ms/sm12345678")

    def test_video_id_is_lowercased(self):
        self.assertEqual(format_nicovideo_url("http://www.nicovideo.jp/watch/SM12345678"), "https://nico.ms/sm12345678")

    def test_nm_so_and_digits_only_ids_are_shortened(self):
        for video_id in ["nm1", "so1", "1234567890"]:
            with self.subTest(video_id=video_id):
                self.assertEqual(format_nicovideo_url(f"https://nicovideo.jp/watch/{video_id}"), f"https://nico.ms/{video_id}")

    def test_non_video_urls_are_unchanged(self):
        for url in [
            "https://nicovideo.jp/user/12345",
            "https://nicovideo.jp/mylist/12345?ref=x",
            "https://nicovideo.jp/watch/sm12345abc",
            "https://nicovideo.jp/watch/ss46180469",
            "https://nicovideo.jp/shorts/ss46639481",
            "https://live.nicovideo.jp/watch/lv12345",
            "https://nico.ms/user/12345",
            "https://nicovideo.jp.attacker.example/watch/sm1",
            "https://youtu.be/dQw4w9WgXcQ",
            "",
        ]:
            with self.subTest(url=url):
                self.assertEqual(format_nicovideo_url(url), url)


class ConvertAvToBvTest(SimpleTestCase):
    """convert_av_to_bv() のテスト（#1246）"""

    def test_known_pairs(self):
        cases = [
            # ビリビリ動画がBV番号を導入したときに例として示した組
            (170001, "BV17x411w7KC"),
            # すべあな界隈年表にBV番号で、DBにav番号で登録されていた動画
            (417727107, "BV1qV411J7Kq"),
            # av番号が2^30を超えた2024年以降の動画
            (111298867365120, "BV1L9Uoa9EUx"),
        ]
        for aid, bvid in cases:
            with self.subTest(aid=aid):
                self.assertEqual(convert_av_to_bv(aid), bvid)


class FormatBilibiliUrlTest(SimpleTestCase):
    """format_bilibili_url() のテスト（#1246）"""

    def test_www_trailing_slash_and_query_are_removed(self):
        self.assertEqual(
            format_bilibili_url("https://www.bilibili.com/video/BV11ar4YcEyF/?spm_id_from=333.1387.homepage.video_card.click&vd_source=e58d08ec4f151c8816a037087220fbd5"),
            "https://bilibili.com/video/BV11ar4YcEyF",
        )

    def test_formatted_url_is_unchanged(self):
        url = "https://bilibili.com/video/BV11ar4YcEyF"
        self.assertEqual(format_bilibili_url(url), url)

    def test_mobile_and_http_url_are_formatted(self):
        for url in ["https://m.bilibili.com/video/BV11ar4YcEyF", "http://bilibili.com/video/BV11ar4YcEyF#reply"]:
            with self.subTest(url=url):
                self.assertEqual(format_bilibili_url(url), "https://bilibili.com/video/BV11ar4YcEyF")

    def test_av_url_is_converted_to_bv(self):
        self.assertEqual(
            format_bilibili_url("https://www.bilibili.com/video/av417727107/"),
            "https://bilibili.com/video/BV1qV411J7Kq",
        )

    def test_page_after_first_is_kept(self):
        # すべあな界隈年表には、1つの動画のパートごとに別の曲が載っている
        cases = [
            ("https://www.bilibili.com/video/BV1in4y1Q7qw?p=1", "https://bilibili.com/video/BV1in4y1Q7qw"),
            ("https://www.bilibili.com/video/BV1in4y1Q7qw?p=2", "https://bilibili.com/video/BV1in4y1Q7qw?p=2"),
            ("https://www.bilibili.com/video/BV1in4y1Q7qw?p=3&vd_source=e746505daf0168401b3bf90bae76310d", "https://bilibili.com/video/BV1in4y1Q7qw?p=3"),
            ("https://bilibili.com/video/av417727107/?spm_id_from=333.999.0.0&p=02", "https://bilibili.com/video/BV1qV411J7Kq?p=2"),
            ("https://bilibili.com/video/BV1in4y1Q7qw?p=abc", "https://bilibili.com/video/BV1in4y1Q7qw"),
        ]
        for url, expected in cases:
            with self.subTest(url=url):
                self.assertEqual(format_bilibili_url(url), expected)

    def test_url_without_video_id_is_unchanged(self):
        for url in [
            # BV番号の桁数が多い（すべあな界隈年表にある誤記）
            "https://www.bilibili.com/video/BV1bcvtezEAcc",
            # BV番号に変換できない大きさのav番号
            "https://www.bilibili.com/video/av2251799813685248",
            "https://www.bilibili.com/audio/au2080348",
            "https://space.bilibili.com/12345678",
            "https://bilibili.com.attacker.example/video/BV11ar4YcEyF",
            "https://nicovideo.jp/watch/sm12345678",
        ]:
            with self.subTest(url=url):
                self.assertEqual(format_bilibili_url(url), url)


class FormatSoundcloudUrlTest(SimpleTestCase):
    """format_soundcloud_url() のテスト（#1329）"""

    def test_mobile_url_with_set_query_is_formatted(self):
        self.assertEqual(
            format_soundcloud_url("https://m.soundcloud.com/somnolence052/somnolence_7?in=somnolence052%2Fsets%2Fsomnolence"),
            "https://soundcloud.com/somnolence052/somnolence_7",
        )

    def test_formatted_url_is_returned_as_is(self):
        url = "https://soundcloud.com/somnolence052/somnolence_7"
        self.assertEqual(format_soundcloud_url(url), url)

    def test_www_http_trailing_slash_and_fragment_are_formatted(self):
        for url in [
            "http://soundcloud.com/somnolence052/somnolence_7",
            "https://www.soundcloud.com/somnolence052/somnolence_7/",
            "https://soundcloud.com/somnolence052/somnolence_7#comments",
        ]:
            with self.subTest(url=url):
                self.assertEqual(format_soundcloud_url(url), "https://soundcloud.com/somnolence052/somnolence_7")

    def test_tracking_queries_are_removed(self):
        for url in [
            "https://soundcloud.com/q4vgovlwwmsh/remix-wav?utm_source=clipboard&utm_medium=text&utm_campaign=social_sharing",
            "https://soundcloud.com/q4vgovlwwmsh/remix-wav?si=abcdef0123456789&utm_source=clipboard",
            "https://soundcloud.com/q4vgovlwwmsh/remix-wav/?in=q4vgovlwwmsh/sets/remix",
        ]:
            with self.subTest(url=url):
                self.assertEqual(format_soundcloud_url(url), "https://soundcloud.com/q4vgovlwwmsh/remix-wav")

    def test_secret_token_is_kept_and_other_queries_are_removed(self):
        self.assertEqual(
            format_soundcloud_url("https://m.soundcloud.com/user/private-track/?secret_token=s-AbCdE&in=user/sets/x&utm_source=clipboard"),
            "https://soundcloud.com/user/private-track?secret_token=s-AbCdE",
        )

    def test_path_case_is_kept(self):
        self.assertEqual(
            format_soundcloud_url("https://soundcloud.com/User_Name/Track-1?in=User_Name/sets/Set"),
            "https://soundcloud.com/User_Name/Track-1",
        )

    def test_set_and_profile_urls_are_formatted(self):
        self.assertEqual(
            format_soundcloud_url("https://m.soundcloud.com/somnolence052/sets/somnolence?utm_source=clipboard"),
            "https://soundcloud.com/somnolence052/sets/somnolence",
        )
        self.assertEqual(
            format_soundcloud_url("https://soundcloud.com/somnolence052/"),
            "https://soundcloud.com/somnolence052",
        )

    def test_short_url_keeps_host_and_drops_query_and_trailing_slash(self):
        self.assertEqual(
            format_soundcloud_url("http://on.soundcloud.com/wlGn73KGoAXKoRFn6S/?utm_source=clipboard"),
            "https://on.soundcloud.com/wlGn73KGoAXKoRFn6S",
        )

    def test_other_urls_are_returned_as_is(self):
        for url in [
            "https://youtu.be/dQw4w9WgXcQ",
            "https://nicovideo.jp/watch/sm12345678?ref=x",
            "https://soundcloud.com.attacker.example/user/track?in=x",
            "https://attacker.example/soundcloud.com/user/track?in=x",
            "https://api.soundcloud.com/tracks/123?in=x",
            "",
        ]:
            with self.subTest(url=url):
                self.assertEqual(format_soundcloud_url(url), url)


class ResolveSoundcloudShortUrlTest(SimpleTestCase):
    """resolve_soundcloud_short_url() のテスト（#1329）。外部通信はモックする"""

    @staticmethod
    def _response(location=None, status_code=302):
        response = MagicMock()
        response.status_code = status_code
        response.headers = {"Location": location} if location else {}
        return response

    def test_short_url_is_resolved_to_formatted_url(self):
        location = "https://soundcloud.com/somnolence052/somnolence_7?utm_source=clipboard&utm_medium=text&utm_campaign=social_sharing"
        with patch("subekashi.lib.url.requests.get", return_value=self._response(location)) as mock_get:
            result = resolve_soundcloud_short_url("https://on.soundcloud.com/wlGn73KGoAXKoRFn6S")
        self.assertEqual(result, "https://soundcloud.com/somnolence052/somnolence_7")
        # リダイレクトは追わず、Locationだけを読む
        mock_get.assert_called_once()
        self.assertEqual(mock_get.call_args.args[0], "https://on.soundcloud.com/wlGn73KGoAXKoRFn6S")
        self.assertIs(mock_get.call_args.kwargs["allow_redirects"], False)
        self.assertIn("timeout", mock_get.call_args.kwargs)

    def test_request_goes_only_to_short_host_even_if_url_has_query_or_http(self):
        location = "https://soundcloud.com/somnolence052/somnolence_7"
        with patch("subekashi.lib.url.requests.get", return_value=self._response(location)) as mock_get:
            resolve_soundcloud_short_url("http://on.soundcloud.com/wlGn73KGoAXKoRFn6S?x=https://attacker.example/")
        self.assertEqual(mock_get.call_args.args[0], "https://on.soundcloud.com/wlGn73KGoAXKoRFn6S")

    def test_not_short_url_is_returned_without_request(self):
        for url in [
            "https://soundcloud.com/somnolence052/somnolence_7",
            "https://m.soundcloud.com/somnolence052/somnolence_7",
            "https://on.soundcloud.com.attacker.example/abc",
            "https://attacker.example/on.soundcloud.com/abc",
            "https://youtu.be/dQw4w9WgXcQ",
            "https://on.soundcloud.com",
            "https://on.soundcloud.com/",
            "",
        ]:
            with self.subTest(url=url):
                with patch("subekashi.lib.url.requests.get") as mock_get:
                    self.assertEqual(resolve_soundcloud_short_url(url), url)
                mock_get.assert_not_called()

    def test_connection_error_and_timeout_return_original_url(self):
        url = "https://on.soundcloud.com/wlGn73KGoAXKoRFn6S"
        for error in [requests.ConnectionError(), requests.Timeout()]:
            with self.subTest(error=type(error).__name__):
                with patch("subekashi.lib.url.requests.get", side_effect=error):
                    self.assertEqual(resolve_soundcloud_short_url(url), url)

    def test_missing_short_url_without_location_returns_original_url(self):
        url = "https://on.soundcloud.com/doesnotexist0000"
        with patch("subekashi.lib.url.requests.get", return_value=self._response(None, status_code=404)):
            self.assertEqual(resolve_soundcloud_short_url(url), url)

    def test_location_to_other_site_or_top_page_returns_original_url(self):
        url = "https://on.soundcloud.com/wlGn73KGoAXKoRFn6S"
        for location in [
            "https://attacker.example/somnolence052/somnolence_7",
            "https://soundcloud.com.attacker.example/somnolence052/somnolence_7",
            "https://soundcloud.com/",
            "https://on.soundcloud.com/another",
        ]:
            with self.subTest(location=location):
                with patch("subekashi.lib.url.requests.get", return_value=self._response(location)):
                    self.assertEqual(resolve_soundcloud_short_url(url), url)


class ResolveSoundcloudShortUrlsTest(SimpleTestCase):
    """resolve_soundcloud_short_urls() のテスト（#1329）。外部通信はモックする"""

    @staticmethod
    def _resolve_by_path(url, **kwargs):
        response = MagicMock()
        response.headers = {"Location": f"https://soundcloud.com/user/{url.rsplit('/', 1)[1]}?utm_source=clipboard"}
        return response

    def test_short_urls_are_resolved_and_order_is_kept(self):
        urls = [
            "https://youtu.be/dQw4w9WgXcQ",
            "https://on.soundcloud.com/aaa",
            "https://soundcloud.com/user/bbb",
            "https://on.soundcloud.com/ccc",
        ]
        with patch("subekashi.lib.url.requests.get", side_effect=self._resolve_by_path) as mock_get:
            result = resolve_soundcloud_short_urls(urls)
        self.assertEqual(result, [
            "https://youtu.be/dQw4w9WgXcQ",
            "https://soundcloud.com/user/aaa",
            "https://soundcloud.com/user/bbb",
            "https://soundcloud.com/user/ccc",
        ])
        self.assertEqual(mock_get.call_count, 2)

    def test_skip_urls_are_not_resolved(self):
        with patch("subekashi.lib.url.requests.get", side_effect=self._resolve_by_path) as mock_get:
            result = resolve_soundcloud_short_urls(
                ["https://on.soundcloud.com/aaa", "https://on.soundcloud.com/bbb"],
                skip_urls={"https://on.soundcloud.com/aaa"},
            )
        self.assertEqual(result, ["https://on.soundcloud.com/aaa", "https://soundcloud.com/user/bbb"])
        self.assertEqual(mock_get.call_count, 1)

    def test_same_short_url_is_resolved_once(self):
        with patch("subekashi.lib.url.requests.get", side_effect=self._resolve_by_path) as mock_get:
            result = resolve_soundcloud_short_urls(["https://on.soundcloud.com/aaa"] * 3)
        self.assertEqual(result, ["https://soundcloud.com/user/aaa"] * 3)
        mock_get.assert_called_once()

    def test_short_urls_over_limit_are_returned_as_is(self):
        urls = [f"https://on.soundcloud.com/s{i}" for i in range(8)]
        with patch("subekashi.lib.url.requests.get", side_effect=self._resolve_by_path) as mock_get:
            result = resolve_soundcloud_short_urls(urls)
        self.assertEqual(mock_get.call_count, 5)
        self.assertEqual(result[:5], [f"https://soundcloud.com/user/s{i}" for i in range(5)])
        self.assertEqual(result[5:], urls[5:])

    def test_repeated_short_urls_do_not_use_up_the_limit(self):
        urls = [f"https://on.soundcloud.com/s{i}" for i in range(5)] * 2
        with patch("subekashi.lib.url.requests.get", side_effect=self._resolve_by_path) as mock_get:
            result = resolve_soundcloud_short_urls(urls)
        self.assertEqual(mock_get.call_count, 5)
        self.assertEqual(result, [f"https://soundcloud.com/user/s{i}" for i in range(5)] * 2)

    def test_empty_list_returns_empty_list(self):
        with patch("subekashi.lib.url.requests.get") as mock_get:
            self.assertEqual(resolve_soundcloud_short_urls([]), [])
        mock_get.assert_not_called()


class CleanUrlTest(SimpleTestCase):
    """clean_url() のテスト"""

    def test_space_before_comma_is_removed(self):
        result = clean_url("https://youtu.be/aaaaaaaaaaa ,https://youtu.be/bbbbbbbbbbb")
        self.assertNotIn(" ", result)

    def test_space_after_comma_is_removed(self):
        result = clean_url("https://youtu.be/aaaaaaaaaaa, https://youtu.be/bbbbbbbbbbb")
        self.assertNotIn(" ,", result)
        self.assertNotIn(", ", result)

    def test_www_is_removed_from_url(self):
        result = clean_url("https://www.nicovideo.jp/watch/sm12345678")
        self.assertNotIn("//www.", result)

    def test_youtube_url_is_shortened(self):
        result = clean_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(result, "https://youtu.be/dQw4w9WgXcQ")

    def test_youtube_live_url_is_shortened(self):
        result = clean_url("https://www.youtube.com/live/dQw4w9WgXcQ?si=xxxx")
        self.assertEqual(result, "https://youtu.be/dQw4w9WgXcQ")

    def test_nicovideo_url_is_shortened_to_nico_ms(self):
        # #1374: www.・スマホ版・http・クエリ・末尾の/を揃えて、nico.msの短縮URLにする
        result = clean_url("https://www.nicovideo.jp/watch/sm12345678?ref=twitter,http://sp.nicovideo.jp/watch/sm1/,https://nico.ms/sm2")
        self.assertEqual(result, "https://nico.ms/sm12345678,https://nico.ms/sm1,https://nico.ms/sm2")

    def test_nicovideo_url_without_scheme_is_shortened_to_nico_ms(self):
        # URLの検索（/api/song/?url=）では、「https://」の無いURLが渡される
        self.assertEqual(clean_url("nicovideo.jp/watch/sm33837379"), "https://nico.ms/sm33837379")

    def test_nicovideo_url_with_www_and_without_scheme_is_shortened_to_nico_ms(self):
        # 「//www.」の置き換えは「https://」が無いと効かないため、get_nicovideo_idが「www.」付きも受け付ける
        self.assertEqual(clean_url("www.nicovideo.jp/watch/sm33837379"), "https://nico.ms/sm33837379")

    def test_nicovideo_url_with_surrounding_whitespace_is_shortened_to_nico_ms(self):
        self.assertEqual(clean_url(" https://www.nicovideo.jp/watch/sm1 "), "https://nico.ms/sm1")
        self.assertEqual(clean_url("https://youtu.be/dQw4w9WgXcQ, https://www.nicovideo.jp/watch/sm1 "), "https://youtu.be/dQw4w9WgXcQ,https://nico.ms/sm1")

    def test_unsupported_nicovideo_id_is_not_shortened(self):
        result = clean_url("https://www.nicovideo.jp/watch/ss46180469,https://nicovideo.jp/shorts/ss46639481")
        self.assertEqual(result, "https://nicovideo.jp/watch/ss46180469,https://nicovideo.jp/shorts/ss46639481")

    def test_non_video_nicovideo_url_is_not_shortened(self):
        result = clean_url("https://www.nicovideo.jp/user/12345,https://nicovideo.jp/mylist/12345/")
        self.assertEqual(result, "https://nicovideo.jp/user/12345,https://nicovideo.jp/mylist/12345")

    def test_google_redirect_prefix_is_removed(self):
        result = clean_url("https://www.google.com/url?q=https://youtu.be/dQw4w9WgXcQ")
        self.assertNotIn("google.com", result)

    def test_multiple_urls_are_joined_with_comma(self):
        result = clean_url("https://youtu.be/aaaaaaaaaaa,https://youtu.be/bbbbbbbbbbb")
        parts = result.split(",")
        self.assertEqual(len(parts), 2)

    def test_twitter_url_is_normalized(self):
        result = clean_url("https://twitter.com/user/status/123?s=20")
        self.assertIn("x.com", result)
        self.assertNotIn("?s=20", result)

    def test_bilibili_url_is_formatted(self):
        result = clean_url("https://www.bilibili.com/video/av417727107/,https://www.bilibili.com/video/BV1in4y1Q7qw/?p=2")
        self.assertEqual(result, "https://bilibili.com/video/BV1qV411J7Kq,https://bilibili.com/video/BV1in4y1Q7qw?p=2")

    def test_soundcloud_url_is_formatted(self):
        # #1329: スマホ版・開いたセットのクエリ・http・末尾の/を揃える
        result = clean_url("https://m.soundcloud.com/somnolence052/somnolence_7?in=somnolence052%2Fsets%2Fsomnolence,http://soundcloud.com/q4vgovlwwmsh/remix-wav/")
        self.assertEqual(result, "https://soundcloud.com/somnolence052/somnolence_7,https://soundcloud.com/q4vgovlwwmsh/remix-wav")

    def test_soundcloud_short_url_is_not_resolved(self):
        # clean_urlは外部と通信しないため、短縮URLの転送先は取得しない
        with patch("subekashi.lib.url.requests.get") as mock_get:
            result = clean_url("https://on.soundcloud.com/wlGn73KGoAXKoRFn6S/")
        self.assertEqual(result, "https://on.soundcloud.com/wlGn73KGoAXKoRFn6S")
        mock_get.assert_not_called()

    def test_trailing_slash_is_removed(self):
        result = clean_url("https://nicovideo.jp/watch/sm12345678/")
        self.assertFalse(result.endswith('/'))

    def test_trailing_slash_removed_from_multiple_urls(self):
        result = clean_url("https://nicovideo.jp/watch/sm12345678/,https://x.com/user/status/123/")
        for url in result.split(","):
            self.assertFalse(url.endswith('/'))


class GetAllowMediaTest(SimpleTestCase):
    """get_allow_media() のテスト"""

    def test_youtube_url_returns_youtube_media(self):
        result = get_allow_media("https://youtu.be/dQw4w9WgXcQ")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "youtube")

    def test_x_url_returns_x_media(self):
        result = get_allow_media("https://x.com/user/status/123")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "x")

    def test_nicovideo_url_returns_nicovideo_media(self):
        result = get_allow_media("https://nicovideo.jp/watch/sm12345678")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "nicovideo")

    def test_nico_ms_url_returns_nicovideo_media(self):
        # #1374: 短縮URLのnico.msもニコニコ動画として許可する
        result = get_allow_media("https://nico.ms/sm12345678")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "nicovideo")

    def test_unknown_url_returns_false(self):
        result = get_allow_media("https://unknown-domain-xyz.example.com/path")
        self.assertFalse(result)

    def test_soundcloud_url_returns_soundcloud_media(self):
        result = get_allow_media("https://soundcloud.com/artist/track")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "soundcloud")

    def test_bluesky_url_returns_bluesky_media(self):
        result = get_allow_media("https://bsky.app/profile/example.bsky.social")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "bluesky")

    def test_vimesis_url_returns_vimesis_media(self):
        result = get_allow_media("https://main.vimesis.com/channel/@subekashi")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "vimesis")

    def test_vimesis_dot_not_treated_as_wildcard(self):
        # Issue #1056: 正規表現のドットが未エスケープだと "vimesisXcom" のような
        # 文字列にも誤マッチしてしまうため、エスケープ後は許可されないことを確認する
        result = get_allow_media("https://vimesisXcom.example.net/")
        self.assertFalse(result)

    def test_youtube_dot_not_treated_as_wildcard(self):
        result = get_allow_media("https://youtuXbe.example.net/")
        self.assertFalse(result)

    def test_x_dot_not_treated_as_wildcard(self):
        result = get_allow_media("https://xXcom.example.net/")
        self.assertFalse(result)

    def test_nicovideo_dot_not_treated_as_wildcard(self):
        result = get_allow_media("https://nicovideoXjp.example.net/")
        self.assertFalse(result)

    def test_nico_ms_dot_not_treated_as_wildcard(self):
        result = get_allow_media("https://nicoXms.example.net/")
        self.assertFalse(result)

    def test_nico_ms_lookalike_domain_is_not_allowed(self):
        for url in ["https://attacker-nico.ms/sm1", "https://nico.ms.attacker.example/sm1"]:
            with self.subTest(url=url):
                self.assertFalse(get_allow_media(url))

    def test_soundcloud_dot_not_treated_as_wildcard(self):
        result = get_allow_media("https://soundcloudXcom.example.net/")
        self.assertFalse(result)

    def test_bandcamp_dot_not_treated_as_wildcard(self):
        result = get_allow_media("https://bandcampXcom.example.net/")
        self.assertFalse(result)

    def test_bilibili_dot_not_treated_as_wildcard(self):
        result = get_allow_media("https://bilibiliXcom.example.net/")
        self.assertFalse(result)

    def test_vimesis_domain_suffix_spoofing_returns_false(self):
        # 末尾側に境界チェックがないと vimesis.com.attacker.example のような
        # なりすましドメインにも誤マッチしてしまうため、拒否されることを確認する
        result = get_allow_media("https://vimesis.com.attacker.example/")
        self.assertFalse(result)

    def test_note_domain_prefix_spoofing_returns_false(self):
        # note のように元々先頭側の境界チェックがなかったエントリでも
        # xnote.comevil.net のような部分一致で誤マッチしないことを確認する
        result = get_allow_media("https://xnote.comevil.net/")
        self.assertFalse(result)

    def test_note_url_returns_note_media(self):
        result = get_allow_media("https://note.com/articles/abc123")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "note")

    def test_timeline_media_urls_return_media(self):
        # Issue #1247: すべあな界隈年表にあるURLは、曲の編集と同じくclean_urlを通してから判定しても許可される
        cases = [
            ("https://bowlroll.net/file/284458", "bowlroll"),
            ("https://misskey.io/notes/9t0cp2dmpjod01ls", "misskey"),
            ("https://booth.pm/ja/items/5057223", "booth"),
            ("https://example.booth.pm/items/5057223", "booth"),
            ("https://piapro.jp/t/WuJy", "piapro"),
            ("https://rechord.cc/4-DF3Y99flI", "rechord"),
            ("https://www.dropbox.com/scl/fi/abc/song.mp3?rlkey=xyz&dl=0", "dropbox"),
        ]
        for url, media_id in cases:
            with self.subTest(url=url):
                result = get_allow_media(clean_url(url))
                self.assertIsNot(result, False)
                self.assertEqual(result["id"], media_id)

    def test_timeline_media_spoofed_domains_return_false(self):
        for url in [
            "https://bowlrollXnet.example.net/",
            "https://xmisskey.io/",
            "https://booth.pm.attacker.example/",
            "https://piapro.jp.attacker.example/",
            "https://xrechord.cc/",
            "https://dropbox.com.attacker.example/",
        ]:
            with self.subTest(url=url):
                self.assertFalse(get_allow_media(url))

    def test_discord_url_returns_false(self):
        # Issue #1247: Discordのメッセージのリンクはサーバーの参加者しか見られないため許可しない
        result = get_allow_media("https://discord.com/channels/111/222/333")
        self.assertFalse(result)


class GetAllMediaTest(SimpleTestCase):
    """get_all_media() のテスト（SEND_DISCORD=False のため外部送信なし）"""

    def test_youtube_url_returns_youtube_media(self):
        result = get_all_media("https://youtu.be/dQw4w9WgXcQ")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "youtube")

    def test_x_url_returns_x_media(self):
        result = get_all_media("https://x.com/user/status/123")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "x")

    def test_nicovideo_url_returns_nicovideo_media(self):
        result = get_all_media("https://nicovideo.jp/watch/sm12345678")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "nicovideo")

    def test_nico_ms_url_returns_nicovideo_media(self):
        result = get_all_media("https://nico.ms/sm12345678")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "nicovideo")

    def test_booth_url_returns_booth_media(self):
        # Issue #1247: 許可したドメインは「許可されていないURL」として表示されない
        result = get_all_media("https://booth.pm/ja/items/5057223")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "booth")

    def test_unknown_url_returns_disallow_media(self):
        # 未登録URLは disallow エントリにフォールバックする（send_discordが呼ばれるがDEBUG=Trueのため送信なし）
        result = get_all_media("https://totally-unknown-domain-abc123.example.com/")
        self.assertIsNot(result, False)
        self.assertEqual(result["id"], "disallow")

    def test_result_contains_required_keys(self):
        result = get_all_media("https://youtu.be/dQw4w9WgXcQ")
        self.assertIn("id", result)
        self.assertIn("name", result)
        self.assertIn("icon", result)
