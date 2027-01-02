"""
管理コマンドのテスト

delete: is_removedをfalseのままにする--keep-linksオプションと、ユーザーが削除した曲（#1239）も完全に削除できることを検証する。
youtube: DBロック対策で処理方式を変更した後の挙動（id指定・全件処理・リンク無しスキップ・動画削除時の扱い）と、YouTube以外のURLがある曲を削除済みにしない挙動（#1136）、
APIの呼び出しに失敗した曲を更新しない挙動・クォータ超過時に処理を打ち切る挙動（#1146）、
全件処理を偶数日はidが偶数・奇数日はidが奇数の曲に分割する挙動（#1319）、
動画を最大50件ずつまとめて取得してクォータの消費を減らす挙動（#1321）を検証する。
backup: バックアップ先をサーバーストレージからGoogle Driveに変更した挙動（#1050）を検証する。
word: word.jsonから模倣単語候補をWordに一括登録する処理（#1053）を検証する。
ai: Song.lyricsの単語をランダムに入れ替えてgenetype="janome"のAiレコードをシードする処理を検証する。
stats: 月次統計(Stats)を最古のSongの月〜今月まで再計算する処理（#334）を検証する。
timeline: すべあな界隈年表の2018年〜今年（日本時間）のシートを読み取り、曲を登録・更新する処理（#52）を検証する。
deploy: リロードの再試行と、失敗を終了コード（CommandError）で伝える処理（#1300）を検証する。
copysong: 公開環境のAPIがプレラを名前で返す曲をコピーする処理（#1367）を検証する。
playlist: すべあな界隈曲の動画をYouTubeの再生リストに追加する処理（#1372）を検証する。
"""
import json
import os
import stat
import subprocess
import tempfile
import urllib.error
from datetime import date, datetime, timedelta, timezone as dt_timezone
from io import BytesIO, StringIO
from unittest.mock import MagicMock, call, mock_open, patch

import requests
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from subekashi.lib.timeline import TimelineError, TimelineRow
from subekashi.lib.youtube import YoutubeApiError, YoutubeApiUnavailableError
from subekashi.lib.youtube_playlist import PlaylistFullError
from article.models import Article
from subekashi.management.commands.backup import Command
from subekashi.management.commands.deploy import (
    RELOAD_ERROR_BODY_MAX_LENGTH, RELOAD_MAX_ATTEMPTS, RELOAD_RETRY_INTERVAL, RELOAD_TIMEOUT,
)
from subekashi.management.commands.sitemap import Command as SitemapCommand
from config.settings import ROOT_URL
from subekashi.models import Ai, Author, Editor, History, Prush, Song, SongLink, SongTimeline, Stats, Word
from subekashi.tests.test_lib_youtube import make_http_error, make_item

STATIC_STORAGE = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


def timezone_aware(year, month, day):
    return timezone.make_aware(datetime(year, month, day))


def timezone_aware_datetime(year, month, day, hour):
    return timezone.make_aware(datetime(year, month, day, hour))


class DeleteCommandTest(TestCase):
    """delete コマンドのテスト"""

    def setUp(self):
        self.song = Song.objects.create(title="削除テスト曲")
        self.link = SongLink.objects.create(url="https://youtu.be/deletetest01")
        self.link.songs.add(self.song)

    def test_delete_removes_song(self):
        call_command("delete", str(self.song.id))
        self.assertFalse(Song.all_objects.filter(pk=self.song.id).exists())

    def test_delete_removes_song_removed_by_user(self):
        # ユーザーが削除した曲（#1239）も完全に削除できる
        self.song.is_removed = True
        self.song.save()
        call_command("delete", str(self.song.id))
        self.assertFalse(Song.all_objects.filter(pk=self.song.id).exists())
        self.link.refresh_from_db()
        self.assertTrue(self.link.is_removed)

    def test_delete_sets_links_is_removed_true_by_default(self):
        call_command("delete", str(self.song.id))
        self.link.refresh_from_db()
        self.assertTrue(self.link.is_removed)

    def test_delete_with_keep_links_does_not_set_is_removed(self):
        call_command("delete", str(self.song.id), "--keep-links")
        self.link.refresh_from_db()
        self.assertFalse(self.link.is_removed)

    def test_nonexistent_song_id_does_not_raise(self):
        # 存在しないIDを指定してもエラーにならないこと
        call_command("delete", "999999")


YOUTUBE_INFO = {"view": 50, "like": 5, "upload_time": None}
YOUTUBE_API_ERROR_MESSAGE = "YouTube Data APIの呼び出しに失敗しました"


def batch_api(default, overrides=None, video_errors=None):
    """get_youtube_api_batchのモックのside_effectを作る。動画IDごとにdefaultかoverridesの値を返す。
    overridesは{動画ID: 情報かエラー}で、エラーの動画を含む呼び出しはそのエラーを送出する。
    video_errorsは{動画ID: YoutubeApiError}で、その動画だけ情報の解析に失敗した扱いにする"""
    overrides = overrides or {}
    video_errors = video_errors or {}

    def api(video_ids):
        for video_id in video_ids:
            if isinstance(overrides.get(video_id), Exception):
                raise overrides[video_id]
        video_infos = {
            video_id: overrides.get(video_id, default) for video_id in video_ids if video_id not in video_errors
        }
        return video_infos, {video_id: video_errors[video_id] for video_id in video_ids if video_id in video_errors}

    return api


class YoutubeCommandTest(TestCase):
    """youtube コマンドのテスト"""

    def setUp(self):
        # 全件処理は偶数日にidが偶数の曲のみを対象にする（#1319）ため、日付を偶数日に固定し、song1・song2のidを偶数にする
        patcher = patch("subekashi.management.commands.youtube.timezone")
        self.mock_timezone = patcher.start()
        self.addCleanup(patcher.stop)
        self.set_today(2)

        self.song1 = Song.objects.create(id=2, title="YouTube曲1")
        self.link1 = SongLink.objects.create(url="https://youtu.be/aaaaaaaaaaa")
        self.link1.songs.add(self.song1)

        self.song2 = Song.objects.create(id=4, title="YouTube曲2")
        self.link2 = SongLink.objects.create(url="https://youtu.be/bbbbbbbbbbb")
        self.link2.songs.add(self.song2)

        self.song_without_link = Song.objects.create(title="リンク無し曲")

    def set_today(self, day):
        self.mock_timezone.localtime.return_value = timezone_aware(2026, 1, day)

    def create_song_with_video(self, song_id, video_id):
        song = Song.objects.create(id=song_id, title=f"YouTube曲{song_id}")
        link = SongLink.objects.create(url=f"https://youtu.be/{video_id}")
        link.songs.add(song)
        return song

    def create_odd_id_song(self):
        return self.create_song_with_video(3, "ccccccccccc")

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_id_option_updates_only_that_song(self, mock_api, mock_sleep):
        mock_api.side_effect = batch_api({"view": 100, "like": 10, "upload_time": None})
        call_command("youtube", id=self.song1.id)

        self.song1.refresh_from_db()
        self.song2.refresh_from_db()
        self.assertEqual(self.song1.view, 100)
        self.assertEqual(self.song2.view, None)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_without_id_updates_all_songs_with_links(self, mock_api, mock_sleep):
        mock_api.side_effect = batch_api(YOUTUBE_INFO)
        call_command("youtube")

        self.song1.refresh_from_db()
        self.song2.refresh_from_db()
        self.assertEqual(self.song1.view, 50)
        self.assertEqual(self.song2.view, 50)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_without_id_updates_only_even_id_songs_on_even_day(self, mock_api, mock_sleep):
        # クォータ枯渇対策として、偶数日はidが偶数の曲のみを更新する（#1319）
        odd_id_song = self.create_odd_id_song()
        mock_api.side_effect = batch_api(YOUTUBE_INFO)
        self.set_today(2)
        call_command("youtube")

        self.song1.refresh_from_db()
        self.song2.refresh_from_db()
        odd_id_song.refresh_from_db()
        self.assertEqual(self.song1.view, 50)
        self.assertEqual(self.song2.view, 50)
        self.assertIsNone(odd_id_song.view)
        self.assertEqual(mock_api.call_count, 1)
        self.assertEqual(mock_api.call_args.args[0], ["aaaaaaaaaaa", "bbbbbbbbbbb"])

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_without_id_updates_only_odd_id_songs_on_odd_day(self, mock_api, mock_sleep):
        # クォータ枯渇対策として、奇数日はidが奇数の曲のみを更新する（#1319）
        odd_id_song = self.create_odd_id_song()
        mock_api.side_effect = batch_api(YOUTUBE_INFO)
        self.set_today(3)
        call_command("youtube")

        self.song1.refresh_from_db()
        self.song2.refresh_from_db()
        odd_id_song.refresh_from_db()
        self.assertIsNone(self.song1.view)
        self.assertIsNone(self.song2.view)
        self.assertEqual(odd_id_song.view, 50)
        self.assertEqual(mock_api.call_count, 1)
        self.assertEqual(mock_api.call_args.args[0], ["ccccccccccc"])

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_day_split_uses_japan_time(self, mock_api, mock_sleep):
        # 本番サーバーのOSはUTCのため、偶数日・奇数日はUTCではなく日本時間（TIME_ZONE）で判定する（#1319）
        # UTCでは1月1日（奇数日）だが、日本時間では1月2日（偶数日）
        odd_id_song = self.create_odd_id_song()
        mock_api.side_effect = batch_api(YOUTUBE_INFO)
        self.mock_timezone.now.return_value = datetime(2026, 1, 1, 16, 0, tzinfo=dt_timezone.utc)
        self.mock_timezone.localtime.side_effect = timezone.localtime
        call_command("youtube")

        self.song1.refresh_from_db()
        odd_id_song.refresh_from_db()
        self.assertEqual(self.song1.view, 50)
        self.assertIsNone(odd_id_song.view)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_id_option_ignores_day_split(self, mock_api, mock_sleep):
        # -id を指定したときは、偶数日・奇数日に関係なくそのidの曲を更新する（#1319）
        odd_id_song = self.create_odd_id_song()
        mock_api.side_effect = batch_api(YOUTUBE_INFO)
        self.set_today(2)
        call_command("youtube", id=odd_id_song.id)

        odd_id_song.refresh_from_db()
        self.assertEqual(odd_id_song.view, 50)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_song_without_links_is_skipped(self, mock_api, mock_sleep):
        mock_api.side_effect = batch_api(YOUTUBE_INFO)
        call_command("youtube")

        self.song_without_link.refresh_from_db()
        self.assertIsNone(self.song_without_link.view)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_videos_of_multiple_songs_are_fetched_in_one_call(self, mock_api, mock_sleep):
        # 複数の曲の動画をまとめて1回の呼び出しで取得し、クォータの消費を減らす（#1321）
        mock_api.side_effect = batch_api(YOUTUBE_INFO)
        call_command("youtube")

        self.assertEqual(mock_api.call_count, 1)
        self.assertEqual(mock_api.call_args.args[0], ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.assertEqual(mock_sleep.call_count, 1)

    @patch("subekashi.management.commands.youtube.YOUTUBE_API_MAX_IDS", 2)
    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_videos_are_split_by_max_ids(self, mock_api, mock_sleep):
        # 1回の呼び出しで取得できる動画の数（YOUTUBE_API_MAX_IDS）を超える分は、次の呼び出しで取得する（#1321）
        self.create_song_with_video(6, "ddddddddddd")
        mock_api.side_effect = batch_api(YOUTUBE_INFO)
        call_command("youtube")

        self.assertEqual([call.args[0] for call in mock_api.call_args_list], [["aaaaaaaaaaa", "bbbbbbbbbbb"], ["ddddddddddd"]])
        self.assertEqual(mock_sleep.call_count, 2)
        self.assertEqual(Song.objects.filter(view=50).count(), 3)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_video_shared_by_songs_is_fetched_once(self, mock_api, mock_sleep):
        # 複数の曲に紐づく動画は1回だけ取得し、どの曲の総和にも含める（#1321）
        self.link1.songs.add(self.song2)
        mock_api.side_effect = batch_api(YOUTUBE_INFO)
        call_command("youtube")

        self.assertEqual(mock_api.call_args.args[0], ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.song1.refresh_from_db()
        self.song2.refresh_from_db()
        self.assertEqual(self.song1.view, 50)
        self.assertEqual(self.song2.view, 100)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_id_option_fetches_all_videos_of_song_in_one_call(self, mock_api, mock_sleep):
        self.link2.songs.add(self.song1)
        mock_api.side_effect = batch_api(YOUTUBE_INFO)
        call_command("youtube", id=self.song1.id)

        self.assertEqual(mock_api.call_count, 1)
        self.assertEqual(mock_api.call_args.args[0], ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.song1.refresh_from_db()
        self.assertEqual(self.song1.view, 100)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_song_without_youtube_url_does_not_call_api(self, mock_api, mock_sleep):
        # 取得する動画が無いときは、APIを呼び出さない（クォータを消費しない）（#1321）
        niconico_link = SongLink.objects.create(url="https://nicovideo.jp/watch/sm1321")
        niconico_link.songs.add(self.song_without_link)
        call_command("youtube", id=self.song_without_link.id)

        mock_api.assert_not_called()
        self.song_without_link.refresh_from_db()
        self.assertIsNone(self.song_without_link.view)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_all_videos_unavailable_marks_song_deleted(self, mock_api, mock_sleep):
        # 動画が削除されている場合、get_youtube_api_batchはその動画の情報を{}にする
        # 再生回数・高評価数・アップロード日時は前回の値を引き継ぐ（#1136）
        upload_time = timezone_aware(2024, 1, 1)
        self.song1.view = 100
        self.song1.like = 10
        self.song1.upload_time = upload_time
        self.song1.save()
        mock_api.side_effect = batch_api({})
        call_command("youtube", id=self.song1.id)

        self.song1.refresh_from_db()
        self.assertTrue(self.song1.is_deleted)
        self.assertEqual(self.song1.view, 100)
        self.assertEqual(self.song1.like, 10)
        self.assertEqual(self.song1.upload_time, upload_time)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_unavailable_youtube_with_other_url_does_not_mark_deleted(self, mock_api, mock_sleep):
        # YouTube以外のURLは公開状況を確認できないため、YouTubeが削除済みでも削除済みにしない（#1136）
        upload_time = timezone_aware(2024, 1, 1)
        self.song1.view = 100
        self.song1.like = 10
        self.song1.upload_time = upload_time
        self.song1.save()
        niconico_link = SongLink.objects.create(url="https://nicovideo.jp/watch/sm1136")
        niconico_link.songs.add(self.song1)
        mock_api.side_effect = batch_api({})
        call_command("youtube", id=self.song1.id)

        self.song1.refresh_from_db()
        self.assertFalse(self.song1.is_deleted)
        self.assertEqual(self.song1.view, 100)
        self.assertEqual(self.song1.like, 10)
        self.assertEqual(self.song1.upload_time, upload_time)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_unavailable_youtube_with_other_url_keeps_manual_deleted(self, mock_api, mock_sleep):
        # YouTube以外のURLも含めて手動で削除済みにされた曲は削除済みのまま維持する（#1136）
        self.song1.is_deleted = True
        self.song1.save()
        soundcloud_link = SongLink.objects.create(url="https://soundcloud.com/subekashi/1136")
        soundcloud_link.songs.add(self.song1)
        mock_api.side_effect = batch_api({})
        call_command("youtube", id=self.song1.id)

        self.song1.refresh_from_db()
        self.assertTrue(self.song1.is_deleted)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_one_available_youtube_among_multiple_does_not_mark_deleted(self, mock_api, mock_sleep):
        # 複数のYouTube動画のうち1つでも公開されていれば削除済みにしない
        self.link2.songs.add(self.song1)
        mock_api.side_effect = batch_api({}, {"bbbbbbbbbbb": {"view": 30, "like": 3, "upload_time": None}})
        call_command("youtube", id=self.song1.id)

        self.song1.refresh_from_db()
        self.assertFalse(self.song1.is_deleted)
        self.assertEqual(self.song1.view, 30)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_available_youtube_with_other_url_does_not_mark_deleted(self, mock_api, mock_sleep):
        niconico_link = SongLink.objects.create(url="https://nicovideo.jp/watch/sm1136")
        niconico_link.songs.add(self.song1)
        mock_api.side_effect = batch_api({"view": 40, "like": 4, "upload_time": None})
        call_command("youtube", id=self.song1.id)

        self.song1.refresh_from_db()
        self.assertFalse(self.song1.is_deleted)
        self.assertEqual(self.song1.view, 40)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_available_youtube_unmarks_manual_deleted_with_other_url(self, mock_api, mock_sleep):
        # 削除済みを維持するのはYouTubeが全て取得不可の場合のみで、取得できれば未削除に戻す（#1136）
        self.song1.is_deleted = True
        self.song1.save()
        niconico_link = SongLink.objects.create(url="https://nicovideo.jp/watch/sm1136")
        niconico_link.songs.add(self.song1)
        mock_api.side_effect = batch_api({"view": 40, "like": 4, "upload_time": None})
        call_command("youtube", id=self.song1.id)

        self.song1.refresh_from_db()
        self.assertFalse(self.song1.is_deleted)

    def set_previous_values(self, song):
        upload_time = timezone_aware(2024, 1, 1)
        song.view = 100
        song.like = 10
        song.upload_time = upload_time
        song.save()
        return upload_time

    def assert_not_updated(self, song, upload_time):
        song.refresh_from_db()
        self.assertFalse(song.is_deleted)
        self.assertEqual(song.view, 100)
        self.assertEqual(song.like, 10)
        self.assertEqual(song.upload_time, upload_time)

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_api_error_does_not_mark_deleted(self, mock_api, mock_sleep):
        # 通信エラーなどの一時的な失敗は、動画の削除と区別して削除済みにしない（#1146）
        upload_time = self.set_previous_values(self.song1)
        mock_api.side_effect = YoutubeApiError(YOUTUBE_API_ERROR_MESSAGE)
        call_command("youtube", id=self.song1.id, stderr=StringIO())

        self.assert_not_updated(self.song1, upload_time)

    @patch("subekashi.management.commands.youtube.YOUTUBE_API_MAX_IDS", 1)
    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_api_error_on_one_of_multiple_videos_does_not_update_song(self, mock_api, mock_sleep):
        # 1本でも取得に失敗すると再生回数などの総和が不正確になるため、曲を更新しない（#1146）
        upload_time = self.set_previous_values(self.song1)
        self.link2.songs.add(self.song1)
        mock_api.side_effect = batch_api(
            {"view": 30, "like": 3, "upload_time": timezone_aware(2025, 1, 1)},
            {"bbbbbbbbbbb": YoutubeApiError(YOUTUBE_API_ERROR_MESSAGE)},
        )
        call_command("youtube", id=self.song1.id, stderr=StringIO())

        self.assertEqual(mock_api.call_count, 2)
        self.assert_not_updated(self.song1, upload_time)

    @patch("subekashi.management.commands.youtube.YOUTUBE_API_MAX_IDS", 1)
    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_api_error_with_deleted_video_does_not_mark_deleted(self, mock_api, mock_sleep):
        # 取得に失敗した動画が公開されている可能性があるため、他の動画が削除済みでも削除済みにしない（#1146）
        upload_time = self.set_previous_values(self.song1)
        self.link2.songs.add(self.song1)
        mock_api.side_effect = batch_api({}, {"bbbbbbbbbbb": YoutubeApiError(YOUTUBE_API_ERROR_MESSAGE)})
        call_command("youtube", id=self.song1.id, stderr=StringIO())

        self.assert_not_updated(self.song1, upload_time)

    @patch("subekashi.management.commands.youtube.YOUTUBE_API_MAX_IDS", 1)
    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_api_error_skips_only_songs_in_failed_call(self, mock_api, mock_sleep):
        # 一時的な失敗では処理を打ち切らず、失敗した呼び出しに含まれない曲は更新する（#1146）
        upload_time = self.set_previous_values(self.song1)
        mock_api.side_effect = batch_api(YOUTUBE_INFO, {"aaaaaaaaaaa": YoutubeApiError(YOUTUBE_API_ERROR_MESSAGE)})
        stderr = StringIO()
        call_command("youtube", stderr=stderr)

        self.assertEqual(mock_api.call_count, 2)
        self.assert_not_updated(self.song1, upload_time)
        self.song2.refresh_from_db()
        self.assertEqual(self.song2.view, 50)
        self.assertIn(f"song_id：{self.song1.id}", stderr.getvalue())
        self.assertNotIn(f"song_id：{self.song2.id}", stderr.getvalue())

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_api_error_skips_all_songs_in_failed_call(self, mock_api, mock_sleep):
        # 1回の呼び出しにまとめた動画は、呼び出しが失敗すると全て取得できない。失敗した曲のIDを全て出力する（#1321）
        upload_time1 = self.set_previous_values(self.song1)
        upload_time2 = self.set_previous_values(self.song2)
        mock_api.side_effect = YoutubeApiError(YOUTUBE_API_ERROR_MESSAGE)
        stderr = StringIO()
        call_command("youtube", stderr=stderr)

        self.assertEqual(mock_api.call_count, 1)
        self.assert_not_updated(self.song1, upload_time1)
        self.assert_not_updated(self.song2, upload_time2)
        self.assertIn(f"song_id：{self.song1.id}", stderr.getvalue())
        self.assertIn(f"song_id：{self.song2.id}", stderr.getvalue())

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_unparsable_video_skips_only_songs_with_that_video(self, mock_api, mock_sleep):
        # 特定の動画の情報が解析できなくても、同じ呼び出しにまとめた他の動画の曲は更新する。
        # 呼び出し全体を失敗にすると、毎日同じ動画が同じ呼び出しに入り、他の曲も更新され続けなくなる（#1321）
        upload_time = self.set_previous_values(self.song1)
        mock_api.side_effect = batch_api(
            YOUTUBE_INFO, video_errors={"aaaaaaaaaaa": YoutubeApiError("YouTube Data APIのレスポンスを解析できませんでした")},
        )
        stderr = StringIO()
        call_command("youtube", stderr=stderr)

        self.assertEqual(mock_api.call_count, 1)
        self.assertEqual(mock_api.call_args.args[0], ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.assert_not_updated(self.song1, upload_time)
        self.song2.refresh_from_db()
        self.assertEqual(self.song2.view, 50)
        self.assertIn(f"song_id：{self.song1.id}", stderr.getvalue())
        self.assertNotIn(f"song_id：{self.song2.id}", stderr.getvalue())

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_unparsable_video_among_multiple_does_not_update_song(self, mock_api, mock_sleep):
        # 解析できない動画が1本でもある曲は、再生回数などの総和が不正確になるため更新しない。他の動画が削除済みでも削除済みにしない
        upload_time = self.set_previous_values(self.song1)
        self.link2.songs.add(self.song1)
        mock_api.side_effect = batch_api(
            {}, video_errors={"bbbbbbbbbbb": YoutubeApiError("YouTube Data APIのレスポンスを解析できませんでした")},
        )
        call_command("youtube", id=self.song1.id, stderr=StringIO())

        self.assert_not_updated(self.song1, upload_time)

    @patch("subekashi.lib.youtube.YOUTUBE_API_KEY", "dummy-key")
    @patch("subekashi.lib.youtube.build")
    @patch("subekashi.management.commands.youtube.sleep")
    def test_unparsable_item_in_api_response_skips_only_that_song(self, mock_sleep, mock_build):
        # get_youtube_api_batchをモックせず、APIのレスポンスの1件が解析できなくても他の曲を更新する（#1321）
        upload_time = self.set_previous_values(self.song1)
        snippet = {"title": "テスト動画", "channelTitle": "テストチャンネル", "publishedAt": "2024-01-01T00:00:00Z"}
        broken_item = {"id": "aaaaaaaaaaa", "snippet": snippet}
        item = {"id": "bbbbbbbbbbb", "snippet": snippet, "statistics": {"viewCount": "1000", "likeCount": "100"}}
        execute = mock_build.return_value.videos.return_value.list.return_value.execute
        execute.return_value = {"items": [broken_item, item]}
        stderr = StringIO()
        call_command("youtube", stderr=stderr)

        self.assertEqual(execute.call_count, 1)
        self.assert_not_updated(self.song1, upload_time)
        self.song2.refresh_from_db()
        self.assertEqual(self.song2.view, 1000)
        self.assertIn(f"song_id：{self.song1.id}", stderr.getvalue())
        self.assertIn("KeyError", stderr.getvalue())

    @patch("subekashi.management.commands.youtube.send_discord")
    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_quota_exceeded_stops_processing_and_notifies_discord(self, mock_api, mock_sleep, mock_send_discord):
        # クォータ超過は以降の呼び出しも全て失敗するため、残りの動画の取得を打ち切りDiscordに通知する（#1146）
        upload_time1 = self.set_previous_values(self.song1)
        upload_time2 = self.set_previous_values(self.song2)
        mock_api.side_effect = YoutubeApiUnavailableError("YouTube Data APIのクォータを超過しました")
        stderr = StringIO()
        call_command("youtube", stderr=stderr)

        self.assertEqual(mock_api.call_count, 1)
        self.assert_not_updated(self.song1, upload_time1)
        self.assert_not_updated(self.song2, upload_time2)
        mock_send_discord.assert_called_once()
        self.assertIn("クォータを超過しました", mock_send_discord.call_args.args[1])
        self.assertIn("クォータを超過しました", stderr.getvalue())

    @patch("subekashi.management.commands.youtube.YOUTUBE_API_MAX_IDS", 1)
    @patch("subekashi.management.commands.youtube.send_discord")
    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_quota_exceeded_updates_only_songs_fetched_before(self, mock_api, mock_sleep, mock_send_discord):
        # 途中の呼び出しでクォータを超過しても、それまでに全ての動画を取得できた曲は更新する（#1321）
        upload_time2 = self.set_previous_values(self.song2)
        mock_api.side_effect = batch_api(
            YOUTUBE_INFO, {"bbbbbbbbbbb": YoutubeApiUnavailableError("YouTube Data APIのクォータを超過しました")},
        )
        call_command("youtube", stderr=StringIO())

        self.assertEqual(mock_api.call_count, 2)
        self.song1.refresh_from_db()
        self.assertEqual(self.song1.view, 50)
        self.assert_not_updated(self.song2, upload_time2)
        mock_send_discord.assert_called_once()
        self.assertIn("1件を取得済み", mock_send_discord.call_args.args[1])

    @patch("subekashi.management.commands.youtube.YOUTUBE_API_MAX_IDS", 1)
    @patch("subekashi.management.commands.youtube.send_discord")
    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_quota_exceeded_on_second_video_does_not_update_song(self, mock_api, mock_sleep, mock_send_discord):
        # 途中の動画でクォータを超過した場合は、取得済みの動画の値だけで曲を更新しない（#1146）
        upload_time = self.set_previous_values(self.song1)
        self.link2.songs.add(self.song1)
        mock_api.side_effect = batch_api(
            {"view": 30, "like": 3, "upload_time": None},
            {"bbbbbbbbbbb": YoutubeApiUnavailableError("YouTube Data APIのクォータを超過しました")},
        )
        call_command("youtube", id=self.song1.id, stderr=StringIO())

        self.assert_not_updated(self.song1, upload_time)
        mock_send_discord.assert_called_once()

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_nonexistent_id_raises_command_error(self, mock_api, mock_sleep):
        with self.assertRaises(CommandError):
            call_command("youtube", id=999999)
        mock_api.assert_not_called()

    @patch("subekashi.management.commands.youtube.sleep")
    @patch("subekashi.management.commands.youtube.get_youtube_api_batch")
    def test_song_deleted_during_processing_is_skipped(self, mock_api, mock_sleep):
        # 全件処理は時間がかかるため、動画の取得中に削除された曲があっても残りの処理を続ける
        def get_youtube_api_batch(video_ids):
            Song.objects.filter(pk=self.song2.pk).delete()
            return {video_id: YOUTUBE_INFO for video_id in video_ids}, {}

        mock_api.side_effect = get_youtube_api_batch
        call_command("youtube")

        self.assertEqual(mock_api.call_count, 1)
        self.assertEqual(Song.objects.filter(view=50).count(), 1)
        self.song1.refresh_from_db()
        self.assertEqual(self.song1.view, 50)


SQLITE_DB_SETTINGS = {
    "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": "/tmp/db.sqlite3"},
}
MYSQL_DB_SETTINGS = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": "testdb",
        "USER": "testuser",
        "PASSWORD": "testpass",
        "HOST": "testhost",
        "PORT": "3307",
    },
}


class BackupCommandTest(TestCase):
    """backup コマンドのテスト（バックアップ先をGoogle Driveに変更、#1050。
    MySQL移行対応でmysqldump方式を追加、#1086）

    DATABASESはUSE_MYSQL設定によって実行環境ごとに変わるため、テストごとに
    SQLITE_DB_SETTINGS/MYSQL_DB_SETTINGSへ明示的に差し替えて分岐を検証する。
    """

    def _run(self, *extra_args):
        out = StringIO()
        err = StringIO()
        call_command("backup", *extra_args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    @staticmethod
    def _create_dummy_file(src, dst):
        """shutil.copy2()のside_effectとして使う。実装がコピー後にos.chmod(dst, ...)を
        呼ぶため、モックで済ませず実際にファイルを作成しておく必要がある"""
        with open(dst, "wb") as f:
            f.write(b"dummy")

    def _capture_cnf_and_return(self, captured, returncode=0, stderr=b""):
        """subprocess.run()のside_effectとして使う。--defaults-extra-fileで指定された
        一時オプションファイルは_dump_mysql()のfinallyで削除されるため、削除される前に
        中身・パーミッション・コマンド全体をcapturedに保存しておく"""
        def side_effect(command, **kwargs):
            cnf_arg = next(a for a in command if a.startswith("--defaults-extra-file="))
            cnf_path = cnf_arg.split("=", 1)[1]
            with open(cnf_path) as f:
                captured["cnf_content"] = f.read()
            captured["cnf_mode"] = stat.S_IMODE(os.stat(cnf_path).st_mode)
            captured["cnf_path"] = cnf_path
            captured["command"] = command
            return MagicMock(returncode=returncode, stderr=stderr)
        return side_effect

    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.timezone")
    def test_skips_when_not_scheduled_hour(self, mock_timezone, mock_upload, mock_delete):
        # 6時間おき（0, 6, 12, 18時）以外は何もしない
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 1)

        self._run()

        mock_upload.assert_not_called()
        mock_delete.assert_not_called()

    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_ID", "")
    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.timezone")
    def test_skips_when_drive_credentials_missing(self, mock_timezone, mock_upload, mock_delete):
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 0)

        _, err = self._run()

        self.assertIn("Google Driveの認証情報が設定されていません", err)
        mock_upload.assert_not_called()
        mock_delete.assert_not_called()

    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_FOLDER_ID", "folder-id")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_REFRESH_TOKEN", "refresh-token")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_SECRET", "client-secret")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_ID", "client-id")
    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.os.chmod")
    @patch("subekashi.management.commands.backup.shutil.copy2")
    @patch("subekashi.management.commands.backup.DATABASES", SQLITE_DB_SETTINGS)
    @patch("subekashi.management.commands.backup.timezone")
    def test_sqlite_uploads_to_drive_and_prunes_old_backups_on_scheduled_hour(
        self, mock_timezone, mock_copy2, mock_chmod, mock_upload, mock_delete, *_
    ):
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 6)
        mock_copy2.side_effect = self._create_dummy_file

        self._run()

        mock_copy2.assert_called_once_with("/tmp/db.sqlite3", mock_copy2.call_args.args[1])
        mock_upload.assert_called_once()
        self.assertEqual(mock_upload.call_args.args[1], "2026-01-01-06.sqlite3")
        self.assertEqual(mock_upload.call_args.kwargs["mimetype"], "application/x-sqlite3")
        mock_delete.assert_called_once_with(50)
        # コードレビュー指摘対応: DBダンプという機密性の高いファイルのため、
        # tempfile.TemporaryDirectory()のumask依存のパーミッションに任せず明示的に絞る。
        # コマンド完了後（tempfile.TemporaryDirectory()の終了時）に一時ファイル自体は
        # 削除されるため、os.statではなくos.chmodの呼び出し引数を直接検証する
        backup_path = mock_copy2.call_args.args[1]
        mock_chmod.assert_called_once_with(backup_path, stat.S_IRUSR | stat.S_IWUSR)

    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_FOLDER_ID", "folder-id")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_REFRESH_TOKEN", "refresh-token")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_SECRET", "client-secret")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_ID", "client-id")
    @patch("subekashi.management.commands.backup.send_discord")
    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.shutil.copy2")
    @patch("subekashi.management.commands.backup.DATABASES", SQLITE_DB_SETTINGS)
    @patch("subekashi.management.commands.backup.timezone")
    def test_reports_error_and_skips_pruning_when_upload_fails(
        self, mock_timezone, mock_copy2, mock_upload, mock_delete, mock_send_discord, *_
    ):
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 12)
        mock_copy2.side_effect = self._create_dummy_file
        mock_upload.side_effect = Exception("アップロード失敗")

        _, err = self._run()

        self.assertIn("Google Driveへのバックアップ中にエラーが発生しました", err)
        mock_delete.assert_not_called()
        mock_send_discord.assert_called_once()

    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_FOLDER_ID", "folder-id")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_REFRESH_TOKEN", "refresh-token")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_SECRET", "client-secret")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_ID", "client-id")
    @patch("subekashi.management.commands.backup.send_discord")
    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.shutil.copy2")
    @patch("subekashi.management.commands.backup.DATABASES", SQLITE_DB_SETTINGS)
    @patch("subekashi.management.commands.backup.timezone")
    def test_reports_cleanup_error_separately_when_upload_succeeds_but_pruning_fails(
        self, mock_timezone, mock_copy2, mock_upload, mock_delete, mock_send_discord, *_
    ):
        # アップロード自体は成功しているので、削除失敗と混同しないメッセージになること
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 18)
        mock_copy2.side_effect = self._create_dummy_file
        mock_delete.side_effect = Exception("削除失敗")

        _, err = self._run()

        mock_upload.assert_called_once()
        self.assertIn("Google Driveの古いバックアップの削除中にエラーが発生しました", err)
        self.assertNotIn("Google Driveへのバックアップ中にエラーが発生しました", err)
        mock_send_discord.assert_called_once()

    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_FOLDER_ID", "folder-id")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_REFRESH_TOKEN", "refresh-token")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_SECRET", "client-secret")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_ID", "client-id")
    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.subprocess.run")
    @patch("subekashi.management.commands.backup.DATABASES", MYSQL_DB_SETTINGS)
    @patch("subekashi.management.commands.backup.timezone")
    def test_mysql_uploads_to_drive_and_prunes_old_backups_on_scheduled_hour(
        self, mock_timezone, mock_run, mock_upload, mock_delete, *_
    ):
        # #1086: USE_MYSQL=True環境ではshutil.copy2ではなくmysqldumpでダンプを取得する
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 6)
        captured = {}
        mock_run.side_effect = self._capture_cnf_and_return(captured)

        self._run()

        mock_run.assert_called_once()
        command = captured["command"]
        self.assertEqual(command[0], "mysqldump")
        self.assertTrue(command[1].startswith("--defaults-extra-file="))
        self.assertEqual(
            command[2:],
            [
                "--no-tablespaces", "--single-transaction", "--default-character-set=utf8mb4",
                "--routines", "--events", "--triggers",
                "testdb",
            ],
        )
        # コードレビュー指摘対応: MySQL_PWD環境変数はps等で露出しうるため、
        # 認証情報はコマンドライン引数にも環境変数にも含めず、
        # --defaults-extra-fileで指定した一時オプションファイル経由で渡す
        self.assertNotIn("testpass", command)
        self.assertNotIn("testhost", command)
        self.assertNotIn("testuser", command)
        self.assertNotIn("env", mock_run.call_args.kwargs)
        self.assertIn('user="testuser"', captured["cnf_content"])
        self.assertIn('password="testpass"', captured["cnf_content"])
        self.assertIn('host="testhost"', captured["cnf_content"])
        self.assertIn("port=3307", captured["cnf_content"])
        if os.name != "nt":
            # Windowsのos.chmod()は完全なUnixパーミッションを表現できないため、
            # 本番相当のLinux環境でのみ0600ちょうどであることを厳密に検証する
            self.assertEqual(captured["cnf_mode"], 0o600)
        # 一時オプションファイルは処理完了後に削除される
        self.assertFalse(os.path.exists(captured["cnf_path"]))

        # stderrを捕捉し、失敗時にDiscord通知へ含められるようにする
        self.assertEqual(mock_run.call_args.kwargs["stderr"], subprocess.PIPE)
        # ハング対策のタイムアウトが設定されている
        self.assertEqual(mock_run.call_args.kwargs["timeout"], Command.MYSQLDUMP_TIMEOUT_SECONDS)

        mock_upload.assert_called_once()
        self.assertEqual(mock_upload.call_args.args[1], "2026-01-01-06.sql")
        self.assertEqual(mock_upload.call_args.kwargs["mimetype"], "text/plain")
        mock_delete.assert_called_once_with(50)

    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_FOLDER_ID", "folder-id")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_REFRESH_TOKEN", "refresh-token")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_SECRET", "client-secret")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_ID", "client-id")
    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.subprocess.run")
    @patch("subekashi.management.commands.backup.DATABASES", {
        "default": {**MYSQL_DB_SETTINGS["default"], "PORT": ""},
    })
    @patch("subekashi.management.commands.backup.timezone")
    def test_mysql_omits_port_flag_when_port_not_configured(
        self, mock_timezone, mock_run, mock_upload, mock_delete, *_
    ):
        # config/settings.pyはMYSQL_PORT未設定時、DATABASESに'PORT'キー自体を含めない
        # （空文字ではなくキー無し）ため、その場合を再現して検証する
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 6)
        captured = {}
        mock_run.side_effect = self._capture_cnf_and_return(captured)

        self._run()

        # ポートはコマンドライン引数ではなく--defaults-extra-fileのport=として渡すため、
        # 未設定時はcnfファイルにport=行自体が含まれない
        self.assertNotIn("port=", captured["cnf_content"])

    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_FOLDER_ID", "folder-id")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_REFRESH_TOKEN", "refresh-token")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_SECRET", "client-secret")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_ID", "client-id")
    @patch("subekashi.management.commands.backup.send_discord")
    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.subprocess.run")
    @patch("subekashi.management.commands.backup.DATABASES", MYSQL_DB_SETTINGS)
    @patch("subekashi.management.commands.backup.timezone")
    def test_mysql_reports_error_when_mysqldump_command_not_found(
        self, mock_timezone, mock_run, mock_upload, mock_delete, mock_send_discord, *_
    ):
        # mysqldumpコマンド自体が無い場合（PATH未設定等）も
        # 既存の「Google Driveへのバックアップ中にエラーが発生しました」に集約される
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 12)
        mock_run.side_effect = FileNotFoundError("mysqldump not found")

        _, err = self._run()

        self.assertIn("Google Driveへのバックアップ中にエラーが発生しました", err)
        mock_upload.assert_not_called()
        mock_delete.assert_not_called()
        mock_send_discord.assert_called_once()
        # subprocess.run自体が例外を送出するケースでも、一時オプションファイルは
        # finallyブロックで確実に削除される
        command = mock_run.call_args.args[0]
        cnf_path = next(a for a in command if a.startswith("--defaults-extra-file=")).split("=", 1)[1]
        self.assertFalse(os.path.exists(cnf_path))

    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_FOLDER_ID", "folder-id")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_REFRESH_TOKEN", "refresh-token")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_SECRET", "client-secret")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_ID", "client-id")
    @patch("subekashi.management.commands.backup.send_discord")
    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.subprocess.run")
    @patch("subekashi.management.commands.backup.DATABASES", MYSQL_DB_SETTINGS)
    @patch("subekashi.management.commands.backup.timezone")
    def test_mysql_logs_stderr_but_keeps_it_out_of_discord_notification(
        self, mock_timezone, mock_run, mock_upload, mock_delete, mock_send_discord, *_
    ):
        # コードレビュー指摘対応: mysqldumpのstderrにはホスト名・ユーザー名等の
        # 接続情報が含まれ得る。ERROR_DISCORD_URLは公開チャンネルのため、詳細は
        # サーバーの標準エラー出力（ログ）にのみ残し、Discord通知には一般化した
        # メッセージのみを送る（exit codeがエラー終了コードを返した場合の検証）
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 12)
        mock_run.return_value = MagicMock(
            returncode=1, stderr=b"mysqldump: Access denied for user 'testuser'@'testhost'"
        )

        _, err = self._run()

        # サーバー側の標準エラー出力（ログ）には詳細情報を残す
        self.assertIn("Access denied for user", err)
        self.assertIn("Google Driveへのバックアップ中にエラーが発生しました", err)
        mock_upload.assert_not_called()
        mock_delete.assert_not_called()
        mock_send_discord.assert_called_once()
        # 公開チャンネル宛のDiscord通知には、ホスト名・ユーザー名等を含む
        # stderrの詳細を送らない
        self.assertNotIn("Access denied for user", mock_send_discord.call_args.args[1])
        self.assertNotIn("testuser", mock_send_discord.call_args.args[1])
        self.assertNotIn("testhost", mock_send_discord.call_args.args[1])

    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_FOLDER_ID", "folder-id")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_REFRESH_TOKEN", "refresh-token")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_SECRET", "client-secret")
    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_ID", "client-id")
    @patch("subekashi.management.commands.backup.send_discord")
    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.subprocess.run")
    @patch("subekashi.management.commands.backup.DATABASES", MYSQL_DB_SETTINGS)
    @patch("subekashi.management.commands.backup.timezone")
    def test_mysql_reports_error_when_mysqldump_times_out(
        self, mock_timezone, mock_run, mock_upload, mock_delete, mock_send_discord, *_
    ):
        # コードレビュー指摘対応: DBサイズの増加やネットワーク要因でmysqldumpがハングし、
        # バックアップジョブが無期限にブロックされることを防ぐタイムアウトの回帰確認。
        # TimeoutExpired.__str__()は渡したcmdをそのまま文字列化するが、認証情報を
        # --defaults-extra-fileの一時ファイル経由に変更したことで、コマンド自体には
        # そもそもホスト名・ユーザー名・パスワードが含まれなくなった（#1086フォローアップ）
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 12)

        def side_effect(command, **kwargs):
            raise subprocess.TimeoutExpired(cmd=command, timeout=Command.MYSQLDUMP_TIMEOUT_SECONDS)

        mock_run.side_effect = side_effect

        _, err = self._run()

        self.assertIn("Google Driveへのバックアップ中にエラーが発生しました", err)
        mock_upload.assert_not_called()
        mock_delete.assert_not_called()
        mock_send_discord.assert_called_once()
        # 公開チャンネル宛のDiscord通知には、ホスト名・ユーザー名・パスワードを
        # 含むコマンド全体を送らない（そもそもコマンドにこれらは含まれない）
        self.assertNotIn("testhost", mock_send_discord.call_args.args[1])
        self.assertNotIn("testuser", mock_send_discord.call_args.args[1])
        self.assertNotIn("testpass", mock_send_discord.call_args.args[1])

    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.timezone")
    def test_uses_jst_not_os_local_time_for_schedule_guard_and_file_name(
        self, mock_timezone, mock_upload, mock_delete
    ):
        # #1096: サーバーOSのタイムゾーン設定（本番はUTC）に依存するdatetime.now()ではなく、
        # timezone.localtime(timezone.now())でJSTに変換した時刻を使っていることの回帰確認
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 0)

        self._run()

        mock_timezone.localtime.assert_called_once_with(mock_timezone.now.return_value)

    @patch("subekashi.management.commands.backup.GOOGLE_DRIVE_CLIENT_ID", "")
    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.timezone")
    def test_now_option_ignores_schedule_guard_and_missing_drive_credentials(
        self, mock_timezone, mock_upload, mock_delete
    ):
        # --nowはスケジュールガード・Google Drive認証チェックの両方を無視する
        mock_timezone.localtime.return_value = timezone_aware_datetime(2026, 1, 1, 3)

        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = os.path.join(tmp_dir, "db.sqlite3")
            with open(db_path, "wb") as f:
                f.write(b"dummy-db")
            db_settings = {"default": {**SQLITE_DB_SETTINGS["default"], "NAME": db_path}}
            with patch("subekashi.management.commands.backup.BASE_DIR", tmp_dir), \
                    patch("subekashi.management.commands.backup.DATABASES", db_settings):
                _, err = self._run("--now")

            self.assertEqual(err, "")
            self.assertTrue(os.path.exists(os.path.join(tmp_dir, "subekashi_latest.sqlite3")))

        mock_upload.assert_not_called()
        mock_delete.assert_not_called()

    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    def test_now_option_dumps_sqlite_to_fixed_path_without_uploading(self, mock_upload, mock_delete):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = os.path.join(tmp_dir, "db.sqlite3")
            with open(db_path, "wb") as f:
                f.write(b"dummy-db")
            db_settings = {"default": {**SQLITE_DB_SETTINGS["default"], "NAME": db_path}}
            with patch("subekashi.management.commands.backup.BASE_DIR", tmp_dir), \
                    patch("subekashi.management.commands.backup.DATABASES", db_settings):
                out, _ = self._run("--now")

            backup_path = os.path.join(tmp_dir, "subekashi_latest.sqlite3")
            self.assertTrue(os.path.exists(backup_path))
            self.assertIn(backup_path, out)
            with open(backup_path, "rb") as f:
                self.assertEqual(f.read(), b"dummy-db")
            # 成功時は一時ファイルをos.replace()で差し替えるため残らない
            self.assertFalse(os.path.exists(f"{backup_path}.tmp"))
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(os.stat(backup_path).st_mode), 0o600)

        mock_upload.assert_not_called()
        mock_delete.assert_not_called()

    @patch("subekashi.management.commands.backup.delete_old_backups")
    @patch("subekashi.management.commands.backup.upload_backup")
    @patch("subekashi.management.commands.backup.subprocess.run")
    @patch("subekashi.management.commands.backup.DATABASES", MYSQL_DB_SETTINGS)
    def test_now_option_dumps_mysql_to_fixed_path_without_uploading(
        self, mock_run, mock_upload, mock_delete
    ):
        captured = {}
        mock_run.side_effect = self._capture_cnf_and_return(captured)

        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch("subekashi.management.commands.backup.BASE_DIR", tmp_dir):
                out, _ = self._run("--now")

            backup_path = os.path.join(tmp_dir, "subekashi_latest.sql")
            self.assertIn(backup_path, out)

        mock_run.assert_called_once()
        mock_upload.assert_not_called()
        mock_delete.assert_not_called()

    @patch("subekashi.management.commands.backup.send_discord")
    @patch("subekashi.management.commands.backup.subprocess.run")
    @patch("subekashi.management.commands.backup.DATABASES", MYSQL_DB_SETTINGS)
    def test_now_option_reports_error_without_discord_notification_on_dump_failure(
        self, mock_run, mock_send_discord
    ):
        # --nowはローカル開発者による手動実行を想定しており、公開のDiscordチャンネルへの
        # 通知は行わない
        mock_run.side_effect = FileNotFoundError("mysqldump not found")

        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch("subekashi.management.commands.backup.BASE_DIR", tmp_dir):
                _, err = self._run("--now")

        self.assertIn("ダンプの取得中にエラーが発生しました", err)
        mock_send_discord.assert_not_called()

    @patch("subekashi.management.commands.backup.subprocess.run")
    @patch("subekashi.management.commands.backup.DATABASES", MYSQL_DB_SETTINGS)
    def test_now_option_preserves_previous_dump_and_removes_tmp_file_on_failure(self, mock_run):
        # コードレビュー指摘対応: 固定パスへ直接書き込むと、失敗時に直前の正常なダンプが
        # 不完全な内容で上書きされてしまう。一時ファイル経由でos.replace()するため、
        # 失敗時は直前のダンプがそのまま残り、書きかけの一時ファイルも残らないことを確認する
        mock_run.side_effect = FileNotFoundError("mysqldump not found")

        with tempfile.TemporaryDirectory() as tmp_dir:
            backup_path = os.path.join(tmp_dir, "subekashi_latest.sql")
            with open(backup_path, "wb") as f:
                f.write(b"previous-dump")

            with patch("subekashi.management.commands.backup.BASE_DIR", tmp_dir):
                self._run("--now")

            with open(backup_path, "rb") as f:
                self.assertEqual(f.read(), b"previous-dump")
            self.assertFalse(os.path.exists(f"{backup_path}.tmp"))


class StatsCommandTest(TestCase):
    """stats コマンドのテスト（月次統計(Stats)の集計・保存、#334）

    #1118: オプション(--force/--year/--month)を廃止し、常に最古のSongの月〜
    今月までの全期間を再計算する（旧--forceの挙動が通常動作）。
    これにより、過去の年月に公開された動画を事後的に登録した場合（#1106）や
    過去月のview/likeが伸びた場合も、次回実行時に自動で反映される
    """

    def _run(self, *extra_args):
        out = StringIO()
        err = StringIO()
        call_command("stats", *extra_args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    @patch("subekashi.management.commands.stats.now_local")
    def test_recalculates_full_history(self, mock_now_local):
        mock_now_local.return_value = timezone_aware(2026, 3, 15)
        Song.objects.create(title="1月の曲", upload_time=timezone_aware(2026, 1, 15), view=10, is_subeana=True)
        Song.objects.create(title="3月の曲", upload_time=timezone_aware(2026, 3, 10), view=20, is_subeana=False)

        out, _ = self._run()

        # 曲の無い2月分も含め、最古のSongの月〜今月まで月ごとにall/subeana/xxの3件ずつ作成される
        months = sorted(set(Stats.objects.values_list("year", "month")))
        self.assertEqual(months, [(2026, 1), (2026, 2), (2026, 3)])
        self.assertEqual(Stats.objects.count(), 9)
        self.assertIn("月次統計を更新しました。", out)

        jan_all = Stats.objects.get(year=2026, month=1, songrange="all")
        self.assertEqual(jan_all.song_count, 1)
        self.assertEqual(jan_all.total_view, 10)

        # 各月はその月末までの累積値になる
        feb_all = Stats.objects.get(year=2026, month=2, songrange="all")
        self.assertEqual(feb_all.song_count, 1)

        mar_all = Stats.objects.get(year=2026, month=3, songrange="all")
        self.assertEqual(mar_all.song_count, 2)
        self.assertEqual(mar_all.total_view, 30)

    @patch("subekashi.management.commands.stats.now_local")
    def test_saves_imitated_author_count_cumulatively(self, mock_now_local):
        # 1度でも模倣されたことのある作者数（#1163）も他の指標と同様に各月の累積値として保存され、
        # 事前にマイグレーションで入れた値や古い実行結果ではなく、毎回再計算した値で上書きされる
        mock_now_local.return_value = timezone_aware(2026, 2, 15)
        author_jan = Author.objects.create(name="1月の作者")
        author_feb = Author.objects.create(name="2月の作者")
        song_jan = Song.objects.create(title="1月の曲", upload_time=timezone_aware(2026, 1, 15))
        song_jan.authors.add(author_jan)
        song_feb = Song.objects.create(title="2月の曲", upload_time=timezone_aware(2026, 2, 10))
        song_feb.authors.add(author_feb)
        Song.objects.create(title="模倣曲", upload_time=timezone_aware(2026, 2, 12)).imitates.add(song_jan, song_feb)
        Stats.objects.create(year=2026, month=1, songrange="all", total_imitated_authors=99)

        self._run()

        self.assertEqual(Stats.objects.get(year=2026, month=1, songrange="all").total_imitated_authors, 1)
        self.assertEqual(Stats.objects.get(year=2026, month=2, songrange="all").total_imitated_authors, 2)

    @patch("subekashi.management.commands.stats.now_local")
    def test_songrange_is_split_by_is_subeana(self, mock_now_local):
        mock_now_local.return_value = timezone_aware(2026, 3, 15)
        Song.objects.create(title="すべあな曲", upload_time=timezone_aware(2026, 3, 1), is_subeana=True)
        Song.objects.create(title="xx曲", upload_time=timezone_aware(2026, 3, 2), is_subeana=False)
        Song.objects.create(title="xx曲2", upload_time=timezone_aware(2026, 3, 3), is_subeana=False)

        self._run()

        self.assertEqual(Stats.objects.get(year=2026, month=3, songrange="all").song_count, 3)
        self.assertEqual(Stats.objects.get(year=2026, month=3, songrange="subeana").song_count, 1)
        self.assertEqual(Stats.objects.get(year=2026, month=3, songrange="xx").song_count, 2)

    @patch("subekashi.management.commands.stats.now_local")
    def test_recalculates_across_year_boundary(self, mock_now_local):
        mock_now_local.return_value = timezone_aware(2026, 1, 1)
        Song.objects.create(title="昨年12月の曲", upload_time=timezone_aware(2025, 12, 20), view=5)

        self._run()

        months = sorted(set(Stats.objects.values_list("year", "month")))
        self.assertEqual(months, [(2025, 12), (2026, 1)])
        self.assertEqual(Stats.objects.get(year=2025, month=12, songrange="all").song_count, 1)

    @patch("subekashi.management.commands.stats.now_local")
    def test_with_no_songs_does_nothing(self, mock_now_local):
        # 曲が1件も無い場合は集計期間の起点が決められないため何もしない
        mock_now_local.return_value = timezone_aware(2026, 1, 15)

        self._run()

        self.assertEqual(Stats.objects.count(), 0)

    @patch("subekashi.management.commands.stats.now_local")
    def test_with_no_songs_with_upload_time_does_nothing(self, mock_now_local):
        mock_now_local.return_value = timezone_aware(2026, 1, 1)
        Song.objects.create(title="曲", upload_time=None)

        self._run()

        self.assertEqual(Stats.objects.count(), 0)

    @patch("subekashi.management.commands.stats.now_local")
    def test_song_without_upload_time_is_excluded_from_aggregation(self, mock_now_local):
        mock_now_local.return_value = timezone_aware(2026, 3, 15)
        Song.objects.create(title="3月の曲", upload_time=timezone_aware(2026, 3, 1))
        Song.objects.create(title="upload_time未設定の曲", upload_time=None, post_time=timezone_aware(2026, 3, 10))

        self._run()

        months = sorted(set(Stats.objects.values_list("year", "month")))
        self.assertEqual(months, [(2026, 3)])
        self.assertEqual(Stats.objects.get(year=2026, month=3, songrange="all").song_count, 1)

    @patch("subekashi.management.commands.stats.now_local")
    def test_retroactively_registered_past_song_is_reflected(self, mock_now_local):
        # #1106: 過去の年月に公開された動画を事後的に登録した場合（post_timeは最近、
        # upload_timeは過去月）でも、登録時期に関わらずその過去月が再計算される
        mock_now_local.return_value = timezone_aware(2026, 3, 15)
        Song.objects.create(title="3月の曲", upload_time=timezone_aware(2026, 3, 1))
        self._run()
        self.assertFalse(Stats.objects.filter(year=2026, month=1).exists())

        Song.objects.create(
            title="事後登録された1月の曲", upload_time=timezone_aware(2026, 1, 15),
            post_time=timezone_aware(2026, 3, 1) - timedelta(days=30), view=10,
        )
        self._run()

        self.assertEqual(Stats.objects.get(year=2026, month=1, songrange="all").song_count, 1)
        self.assertEqual(Stats.objects.get(year=2026, month=3, songrange="all").song_count, 2)

    @patch("subekashi.management.commands.stats.now_local")
    def test_past_month_values_follow_latest_view(self, mock_now_local):
        # #1118: 過去月の値も毎回再計算されるため、view/likeの伸びが過去月にも反映される
        mock_now_local.return_value = timezone_aware(2026, 3, 15)
        song = Song.objects.create(title="1月の曲", upload_time=timezone_aware(2026, 1, 15), view=10, like=1)
        self._run()

        song.view = 100
        song.like = 5
        song.save()
        self._run()

        jan_all = Stats.objects.get(year=2026, month=1, songrange="all")
        self.assertEqual(jan_all.total_view, 100)
        self.assertEqual(jan_all.total_like, 5)

    @patch("subekashi.management.commands.stats.now_local")
    def test_rerun_updates_existing_month_instead_of_duplicating(self, mock_now_local):
        mock_now_local.return_value = timezone_aware(2026, 1, 1)
        Song.objects.create(title="曲", upload_time=timezone_aware(2026, 1, 1), view=1)

        self._run()
        Song.objects.create(title="追加曲", upload_time=timezone_aware(2026, 1, 2), view=2)
        self._run()

        self.assertEqual(Stats.objects.filter(year=2026, month=1).count(), 3)
        self.assertEqual(Stats.objects.get(year=2026, month=1, songrange="all").song_count, 2)

    @patch("subekashi.management.commands.stats.now_local")
    def test_month_boundary_uses_local_timezone(self, mock_now_local):
        # DBにはUTCで保存されるため、起点の月はローカルタイムゾーン基準で判定する
        # （JST 2026-02-01 05:00 = UTC 2026-01-31 20:00 の曲の起点は2月）
        mock_now_local.return_value = timezone_aware(2026, 2, 15)
        Song.objects.create(title="2月頭の曲", upload_time=timezone_aware_datetime(2026, 2, 1, 5))

        self._run()

        months = sorted(set(Stats.objects.values_list("year", "month")))
        self.assertEqual(months, [(2026, 2)])

    @patch("subekashi.management.commands.stats.now_local")
    def test_now_local_uses_django_timezone_not_os_timezone(self, mock_now_local):
        # now_local()はtimezone.localtime(timezone.now())のラッパーであり、
        # サーバーOSのタイムゾーン設定に依存しないことの回帰確認（レビュー指摘対応）
        mock_now_local.return_value = timezone_aware(2026, 1, 15)
        Song.objects.create(title="曲", upload_time=timezone_aware(2026, 1, 1))

        self._run()

        mock_now_local.assert_called_once()
        self.assertEqual(Stats.objects.count(), 3)

    @patch("subekashi.management.commands.stats.now_local")
    def test_removed_year_month_options_raise_error(self, mock_now_local):
        # #1118: --year/--monthオプションは廃止された
        mock_now_local.return_value = timezone_aware(2026, 3, 15)

        with self.assertRaises(CommandError):
            self._run("--year", "2026", "--month", "1")


class WordCommandTest(TestCase):
    """word コマンドのテスト"""

    def test_imports_candidates_from_json(self):
        data = json.dumps([
            {"word": "走る", "hinshi": "動詞", "candidates": ["駆ける", "疾走する"]},
        ])
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word")

        self.assertEqual(Word.objects.count(), 2)
        self.assertTrue(Word.objects.filter(word="走る", hinshi="動詞", candidate="駆ける").exists())
        self.assertTrue(Word.objects.filter(word="走る", hinshi="動詞", candidate="疾走する").exists())

    def test_imports_katsuyou_from_json(self):
        data = json.dumps([
            {"word": "走る", "hinshi": "動詞", "katsuyou": "基本形", "candidates": ["駆ける"]},
        ])
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word")

        word = Word.objects.get(word="走る", hinshi="動詞", candidate="駆ける")
        self.assertEqual(word.katsuyou, "基本形")

    def test_missing_katsuyou_defaults_to_empty_string(self):
        # 旧形式（katsuyou未対応）のword.jsonでも例外にならないようにする
        data = json.dumps([
            {"word": "走る", "hinshi": "動詞", "candidates": ["駆ける"]},
        ])
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word")

        word = Word.objects.get(word="走る", hinshi="動詞", candidate="駆ける")
        self.assertEqual(word.katsuyou, "")

    def test_multiple_entries_are_all_imported(self):
        data = json.dumps([
            {"word": "走る", "hinshi": "動詞", "candidates": ["駆ける"]},
            {"word": "犬", "hinshi": "名詞", "candidates": ["猫", "狼"]},
        ])
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word")

        self.assertEqual(Word.objects.count(), 3)

    def test_entry_without_word_or_hinshi_is_skipped(self):
        data = json.dumps([
            {"word": "", "hinshi": "動詞", "candidates": ["駆ける"]},
            {"word": "走る", "hinshi": "", "candidates": ["駆ける"]},
        ])
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word")

        self.assertEqual(Word.objects.count(), 0)

    def test_missing_file_does_not_raise(self):
        with patch("builtins.open", side_effect=OSError):
            call_command("word")

        self.assertEqual(Word.objects.count(), 0)

    def test_invalid_json_does_not_raise(self):
        with patch("builtins.open", mock_open(read_data="not a json")):
            call_command("word")

        self.assertEqual(Word.objects.count(), 0)

    def test_reimport_does_not_create_duplicates(self):
        data = json.dumps([{"word": "走る", "hinshi": "動詞", "candidates": ["駆ける"]}])
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word")
            call_command("word")

        self.assertEqual(Word.objects.count(), 1)

    def test_completion_message_reports_actual_new_count(self):
        # bulk_create(ignore_conflicts=True)は登録を試みた件数を返すため、
        # 実際にDBのcount()差分から新規作成数を算出していることを確認する
        data = json.dumps([{"word": "走る", "hinshi": "動詞", "candidates": ["駆ける"]}])
        out = StringIO()
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word", stdout=out)
            self.assertIn("新規Word候補数：1", out.getvalue())

            out2 = StringIO()
            call_command("word", stdout=out2)
            self.assertIn("新規Word候補数：0", out2.getvalue())

    def test_candidates_as_string_is_skipped(self):
        # candidatesが文字列だと1文字ずつイテレートされてしまうため、
        # listでないエントリは丸ごとスキップする
        data = json.dumps([{"word": "走る", "hinshi": "動詞", "candidates": "駆ける"}])
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word")

        self.assertEqual(Word.objects.count(), 0)

    def test_non_string_candidate_in_list_is_skipped(self):
        data = json.dumps([{"word": "走る", "hinshi": "動詞", "candidates": ["駆ける", 123, None]}])
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word")

        self.assertEqual(Word.objects.count(), 1)
        self.assertTrue(Word.objects.filter(candidate="駆ける").exists())

    def test_self_referential_candidate_is_skipped(self):
        # word == candidateの自己参照エントリはWordモデルのCheckConstraintで
        # 弾かれるが、bulk_create(ignore_conflicts=True)がCHECK制約違反を
        # スキップするかどうかはDBバックエンド依存のため、コマンド側で
        # 明示的にフィルタしていることを確認する（#940, PR #1068）
        data = json.dumps([{"word": "走る", "hinshi": "動詞", "candidates": ["走る", "駆ける"]}])
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word")

        self.assertEqual(Word.objects.count(), 1)
        self.assertTrue(Word.objects.filter(candidate="駆ける").exists())
        self.assertFalse(Word.objects.filter(word="走る", candidate="走る").exists())

    def test_top_level_object_does_not_raise(self):
        # トップレベルがlistでない（例: dict）場合、for文でdictのキーが
        # 渡ってentry.get()がAttributeErrorになるのを防ぐ
        data = json.dumps({"word": "走る", "hinshi": "動詞", "candidates": ["駆ける"]})
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word")

        self.assertEqual(Word.objects.count(), 0)

    def test_non_dict_entry_in_list_is_skipped(self):
        data = json.dumps(["走る", {"word": "犬", "hinshi": "名詞", "candidates": ["猫"]}])
        with patch("builtins.open", mock_open(read_data=data)):
            call_command("word")

        self.assertEqual(Word.objects.count(), 1)
        self.assertTrue(Word.objects.filter(word="犬", candidate="猫").exists())


class AiCommandTest(TestCase):
    """ai コマンドのテスト（Song.lyricsからjanome Aiレコードをシードする、#1053）"""

    def test_creates_janome_ai_record_from_song_lyrics(self):
        # 「今日も一人で私は走る」(10文字) -> 「今日も一人で私は駆ける」(11文字)
        # 作成物は7文字以上20文字以下のみ対象とするため、判定に影響しない長さにしている
        Song.objects.create(title="曲1", lyrics="今日も一人で私は走る", is_joke=False, is_questionable=False)
        Word.objects.create(word="走る", hinshi="動詞", katsuyou="基本形", candidate="駆ける")

        call_command("ai")

        ai = Ai.objects.get(genetype="janome")
        self.assertEqual(ai.lyrics, "今日も一人で私は駆ける")
        self.assertEqual(ai.score, 0)

    def test_excludes_joke_songs(self):
        Song.objects.create(title="ネタ曲", lyrics="今日も一人で私は走る", is_joke=True, is_questionable=False)
        Word.objects.create(word="走る", hinshi="動詞", katsuyou="基本形", candidate="駆ける")

        call_command("ai")

        self.assertEqual(Ai.objects.filter(genetype="janome").count(), 0)

    def test_excludes_questionable_songs(self):
        Song.objects.create(title="界隈曲", lyrics="今日も一人で私は走る", is_joke=False, is_questionable=True)
        Word.objects.create(word="走る", hinshi="動詞", katsuyou="基本形", candidate="駆ける")

        call_command("ai")

        self.assertEqual(Ai.objects.filter(genetype="janome").count(), 0)

    def test_song_without_eligible_token_is_skipped_without_error(self):
        # Word候補が1件も無いため、置き換え可能なトークンが存在しない
        Song.objects.create(title="曲1", lyrics="ありがとう", is_joke=False, is_questionable=False)

        call_command("ai")

        self.assertEqual(Ai.objects.filter(genetype="janome").count(), 0)

    def test_excludes_result_shorter_than_seven_characters(self):
        # 「私は走る」(5文字) -> 「私は駆ける」(5文字)、7文字未満のため対象外
        Song.objects.create(title="曲1", lyrics="私は走る", is_joke=False, is_questionable=False)
        Word.objects.create(word="走る", hinshi="動詞", katsuyou="基本形", candidate="駆ける")

        call_command("ai")

        self.assertEqual(Ai.objects.filter(genetype="janome").count(), 0)

    def test_excludes_result_longer_than_twenty_characters(self):
        # 「今日もまた一人でとても寂しく悲しく私は走る」(21文字)
        # -> 「...駆ける」(22文字)、20文字超のため対象外
        Song.objects.create(
            title="曲1",
            lyrics="今日もまた一人でとても寂しく悲しく私は走る",
            is_joke=False,
            is_questionable=False,
        )
        Word.objects.create(word="走る", hinshi="動詞", katsuyou="基本形", candidate="駆ける")

        call_command("ai")

        self.assertEqual(Ai.objects.filter(genetype="janome").count(), 0)

    def test_count_option_limits_created_records(self):
        Song.objects.create(title="曲1", lyrics="今日も一人で私は走る", is_joke=False, is_questionable=False)
        Song.objects.create(title="曲2", lyrics="今日も一人で私は歩く", is_joke=False, is_questionable=False)
        Song.objects.create(title="曲3", lyrics="今日も一人で私は飛ぶ", is_joke=False, is_questionable=False)
        Word.objects.create(word="走る", hinshi="動詞", katsuyou="基本形", candidate="駆ける")
        Word.objects.create(word="歩く", hinshi="動詞", katsuyou="基本形", candidate="進む")
        Word.objects.create(word="飛ぶ", hinshi="動詞", katsuyou="基本形", candidate="跳ねる")

        call_command("ai", "--count", "1")

        self.assertEqual(Ai.objects.filter(genetype="janome").count(), 1)

    def test_rerun_does_not_create_duplicate_ai_record(self):
        # 対象が1曲・候補が1件のみのため、入れ替え結果は毎回同じになる
        Song.objects.create(title="曲1", lyrics="今日も一人で私は走る", is_joke=False, is_questionable=False)
        Word.objects.create(word="走る", hinshi="動詞", katsuyou="基本形", candidate="駆ける")

        call_command("ai")
        call_command("ai")

        self.assertEqual(Ai.objects.filter(genetype="janome").count(), 1)

    def test_completion_message_reports_created_count(self):
        Song.objects.create(title="曲1", lyrics="今日も一人で私は走る", is_joke=False, is_questionable=False)
        Word.objects.create(word="走る", hinshi="動詞", katsuyou="基本形", candidate="駆ける")

        out = StringIO()
        call_command("ai", stdout=out)

        self.assertIn("新規Aiレコード数：1件（対象1曲中）", out.getvalue())


class SitemapCommandTest(TestCase):
    """sitemapコマンドのURL生成テスト"""

    BASE_URL = "https://lyrics.imicomweb.com"

    def get_locs(self):
        return [loc for loc, _ in SitemapCommand().get_urls()]

    def test_static_paths_are_included_without_duplicates(self):
        locs = self.get_locs()

        for path in ["/", "/songs/", "/songs/new/", "/stats/", "/ai/", "/ai/result/", "/ad/", "/contact/", "/articles/", "/articles/lilyriku/"]:
            self.assertEqual(locs.count(self.BASE_URL + path), 1)

    def test_song_and_history_urls_are_included(self):
        song = Song.objects.create(title="曲")

        locs = self.get_locs()

        self.assertIn(f"{self.BASE_URL}/songs/{song.id}/", locs)
        self.assertIn(f"{self.BASE_URL}/songs/{song.id}/history/", locs)

    def test_questionable_and_limited_songs_are_excluded(self):
        questionable = Song.objects.create(title="疑義曲", is_questionable=True)
        limited = Song.objects.create(title="非公開曲", is_limited=True)
        # ユーザーが削除した曲（#1239）のページは404になるため含めない
        removed = Song.objects.create(title="削除した曲", is_removed=True)

        locs = self.get_locs()

        for song in [questionable, limited, removed]:
            self.assertNotIn(f"{self.BASE_URL}/songs/{song.id}/", locs)
            self.assertNotIn(f"{self.BASE_URL}/songs/{song.id}/history/", locs)

    def test_author_urls_use_authors_path(self):
        author = Author.objects.create(name="作者")

        locs = self.get_locs()

        self.assertIn(f"{self.BASE_URL}/authors/{author.id}/", locs)
        self.assertIn(f"{self.BASE_URL}/authors/{author.id}/stats/", locs)
        self.assertIn(f"{self.BASE_URL}/authors/{author.id}/aliases/", locs)
        self.assertNotIn(f"{self.BASE_URL}/author/{author.id}/", locs)

    def test_channel_urls_are_not_included(self):
        Author.objects.create(name="作者")

        self.assertFalse(any("/channel/" in loc for loc in self.get_locs()))

    def test_only_open_non_news_articles_are_included(self):
        Article.objects.create(article_id="open", tag="blog", is_open=True)
        Article.objects.create(article_id="closed", tag="blog", is_open=False)
        Article.objects.create(article_id="news", tag="news", is_open=True)

        locs = self.get_locs()

        self.assertIn(f"{self.BASE_URL}/articles/open/", locs)
        self.assertNotIn(f"{self.BASE_URL}/articles/closed/", locs)
        self.assertNotIn(f"{self.BASE_URL}/articles/news/", locs)


def make_timeline_row(year, row, title, row_date=None, category="曲", urls=None):
    return TimelineRow(
        year=year, row=row, date=row_date, premiere_rush="", title=title, author="作者", badge="", category=category,
        motif1="", motif2="", urls=[f"https://youtu.be/{year}{row:07d}"] if urls is None else urls, decode_date="",
        decode_urls=[], lyrics_url="", distribution="", distribution2="", distribution_urls=[], notes=[], sheet_id=year,
    )


@patch("subekashi.management.commands.timeline.send_discord")
@patch("subekashi.management.commands.timeline.get_timeline")
class TimelineCommandTest(TestCase):
    """timeline コマンドのテスト（すべあな界隈年表の読み取りと曲の登録・更新、#52）"""

    def _run(self, *extra_args):
        out = StringIO()
        err = StringIO()
        call_command("timeline", *extra_args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    @patch("subekashi.management.commands.timeline.timezone.now")
    def test_reads_from_2018_to_this_year_in_jst(self, mock_now, mock_get_timeline, mock_send_discord):
        # UTCでは2026年12月31日だが、日本時間では2027年1月1日
        mock_now.return_value = datetime(2026, 12, 31, 15, 0, tzinfo=dt_timezone.utc)
        mock_get_timeline.return_value = {}
        self._run()

        mock_get_timeline.assert_called_once_with(list(range(2018, 2028)))

    def test_year_option(self, mock_get_timeline, mock_send_discord):
        mock_get_timeline.return_value = {}
        self._run("--year", "2020", "2021")

        mock_get_timeline.assert_called_once_with([2020, 2021])

    def test_creates_songs_and_outputs_result(self, mock_get_timeline, mock_send_discord):
        mock_get_timeline.return_value = {
            2018: [make_timeline_row(2018, 2, "曲1")],
            2019: [make_timeline_row(2019, 2, "曲2"), make_timeline_row(2019, 3, "曲3")],
        }
        out, err = self._run("--year", "2018", "2019")

        self.assertIn("2018年：1件", out)
        self.assertIn("2019年：2件", out)
        for title in ["曲1", "曲2", "曲3"]:
            song = Song.objects.get(title=title)
            self.assertIn(f"{title}を新規作成（{ROOT_URL}/songs/{song.id}）", out)
        self.assertIn("新規作成：3件、更新：0件、変更なし：0件、ロックのためスキップ：0件、対象外のカテゴリ：0件、スキップ：0件", out)
        self.assertEqual(err, "")
        mock_send_discord.assert_not_called()

    def test_outputs_updated_songs(self, mock_get_timeline, mock_send_discord):
        song = Song.objects.create(title="曲")
        SongLink.objects.create(url="https://youtu.be/20180000002").songs.add(song)
        mock_get_timeline.return_value = {2018: [make_timeline_row(2018, 2, "曲", category="アレンジ")]}
        out, _ = self._run("--year", "2018")

        self.assertIn(f"曲のカテゴリを編集（{ROOT_URL}/songs/{song.id}）", out)
        self.assertIn("新規作成：0件、更新：1件", out)

    def test_does_not_update_locked_songs(self, mock_get_timeline, mock_send_discord):
        # ロックされた曲は更新せず、「ロックのためスキップ」に数える（スキップ：の件数には含めない）
        song = Song.objects.create(title="曲", is_lock=True)
        SongLink.objects.create(url="https://youtu.be/20180000002").songs.add(song)
        mock_get_timeline.return_value = {2018: [make_timeline_row(2018, 2, "曲", category="アレンジ")]}
        out, err = self._run("--year", "2018")

        song.refresh_from_db()
        self.assertEqual(song.category, "song")
        self.assertFalse(History.objects.exists())
        self.assertNotIn("を編集", out)
        self.assertIn("新規作成：0件、更新：0件、変更なし：0件、ロックのためスキップ：1件、対象外のカテゴリ：0件、スキップ：0件", out)
        self.assertEqual(err, "")
        mock_send_discord.assert_not_called()

    def test_outputs_skipped_rows(self, mock_get_timeline, mock_send_discord):
        mock_get_timeline.return_value = {2018: [
            make_timeline_row(2018, 2, "曲1", urls=[]),
            make_timeline_row(2018, 3, "曲2", urls=[]),
            make_timeline_row(2018, 4, "解読", category="解読"),
        ]}
        out, _ = self._run("--year", "2018")

        self.assertIn("対象外のカテゴリ：1件、スキップ：2件", out)
        self.assertIn("  登録できるURLが無い：2件", out)
        self.assertNotIn("スキップ：2018年2行目", out)

        # 詳細はverbosityが2以上のときのみ出力する
        out, _ = self._run("--year", "2018", "-v", "2")
        self.assertIn("スキップ：2018年2行目 曲1（登録できるURLが無い）", out)

    def test_warns_unknown_category(self, mock_get_timeline, mock_send_discord):
        mock_get_timeline.return_value = {2018: [
            make_timeline_row(2018, 2, "曲1", category="新カテゴリ"),
            make_timeline_row(2018, 3, "曲2", category="新カテゴリ"),
        ]}
        _, err = self._run("--year", "2018")

        self.assertIn("カテゴリ「新カテゴリ」の2行は、登録・更新するかが決まっていないためスキップしました", err)
        self.assertFalse(Song.objects.exists())

    def test_dry_run_does_not_save(self, mock_get_timeline, mock_send_discord):
        mock_get_timeline.return_value = {2018: [make_timeline_row(2018, 2, "曲1")]}
        out, _ = self._run("--year", "2018", "--dry-run")

        self.assertIn("曲1を新規作成", out)
        self.assertIn("（dry-run）新規作成：1件", out)
        self.assertFalse(Song.objects.exists())
        self.assertFalse(SongLink.objects.exists())
        self.assertFalse(History.objects.exists())
        self.assertFalse(Editor.objects.exists())
        self.assertFalse(SongTimeline.objects.exists())
        mock_send_discord.assert_not_called()

    @override_settings(STORAGES=STATIC_STORAGE, GOOGLE_SHEETS_SPREADSHEET_ID="sheet-id")
    def test_song_page_opens_timeline_row(self, mock_get_timeline, mock_send_discord):
        # #1269: timelineコマンドで保存した年表の行を、曲のページのボタンで開ける
        # 歌詞列が空の行の曲は「年表に登録する」（歌詞列のセルを選択）、歌詞列に曲のページのURLが書かれた後は「年表で見る」（行を選択）
        mock_get_timeline.return_value = {2018: [make_timeline_row(2018, 5, "曲1")]}
        self._run("--year", "2018")
        song = Song.objects.get(title="曲1")
        response = self.client.get(reverse("subekashi:song", args=[song.id]))

        self.assertContains(response, 'href="https://docs.google.com/spreadsheets/d/sheet-id/edit#gid=2018&amp;range=O5" id="timeline-register"')
        self.assertContains(response, f'data-song-url="{ROOT_URL}/songs/{song.id}/"')
        self.assertNotContains(response, "年表で見る")

        row = make_timeline_row(2018, 5, "曲1")
        row.lyrics_url = f"{ROOT_URL}/songs/{song.id}/"
        mock_get_timeline.return_value = {2018: [row]}
        self._run("--year", "2018")
        response = self.client.get(reverse("subekashi:song", args=[song.id]))

        self.assertContains(response, 'href="https://docs.google.com/spreadsheets/d/sheet-id/edit#gid=2018&amp;range=5:5" class="action-button" target="_blank"><i class="fas fa-table"></i><span class="icon-p-big">年表で見る</span>')
        self.assertNotContains(response, "年表に登録する")

    def make_prush_gap_rows(self):
        # 2022年の「年末プレラ３」が登録されている状態で、1457日後の2026年の行に同じプレラが付く
        Prush.objects.create(name="年末プレラ３", date=date(2022, 12, 29))
        row = make_timeline_row(2026, 5, "曲1", date(2026, 12, 25))
        row.premiere_rush = "年末プレラ3"
        return {2026: [row]}

    @override_settings(GOOGLE_SHEETS_SPREADSHEET_ID="sheet-id")
    def test_warns_prush_gap_and_notifies_discord(self, mock_get_timeline, mock_send_discord):
        # 年表の同名の別の開催が同じプレラになったことに気づけるよう、出力とDiscordに警告を出す（#1381）
        mock_get_timeline.return_value = self.make_prush_gap_rows()
        _, err = self._run("--year", "2026")

        message = (
            "プレラ「年末プレラ３」（2022-12-29から）に、1457日離れた行の曲を1件付けました（最初の行：2026年5行目、2026-12-25）。"
            "年表の別の開催が同じ名前になっていないか確認し、そうならPREMIERE_RUSH_RENAMESに読み替えを追加してください"
            "\nhttps://docs.google.com/spreadsheets/d/sheet-id/edit#gid=2026&range=5:5"
        )
        self.assertIn(message, err)
        mock_send_discord.assert_called_once()
        self.assertEqual(mock_send_discord.call_args.args[1], message)

    def test_prush_gap_message_without_spreadsheet_id(self, mock_get_timeline, mock_send_discord):
        # スプレッドシートのIDが設定されていない環境では、年表のURLを付けない
        mock_get_timeline.return_value = self.make_prush_gap_rows()
        with override_settings(GOOGLE_SHEETS_SPREADSHEET_ID=""):
            self._run("--year", "2026")

        mock_send_discord.assert_called_once()
        self.assertNotIn("docs.google.com", mock_send_discord.call_args.args[1])

    def test_dry_run_prush_gap_does_not_notify_discord(self, mock_get_timeline, mock_send_discord):
        mock_get_timeline.return_value = self.make_prush_gap_rows()
        _, err = self._run("--year", "2026", "--dry-run")

        self.assertIn("プレラ「年末プレラ３」（2022-12-29から）に、1457日離れた行の曲を1件付けました", err)
        mock_send_discord.assert_not_called()

    def test_warns_years_without_sheet(self, mock_get_timeline, mock_send_discord):
        mock_get_timeline.return_value = {2018: [make_timeline_row(2018, 2, "曲1")]}
        out, err = self._run("--year", "2018", "2019")

        self.assertIn("2019年のシートがありません", err)
        self.assertNotIn("2018年のシートがありません", err)
        self.assertIn("新規作成：1件", out)
        # シートが無いのは年が変わった直後などで起こりうるため、Discordには通知しない
        mock_send_discord.assert_not_called()

    def test_json_option_outputs_rows_without_import(self, mock_get_timeline, mock_send_discord):
        mock_get_timeline.return_value = {
            2018: [make_timeline_row(2018, 2, "曲1", date(2018, 5, 10))],
            2019: [make_timeline_row(2019, 2, "曲2")],
        }
        out, _ = self._run("--year", "2018", "2019", "--json")

        rows = json.loads(out)
        self.assertEqual([(row["year"], row["row"], row["title"], row["date"]) for row in rows], [
            (2018, 2, "曲1", "2018-05-10"),
            (2019, 2, "曲2", None),
        ])
        self.assertEqual(rows[0]["urls"], ["https://youtu.be/20180000002"])
        self.assertFalse(Song.objects.exists())

    def test_error_notifies_discord(self, mock_get_timeline, mock_send_discord):
        # PythonAnywhereのtasksで失敗を検知できるよう、CommandErrorを送出する（0以外の終了コードで終わる）
        mock_get_timeline.side_effect = TimelineError("Google Sheets APIの呼び出しに失敗しました（HTTP 403）")
        with self.assertRaisesMessage(CommandError, "Google Sheets APIの呼び出しに失敗しました（HTTP 403）"):
            self._run("--year", "2018")

        self.assertFalse(Song.objects.exists())
        mock_send_discord.assert_called_once()
        self.assertIn("Google Sheets APIの呼び出しに失敗しました（HTTP 403）", mock_send_discord.call_args.args[1])

    @patch("subekashi.management.commands.timeline.import_timeline")
    def test_unexpected_error_notifies_discord(self, mock_import, mock_get_timeline, mock_send_discord):
        # 公開チャンネルに通知するため、例外のクラス名のみを送り、詳細は送らない
        mock_get_timeline.return_value = {2018: [make_timeline_row(2018, 2, "曲1")]}
        mock_import.side_effect = RuntimeError("DBの詳細")
        with self.assertRaisesMessage(RuntimeError, "DBの詳細"):
            self._run("--year", "2018")

        mock_send_discord.assert_called_once()
        self.assertIn("RuntimeError", mock_send_discord.call_args.args[1])
        self.assertNotIn("DBの詳細", mock_send_discord.call_args.args[1])


@patch("subekashi.management.commands.deploy.VENV_PATH", "")
@patch("subekashi.management.commands.deploy.PYTHONANYWHERE_TOKEN", "token")
@patch("subekashi.management.commands.deploy.PYTHONANYWHERE_USERNAME", "user")
@patch("subekashi.management.commands.deploy.time.sleep")
@patch("subekashi.management.commands.deploy.requests.post")
@patch("subekashi.management.commands.deploy.subprocess.check_output", return_value=b"")
class DeployCommandTest(TestCase):
    """deploy コマンドのテスト（リロードの再試行と、失敗を終了コードで伝える処理、#1300）"""

    RELOAD_URL = "https://www.pythonanywhere.com/api/v0/user/user/webapps/lyrics.imicomweb.com/reload/"

    def _run(self, *extra_args):
        out = StringIO()
        err = StringIO()
        call_command("deploy", *extra_args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def _response(self, status_code, text=""):
        return MagicMock(status_code=status_code, text=text)

    def _executed_commands(self, mock_check_output):
        return [c.args[0] for c in mock_check_output.call_args_list]

    def test_success_runs_commands_and_reloads(self, mock_check_output, mock_post, mock_sleep):
        mock_post.return_value = self._response(200)
        out, err = self._run()

        self.assertEqual(self._executed_commands(mock_check_output), [
            ["git", "pull", "origin", "main"],
            ["pip", "install", "-r", "requirements.txt"],
            ["python", "manage.py", "migrate"],
            ["python", "manage.py", "collectstatic", "--noinput", "--clear"],
            ["python", "manage.py", "appversion"],
        ])
        mock_post.assert_called_once_with(self.RELOAD_URL, headers={"Authorization": "Token token"}, timeout=RELOAD_TIMEOUT)
        mock_sleep.assert_not_called()
        self.assertIn("デプロイが完了しました。", out)
        self.assertEqual(err, "")

    def test_no_migrate_option_skips_migrate(self, mock_check_output, mock_post, mock_sleep):
        mock_post.return_value = self._response(200)
        for option in ("-m", "--no-migrate"):
            with self.subTest(option=option):
                mock_check_output.reset_mock()
                out, _ = self._run(option)

                self.assertEqual(self._executed_commands(mock_check_output), [
                    ["git", "pull", "origin", "main"],
                    ["pip", "install", "-r", "requirements.txt"],
                    ["python", "manage.py", "collectstatic", "--noinput", "--clear"],
                    ["python", "manage.py", "appversion"],
                ])
                self.assertIn("デプロイが完了しました。", out)

    def test_venv_path_is_used_for_pip_and_python(self, mock_check_output, mock_post, mock_sleep):
        mock_post.return_value = self._response(200)
        with patch("subekashi.management.commands.deploy.VENV_PATH", "/venv"):
            self._run()

        self.assertEqual(self._executed_commands(mock_check_output), [
            ["git", "pull", "origin", "main"],
            ["/venv/bin/pip", "install", "-r", "requirements.txt"],
            ["/venv/bin/python", "manage.py", "migrate"],
            ["/venv/bin/python", "manage.py", "collectstatic", "--noinput", "--clear"],
            ["/venv/bin/python", "manage.py", "appversion"],
        ])

    def test_retries_after_connection_error(self, mock_check_output, mock_post, mock_sleep):
        # #1300: 一時的な接続失敗（Connection refused）では、間隔を空けて再試行して成功させる
        mock_post.side_effect = [
            requests.ConnectionError("Connection refused"),
            requests.ConnectionError("Connection refused"),
            self._response(200),
        ]
        out, err = self._run()

        self.assertEqual(mock_post.call_count, 3)
        self.assertEqual(mock_sleep.call_args_list, [call(RELOAD_RETRY_INTERVAL)] * 2)
        self.assertIn("デプロイが完了しました。", out)
        self.assertIn("Connection refused", err)
        self.assertIn("再試行します", err)

    def test_retries_after_timeout(self, mock_check_output, mock_post, mock_sleep):
        mock_post.side_effect = [requests.Timeout("timed out"), self._response(200)]
        out, _ = self._run()

        self.assertEqual(mock_post.call_count, 2)
        mock_sleep.assert_called_once_with(RELOAD_RETRY_INTERVAL)
        self.assertIn("デプロイが完了しました。", out)

    def test_retries_after_server_error(self, mock_check_output, mock_post, mock_sleep):
        mock_post.side_effect = [self._response(503, "unavailable"), self._response(200)]
        out, err = self._run()

        self.assertEqual(mock_post.call_count, 2)
        mock_sleep.assert_called_once_with(RELOAD_RETRY_INTERVAL)
        self.assertIn("デプロイが完了しました。", out)
        self.assertIn("503", err)

    def test_raises_command_error_after_max_attempts(self, mock_check_output, mock_post, mock_sleep):
        # 0以外の終了コードで終わる。最後の試行の後は待たない
        failures = {
            "接続エラー": requests.ConnectionError("Connection refused"),
            "タイムアウト": requests.Timeout("timed out"),
            "5xx": self._response(502, "bad gateway"),
        }
        for name, failure in failures.items():
            with self.subTest(failure=name):
                mock_post.reset_mock()
                mock_sleep.reset_mock()
                mock_post.side_effect = [failure] * RELOAD_MAX_ATTEMPTS
                with self.assertRaisesMessage(CommandError, "リロードに失敗しました"):
                    self._run()

                self.assertEqual(mock_post.call_count, RELOAD_MAX_ATTEMPTS)
                self.assertEqual(mock_sleep.call_count, RELOAD_MAX_ATTEMPTS - 1)

    def test_error_message_tells_completed_steps_and_how_to_recover(self, mock_check_output, mock_post, mock_sleep):
        mock_post.side_effect = requests.ConnectionError("Connection refused")
        with self.assertRaises(CommandError) as cm:
            self._run()

        message = str(cm.exception)
        self.assertIn("Connection refused", message)
        self.assertIn("アプリは再起動されていません", message)
        for command in ("git pull origin main", "pip install -r requirements.txt", "python manage.py migrate",
                        "python manage.py collectstatic --noinput --clear", "python manage.py appversion"):
            self.assertIn(f"- {command}", message)
        self.assertIn("Webタブ", message)
        self.assertIn("python manage.py deploy -m", message)

        # -m で実行したときは、実行していないmigrateを完了した手順に含めない
        with self.assertRaises(CommandError) as cm:
            self._run("-m")
        self.assertNotIn("migrate", str(cm.exception).split("PythonAnywhereのWebタブ")[0])

    def test_client_error_is_not_retried(self, mock_check_output, mock_post, mock_sleep):
        # 4xxなど、再試行しても直らないものはすぐに失敗させる
        for status_code in (401, 404):
            with self.subTest(status_code=status_code):
                mock_post.reset_mock()
                mock_post.return_value = self._response(status_code, '{"detail":"Invalid token."}')
                with self.assertRaises(CommandError) as cm:
                    self._run()

                self.assertIn(f"{status_code}: ", str(cm.exception))
                self.assertIn("Invalid token.", str(cm.exception))
                mock_post.assert_called_once()
                mock_sleep.assert_not_called()

    def test_long_response_body_is_truncated_in_error(self, mock_check_output, mock_post, mock_sleep):
        # HTMLのエラーページ（502/503など）が返っても、メッセージが長くならないよう先頭だけを出す
        mock_post.return_value = self._response(502, "x" * 1000)
        with self.assertRaises(CommandError) as cm:
            self._run()

        message = str(cm.exception)
        self.assertIn("x" * RELOAD_ERROR_BODY_MAX_LENGTH + "…", message)
        self.assertNotIn("x" * (RELOAD_ERROR_BODY_MAX_LENGTH + 1), message)

        # 上限ちょうどの本文は切り詰めない
        mock_post.return_value = self._response(401, "x" * RELOAD_ERROR_BODY_MAX_LENGTH)
        with self.assertRaises(CommandError) as cm:
            self._run()
        self.assertIn("x" * RELOAD_ERROR_BODY_MAX_LENGTH, str(cm.exception))
        self.assertNotIn("…", str(cm.exception))

    def test_long_response_body_is_truncated_in_retry_warning(self, mock_check_output, mock_post, mock_sleep):
        mock_post.side_effect = [self._response(503, "<html>" + "x" * 1000), self._response(200)]
        _, err = self._run()

        self.assertIn("503", err)
        self.assertNotIn("x" * RELOAD_ERROR_BODY_MAX_LENGTH, err)

    def test_other_request_exception_is_not_retried(self, mock_check_output, mock_post, mock_sleep):
        mock_post.side_effect = requests.exceptions.InvalidURL("invalid url")
        with self.assertRaisesMessage(CommandError, "invalid url"):
            self._run()

        mock_post.assert_called_once()
        mock_sleep.assert_not_called()

    def test_command_failure_raises_command_error_without_reload(self, mock_check_output, mock_post, mock_sleep):
        mock_check_output.side_effect = [b"", subprocess.CalledProcessError(2, ["pip", "install", "-r", "requirements.txt"])]
        with self.assertRaises(CommandError) as cm:
            self._run()

        self.assertIn("pip install -r requirements.txt", str(cm.exception))
        self.assertIn("終了コード2", str(cm.exception))
        self.assertEqual(mock_check_output.call_count, 2)
        mock_post.assert_not_called()

    def test_empty_settings_raise_command_error_without_running(self, mock_check_output, mock_post, mock_sleep):
        for name in ("PYTHONANYWHERE_USERNAME", "PYTHONANYWHERE_TOKEN"):
            with self.subTest(name=name):
                with patch(f"subekashi.management.commands.deploy.{name}", ""):
                    with self.assertRaisesMessage(CommandError, "PYTHONANYWHERE_USERNAMEかPYTHONANYWHERE_TOKENが空です。"):
                        self._run()

                mock_check_output.assert_not_called()
                mock_post.assert_not_called()


def make_copysong_json(song_id, prush=None):
    return {
        "id": song_id, "authors": [{"id": 1, "name": "コピー作者"}], "url": [f"https://youtu.be/copy{song_id:07d}"],
        "imitateds": [], "prush": prush, "title": f"コピー曲{song_id}", "lyrics": "歌詞",
        "post_time": "2025-07-20T04:59:30+09:00", "upload_time": "2025-05-06T01:15:32+09:00",
        "is_original": True, "is_joke": False, "is_deleted": False, "is_draft": False, "is_inst": False,
        "is_subeana": False, "is_special": False, "is_lock": False, "is_limited": False, "is_questionable": False,
        "view": 10, "like": 1, "category": "song", "imitates": [],
    }


class CopysongCommandTest(TestCase):
    """copysongコマンドのテスト。公開環境のAPIはurlopenをモックする（#1367）"""

    SONG_API = "https://lyrics.imicomweb.com/api/song/"
    PRUSH_API = "https://lyrics.imicomweb.com/api/prush/"

    def mock_urlopen(self, bodies):
        # URLの先頭が一致するAPIのJSONを返す。値が例外のときはそれを投げる
        def fake_urlopen(req):
            url = getattr(req, "full_url", req)
            for prefix, body in bodies.items():
                if url.startswith(prefix):
                    if isinstance(body, Exception):
                        raise body
                    return BytesIO(json.dumps(body).encode())
            raise AssertionError(f"想定外のURL: {url}")

        return patch("subekashi.management.commands.copysong.urllib.request.urlopen", side_effect=fake_urlopen)

    def requested_urls(self, mock):
        return [getattr(c.args[0], "full_url", c.args[0]) for c in mock.call_args_list]

    def run_command(self, *args):
        out = StringIO()
        call_command("copysong", *args, stdout=out)
        return out.getvalue()

    def prush_body(self, *prushes):
        return {"count": len(prushes), "result": [{"id": i, "name": name, "date": d} for i, (name, d) in enumerate(prushes, 1)]}

    def test_id_copies_song_with_prush_name(self):
        # APIはプレラをidではなく名前で返すため、Prushに変換して付ける
        bodies = {
            self.SONG_API: make_copysong_json(5001, prush="晩夏プレラ５"),
            self.PRUSH_API: self.prush_body(("晩夏プレラ５", "2025-08-30")),
        }
        with self.mock_urlopen(bodies):
            self.run_command("--id", "5001")

        song = Song.objects.get(pk=5001)
        self.assertEqual(song.prush.name, "晩夏プレラ５")
        self.assertEqual(Prush.objects.get(name="晩夏プレラ５").date, date(2025, 8, 30))
        self.assertEqual(list(song.authors.values_list("name", flat=True)), ["コピー作者"])
        self.assertEqual(list(song.links.values_list("url", flat=True)), ["https://youtu.be/copy0005001"])

    def test_id_without_prush_does_not_create_prush(self):
        with self.mock_urlopen({self.SONG_API: make_copysong_json(5001)}) as mock_urlopen:
            self.run_command("--id", "5001")

        self.assertIsNone(Song.objects.get(pk=5001).prush)
        self.assertFalse(Prush.objects.exists())
        self.assertEqual(self.requested_urls(mock_urlopen), [self.SONG_API + "5001"])

    def test_id_uses_existing_prush_without_requesting_prush_api(self):
        existing = Prush.objects.create(name="晩夏プレラ５", date=date(2025, 8, 31))
        with self.mock_urlopen({self.SONG_API: make_copysong_json(5001, prush="晩夏プレラ５")}) as mock_urlopen:
            self.run_command("--id", "5001")

        self.assertEqual(Song.objects.get(pk=5001).prush, existing)
        self.assertEqual(Prush.objects.count(), 1)
        self.assertEqual(Prush.objects.get().date, date(2025, 8, 31))
        self.assertEqual(self.requested_urls(mock_urlopen), [self.SONG_API + "5001"])

    def test_prush_without_date_when_prush_api_fails(self):
        # プレラの日付を取得できなくても、曲のコピーは続ける
        bodies = {
            self.SONG_API: make_copysong_json(5001, prush="晩夏プレラ５"),
            self.PRUSH_API: urllib.error.URLError("接続できません"),
        }
        with self.mock_urlopen(bodies):
            out = self.run_command("--id", "5001")

        self.assertEqual(Song.objects.get(pk=5001).prush.name, "晩夏プレラ５")
        self.assertIsNone(Prush.objects.get().date)
        self.assertIn("プレラの日付を取得できなかったため、日付なしで作成します。", out)

    def test_prush_without_date_when_not_in_prush_api(self):
        bodies = {
            self.SONG_API: make_copysong_json(5001, prush="晩夏プレラ５"),
            self.PRUSH_API: self.prush_body(("別のプレラ", "2025-08-30")),
        }
        with self.mock_urlopen(bodies):
            self.run_command("--id", "5001")

        self.assertEqual(Song.objects.get(pk=5001).prush.name, "晩夏プレラ５")
        self.assertIsNone(Prush.objects.get().date)

    def test_id_skips_existing_song_without_creating_prush(self):
        Song.objects.create(id=5001, title="すでにある曲")
        with self.mock_urlopen({self.SONG_API: make_copysong_json(5001, prush="晩夏プレラ５")}):
            out = self.run_command("--id", "5001")

        self.assertIn("ID 5001はすでに存在しています。", out)
        self.assertFalse(Prush.objects.exists())
        self.assertEqual(Song.objects.get(pk=5001).title, "すでにある曲")

    def test_all_creates_each_prush_once_and_sets_it_to_songs(self):
        songs = [
            make_copysong_json(5001, prush="晩夏プレラ５"),
            make_copysong_json(5002, prush="晩夏プレラ５"),
            make_copysong_json(5003, prush="年末プレラ３"),
            make_copysong_json(5004),
        ]
        bodies = {
            self.SONG_API: {"result": songs},
            self.PRUSH_API: self.prush_body(("晩夏プレラ５", "2025-08-30"), ("年末プレラ３", "2022-12-29")),
        }
        with self.mock_urlopen(bodies) as mock_urlopen, patch("builtins.input", return_value="y"):
            self.run_command("--all")

        self.assertEqual(Prush.objects.count(), 2)
        self.assertEqual(
            {song.id: song.prush.name if song.prush else None for song in Song.objects.select_related("prush")},
            {5001: "晩夏プレラ５", 5002: "晩夏プレラ５", 5003: "年末プレラ３", 5004: None},
        )
        self.assertEqual(Prush.objects.get(name="年末プレラ３").date, date(2022, 12, 29))
        self.assertEqual(len([url for url in self.requested_urls(mock_urlopen) if url.startswith(self.PRUSH_API)]), 1)


class PlaylistCommandTest(TestCase):
    """playlist コマンドのテスト"""

    def setUp(self):
        self.playlists = {"playlist2019": set(), "playlist2020": set()}
        self.mock_oauth_service = self.patch("get_oauth_service")
        self.mock_api_key_service = self.patch("get_api_key_service")
        self.mock_list = self.patch("get_playlist_video_ids")
        self.mock_list.side_effect = lambda youtube, playlist_id: set(self.playlists[playlist_id])
        self.mock_add = self.patch("add_playlist_item")
        self.mock_api = self.patch("get_youtube_api_batch")
        self.mock_api.side_effect = batch_api(YOUTUBE_INFO)
        self.mock_send_discord = self.patch("send_discord")
        self.patch("sleep")
        self.patch("SUBEANA_PLAYLIST_IDS", {2019: "playlist2019", 2020: "playlist2020"})

    def patch(self, name, *args):
        patcher = patch(f"subekashi.management.commands.playlist.{name}", *args)
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def create_song(self, *video_ids, **fields):
        fields.setdefault("upload_time", timezone_aware(2019, 6, 1))
        number = Song.all_objects.count()
        song = Song.objects.create(title=f"再生リスト曲{number}", **fields)
        for video_id in video_ids:
            link, _ = SongLink.objects.get_or_create(url=f"https://youtu.be/{video_id}")
            link.songs.add(song)
        return song

    def run_command(self, *args):
        self.stdout = StringIO()
        self.stderr = StringIO()
        call_command("playlist", *args, stdout=self.stdout, stderr=self.stderr)

    def added_videos(self):
        return [c.args[2] for c in self.mock_add.call_args_list]

    def added_playlists(self):
        return [c.args[1] for c in self.mock_add.call_args_list]

    def test_adds_oldest_upload_first_to_playlist_of_the_year(self):
        self.create_song("ccccccccccc", upload_time=timezone_aware(2020, 1, 1))
        self.create_song("bbbbbbbbbbb", upload_time=timezone_aware(2019, 12, 31))
        self.create_song("aaaaaaaaaaa", upload_time=timezone_aware(2019, 1, 1))

        self.run_command()

        self.assertEqual(self.added_videos(), ["aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"])
        self.assertEqual(self.added_playlists(), ["playlist2019", "playlist2019", "playlist2020"])
        self.assertIn("3本を追加しました。未追加の曲は残り0曲です", self.stdout.getvalue())
        self.mock_api_key_service.assert_not_called()
        self.mock_send_discord.assert_not_called()

    def test_year_is_of_the_added_video_in_japan_time(self):
        # 曲の投稿日時（複数の動画では最も新しい日時）ではなく、追加する動画の投稿日時の年に追加する
        self.create_song("aaaaaaaaaaa", upload_time=timezone_aware(2020, 6, 1))
        # 投稿日時が未登録の曲は、動画の投稿日時で分かる
        self.create_song("bbbbbbbbbbb", upload_time=None)
        self.mock_api.side_effect = batch_api(YOUTUBE_INFO, overrides={
            "aaaaaaaaaaa": {**YOUTUBE_INFO, "upload_time": datetime(2019, 6, 1, tzinfo=dt_timezone.utc)},
            # 日本時間では2020年
            "bbbbbbbbbbb": {**YOUTUBE_INFO, "upload_time": datetime(2019, 12, 31, 15, tzinfo=dt_timezone.utc)},
        })

        self.run_command()

        # aは曲の投稿日時、投稿日時が未登録のbは動画の投稿日時で並べる
        self.assertEqual(self.added_videos(), ["bbbbbbbbbbb", "aaaaaaaaaaa"])
        self.assertEqual(self.added_playlists(), ["playlist2020", "playlist2019"])

    def test_reuploaded_song_is_ordered_by_the_added_video(self):
        # 曲の投稿日時は最も新しい動画（2020年）だが、追加するのは最初に登録した2019年1月の動画
        self.create_song("oldoldoldol", "newnewnewne", upload_time=timezone_aware(2020, 3, 1))
        self.create_song("bbbbbbbbbbb", upload_time=timezone_aware(2019, 6, 1))
        self.mock_api.side_effect = batch_api(YOUTUBE_INFO, overrides={
            "oldoldoldol": {**YOUTUBE_INFO, "upload_time": timezone_aware(2019, 1, 1)},
            "newnewnewne": {**YOUTUBE_INFO, "upload_time": timezone_aware(2020, 3, 1)},
        })

        self.run_command()

        self.assertEqual(self.added_videos(), ["oldoldoldol", "bbbbbbbbbbb"])
        # 並べる前に確認するのは、投稿日時が確定しない曲の動画だけ
        self.assertEqual(self.mock_api.call_args_list[0], call(["oldoldoldol", "newnewnewne"]))

    def test_order_uses_the_first_registered_video_even_if_not_oldest(self):
        self.create_song("newnewnewne", "oldoldoldol", upload_time=timezone_aware(2020, 3, 1))
        self.create_song("bbbbbbbbbbb", upload_time=timezone_aware(2019, 6, 1))
        self.mock_api.side_effect = batch_api(YOUTUBE_INFO, overrides={
            "newnewnewne": {**YOUTUBE_INFO, "upload_time": timezone_aware(2020, 3, 1)},
            "oldoldoldol": {**YOUTUBE_INFO, "upload_time": timezone_aware(2019, 1, 1)},
        })

        self.run_command()

        self.assertEqual(self.added_videos(), ["bbbbbbbbbbb", "newnewnewne"])

    def test_song_of_unknown_year_is_skipped(self):
        song = self.create_song("aaaaaaaaaaa", upload_time=None)
        self.mock_api.side_effect = batch_api(
            YOUTUBE_INFO, video_errors={"aaaaaaaaaaa": YoutubeApiError(YOUTUBE_API_ERROR_MESSAGE)}
        )

        self.run_command()

        self.mock_add.assert_not_called()
        self.assertIn(f"投稿日時が分からないためスキップしました（song_id：{song.id}）", self.stdout.getvalue())

    def test_video_older_than_playlists_is_skipped_without_notice(self):
        song = self.create_song("aaaaaaaaaaa", upload_time=timezone_aware(2018, 1, 1))
        self.create_song("bbbbbbbbbbb")

        self.run_command()

        self.assertEqual(self.added_videos(), ["bbbbbbbbbbb"])
        self.assertIn(f"2018年の再生リストが無いためスキップしました（song_id：{song.id}）", self.stdout.getvalue())
        self.mock_send_discord.assert_not_called()

    def test_year_newer_than_playlists_is_error_after_adding_others(self):
        self.create_song("aaaaaaaaaaa")
        self.create_song("bbbbbbbbbbb", upload_time=timezone_aware(2021, 1, 1))
        self.create_song("ccccccccccc", upload_time=timezone_aware(2021, 2, 1))

        with self.assertRaises(CommandError):
            self.run_command()

        self.assertEqual(self.added_videos(), ["aaaaaaaaaaa"])
        self.assertEqual(self.mock_send_discord.call_args.args[1].count("2021年の再生リストがありません"), 1)

    def test_adds_only_target_songs(self):
        self.create_song("aaaaaaaaaaa")
        self.create_song("jjjjjjjjjjj", is_joke=True, is_draft=True)
        self.create_song("ccccccccccc", category="cover")
        self.create_song("xxxxxxxxxxx", is_subeana=False)
        self.create_song("ddddddddddd", is_deleted=True)
        self.create_song("lllllllllll", is_limited=True)
        self.create_song("rrrrrrrrrrr", is_removed=True)
        no_youtube = self.create_song()
        SongLink.objects.create(url="https://nico.ms/sm1").songs.add(no_youtube)

        self.run_command()

        self.assertEqual(self.added_videos(), ["aaaaaaaaaaa", "jjjjjjjjjjj"])
        self.assertIn("対象の曲：2曲（追加済み0曲、未追加2曲）", self.stdout.getvalue())

    def test_skips_song_whose_video_is_in_any_playlist(self):
        self.playlists["playlist2019"] = {"aaaaaaaaaaa"}
        self.playlists["playlist2020"] = {"ccccccccccc"}
        self.create_song("aaaaaaaaaaa")
        # 2本目の動画が追加済みの曲は、1本目を追加しない
        self.create_song("bbbbbbbbbbb", "ccccccccccc")
        self.create_song("ddddddddddd")

        self.run_command()

        self.assertEqual(self.added_videos(), ["ddddddddddd"])
        self.assertIn("対象の曲：3曲（追加済み2曲、未追加1曲）", self.stdout.getvalue())

    def test_adds_50_videos_a_run_and_continues_from_playlist(self):
        for i in range(51):
            self.create_song(f"video{i:06d}")
        self.mock_add.side_effect = lambda youtube, playlist_id, video_id: self.playlists[playlist_id].add(video_id)

        self.run_command()
        self.assertEqual(self.added_videos(), [f"video{i:06d}" for i in range(50)])
        self.assertIn("未追加の曲は残り1曲です", self.stdout.getvalue())

        self.mock_add.reset_mock()
        self.run_command()
        self.assertEqual(self.added_videos(), ["video000050"])
        self.assertIn("対象の曲：51曲（追加済み50曲、未追加1曲）", self.stdout.getvalue())

    def test_limit_option_and_checks_only_needed_videos(self):
        self.patch("YOUTUBE_API_MAX_IDS", 2)
        for video_id in ["aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"]:
            self.create_song(video_id)

        self.run_command("--limit", "2")

        self.assertEqual(self.added_videos(), ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.mock_api.assert_called_once_with(["aaaaaaaaaaa", "bbbbbbbbbbb"])

    def test_limit_less_than_1_is_error(self):
        with self.assertRaises(CommandError):
            self.run_command("--limit", "0")
        self.mock_add.assert_not_called()

    def test_unavailable_video_is_not_added(self):
        self.create_song("aaaaaaaaaaa")
        self.create_song("bbbbbbbbbbb", "ccccccccccc")
        self.create_song("ddddddddddd")
        self.mock_api.side_effect = batch_api(
            YOUTUBE_INFO,
            overrides={"aaaaaaaaaaa": {}, "bbbbbbbbbbb": {}},
            # 情報を解析できなくても動画は存在するため追加する
            video_errors={"ddddddddddd": YoutubeApiError(YOUTUBE_API_ERROR_MESSAGE)},
        )

        self.run_command()

        self.assertEqual(self.added_videos(), ["ccccccccccc", "ddddddddddd"])
        self.assertIn("未追加の曲は残り1曲です", self.stdout.getvalue())

    def test_shared_video_is_added_once(self):
        self.create_song("aaaaaaaaaaa")
        self.create_song("aaaaaaaaaaa", "bbbbbbbbbbb")

        self.run_command()

        self.assertEqual(self.added_videos(), ["aaaaaaaaaaa"])
        self.assertIn("1本を追加しました。未追加の曲は残り0曲です", self.stdout.getvalue())

    def test_dry_run_does_not_add(self):
        song = self.create_song("aaaaaaaaaaa")

        self.run_command("--dry-run")

        self.mock_add.assert_not_called()
        self.mock_api_key_service.assert_not_called()
        self.assertIn(f"song_id：{song.id} 2019年 https://youtu.be/aaaaaaaaaaa", self.stdout.getvalue())
        self.assertIn("（dry-run）1本を追加します", self.stdout.getvalue())

    def test_dry_run_without_oauth_uses_api_key(self):
        self.create_song("aaaaaaaaaaa")
        self.mock_oauth_service.side_effect = YoutubeApiUnavailableError("設定されていません")

        self.run_command("--dry-run")

        self.mock_api_key_service.assert_called_once_with()
        self.assertIn("（dry-run）1本を追加します", self.stdout.getvalue())

    def test_listing_failure_adds_nothing(self):
        self.create_song("aaaaaaaaaaa")
        self.mock_list.side_effect = YoutubeApiError(YOUTUBE_API_ERROR_MESSAGE)

        with self.assertRaises(CommandError):
            self.run_command()

        self.mock_add.assert_not_called()
        self.assertIn(YOUTUBE_API_ERROR_MESSAGE, self.mock_send_discord.call_args.args[1])
        self.assertIn("2019年の再生リストを読み取れません", self.mock_send_discord.call_args.args[1])

    def test_availability_check_failure_adds_nothing(self):
        self.create_song("aaaaaaaaaaa")
        self.mock_api.side_effect = YoutubeApiError(YOUTUBE_API_ERROR_MESSAGE)

        with self.assertRaises(CommandError):
            self.run_command()

        self.mock_add.assert_not_called()
        self.mock_send_discord.assert_called_once()

    def test_failure_of_one_video_continues_with_next(self):
        failed_song = self.create_song("aaaaaaaaaaa")
        self.create_song("bbbbbbbbbbb")
        self.mock_add.side_effect = [YoutubeApiError(YOUTUBE_API_ERROR_MESSAGE), None]

        self.run_command()

        self.assertEqual(self.added_videos(), ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.assertIn(f"song_id：{failed_song.id}", self.stderr.getvalue())
        self.assertIn("1本を追加しました。未追加の曲は残り1曲です", self.stdout.getvalue())
        self.mock_send_discord.assert_not_called()

    def test_stops_after_too_many_failures(self):
        self.patch("MAX_FAILURES", 2)
        for video_id in ["aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"]:
            self.create_song(video_id)
        self.mock_add.side_effect = YoutubeApiError(YOUTUBE_API_ERROR_MESSAGE)

        with self.assertRaises(CommandError):
            self.run_command()

        self.assertEqual(self.added_videos(), ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.assertIn("2回失敗しました", self.mock_send_discord.call_args.args[1])

    def test_unavailable_error_stops_immediately(self):
        for video_id in ["aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"]:
            self.create_song(video_id)
        self.mock_add.side_effect = [None, YoutubeApiUnavailableError("クォータを超過しました")]

        with self.assertRaises(CommandError):
            self.run_command()

        self.assertEqual(self.added_videos(), ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.assertIn("1本を追加しました。未追加の曲は残り2曲です", self.stdout.getvalue())
        self.assertIn("クォータを超過しました", self.mock_send_discord.call_args.args[1])

    def test_full_playlist_skips_the_year_and_continues_other_years(self):
        self.create_song("aaaaaaaaaaa")
        self.create_song("bbbbbbbbbbb")
        self.create_song("ccccccccccc", upload_time=timezone_aware(2020, 1, 1))

        def add(youtube, playlist_id, video_id):
            if playlist_id == "playlist2019":
                raise PlaylistFullError("満杯")

        self.mock_add.side_effect = add

        with self.assertRaises(CommandError):
            self.run_command()

        # 満杯と分かった年の曲は、呼び出さずにスキップする
        self.assertEqual(self.added_videos(), ["aaaaaaaaaaa", "ccccccccccc"])
        self.assertIn("1本を追加しました。未追加の曲は残り2曲です", self.stdout.getvalue())
        self.assertIn("2019年の再生リストが満杯です", self.mock_send_discord.call_args.args[1])


@override_settings(
    YOUTUBE_OAUTH_CLIENT_ID="", YOUTUBE_OAUTH_CLIENT_SECRET="", YOUTUBE_OAUTH_REFRESH_TOKEN=""
)
class PlaylistCommandWithoutOAuthTest(TestCase):
    """OAuthの認証情報が無い環境での playlist コマンドのテスト"""

    @patch("subekashi.lib.youtube_playlist.build")
    @patch("subekashi.management.commands.playlist.send_discord")
    def test_stops_without_calling_api(self, mock_send_discord, mock_build):
        with self.assertRaisesMessage(CommandError, "YOUTUBE_OAUTH_REFRESH_TOKENが設定されていません"):
            call_command("playlist", stdout=StringIO())

        mock_build.assert_not_called()
        mock_send_discord.assert_called_once()


@override_settings(
    YOUTUBE_OAUTH_CLIENT_ID="dummy-client-id",
    YOUTUBE_OAUTH_CLIENT_SECRET="dummy-client-secret",
    YOUTUBE_OAUTH_REFRESH_TOKEN="dummy-refresh-token",
)
@patch("subekashi.management.commands.playlist.SUBEANA_PLAYLIST_IDS", {2019: "playlist2019", 2020: "playlist2020"})
@patch("subekashi.management.commands.playlist.sleep")
@patch("subekashi.lib.youtube.YOUTUBE_API_KEY", "dummy-key")
class PlaylistCommandFlowTest(TestCase):
    """YouTube Data APIのクライアントだけをモックした playlist コマンドの結合テスト"""

    CAPACITY = 2
    VIDEO_DATES = {
        "video000001": "2019-01-01T00:00:00Z",
        "video000002": "2019-02-01T00:00:00Z",
        "video000003": "2019-03-01T00:00:00Z",
        "video000004": "2020-01-01T00:00:00Z",
    }

    def setUp(self):
        self.playlists = {"playlist2019": [], "playlist2020": []}

        playlist_build = patch("subekashi.lib.youtube_playlist.build").start()
        items = playlist_build.return_value.playlistItems.return_value
        items.list.side_effect = self.list_items
        items.insert.side_effect = self.insert_item

        video_build = patch("subekashi.lib.youtube.build").start()
        video_build.return_value.videos.return_value.list.side_effect = self.list_videos
        self.addCleanup(patch.stopall)

        for i, video_id in enumerate(self.VIDEO_DATES, start=1):
            song = Song.objects.create(title=f"再生リスト曲{i}", upload_time=timezone_aware(2019, 1, i))
            SongLink.objects.create(url=f"https://youtu.be/{video_id}").songs.add(song)

    def list_items(self, **kwargs):
        video_ids = self.playlists[kwargs["playlistId"]]
        response = {"items": [{"contentDetails": {"videoId": video_id}} for video_id in video_ids]}
        return MagicMock(execute=MagicMock(return_value=response))

    def insert_item(self, part, body):
        playlist = self.playlists[body["snippet"]["playlistId"]]
        if len(playlist) >= self.CAPACITY:
            error = make_http_error(403, ["playlistContainsMaximumNumberOfVideos"])
            return MagicMock(execute=MagicMock(side_effect=error))
        playlist.append(body["snippet"]["resourceId"]["videoId"])
        return MagicMock(execute=MagicMock(return_value={}))

    def list_videos(self, part, id):
        response = {"items": [
            make_item(video_id, publishedAt=self.VIDEO_DATES[video_id]) for video_id in id.split(",")
        ]}
        return MagicMock(execute=MagicMock(return_value=response))

    @patch("subekashi.management.commands.playlist.send_discord")
    def test_continues_next_day_and_keeps_adding_other_years(self, mock_send_discord, mock_sleep):
        call_command("playlist", "--limit", "1", stdout=StringIO())
        self.assertEqual(self.playlists, {"playlist2019": ["video000001"], "playlist2020": []})

        stdout = StringIO()
        with self.assertRaisesMessage(CommandError, "2019年の再生リストが満杯です"):
            call_command("playlist", stdout=stdout)

        self.assertEqual(
            self.playlists, {"playlist2019": ["video000001", "video000002"], "playlist2020": ["video000004"]}
        )
        self.assertIn("2本を追加しました。未追加の曲は残り1曲です", stdout.getvalue())
        mock_send_discord.assert_called_once()
