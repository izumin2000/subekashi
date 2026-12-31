"""
lib/youtube_playlist.py のテスト（YouTube Data APIはモック化、#1372）

OAuth・APIキーでのサービスの作成、再生リストの動画IDの取得（全ページを取得し、途中で失敗したら一部を返さないこと）、
動画の追加、APIのエラーを「満杯」「以降も失敗し続ける」「その動画だけの失敗」に分ける処理を検証する。
"""
import socket
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings
from google.auth.exceptions import RefreshError

from subekashi.lib.youtube import YoutubeApiError, YoutubeApiUnavailableError
from subekashi.lib.youtube_playlist import (
    PlaylistFullError,
    add_playlist_item,
    get_api_key_service,
    get_oauth_service,
    get_playlist_video_ids,
    to_api_error,
)
from subekashi.tests.test_lib_youtube import make_http_error

OAUTH_SETTINGS = {
    "YOUTUBE_OAUTH_CLIENT_ID": "dummy-client-id",
    "YOUTUBE_OAUTH_CLIENT_SECRET": "dummy-client-secret",
    "YOUTUBE_OAUTH_REFRESH_TOKEN": "dummy-refresh-token",
}


@patch("subekashi.lib.youtube_playlist.build")
class GetServiceTest(SimpleTestCase):
    @override_settings(**OAUTH_SETTINGS)
    def test_oauth_service_uses_refresh_token(self, mock_build):
        get_oauth_service()

        credentials = mock_build.call_args.kwargs["credentials"]
        self.assertEqual(credentials.refresh_token, "dummy-refresh-token")
        self.assertEqual(credentials.client_id, "dummy-client-id")
        self.assertEqual(credentials.client_secret, "dummy-client-secret")

    def test_oauth_service_requires_all_settings(self, mock_build):
        for name in OAUTH_SETTINGS:
            with self.subTest(name=name), override_settings(**{**OAUTH_SETTINGS, name: ""}):
                with self.assertRaises(YoutubeApiUnavailableError):
                    get_oauth_service()
        mock_build.assert_not_called()

    @override_settings(YOUTUBE_API_KEY="dummy-key")
    def test_api_key_service_uses_api_key(self, mock_build):
        get_api_key_service()
        self.assertEqual(mock_build.call_args.kwargs["developerKey"], "dummy-key")

    @override_settings(YOUTUBE_API_KEY="")
    def test_api_key_service_requires_api_key(self, mock_build):
        with self.assertRaises(YoutubeApiUnavailableError):
            get_api_key_service()
        mock_build.assert_not_called()


class GetPlaylistVideoIdsTest(SimpleTestCase):
    def make_page(self, video_ids, next_page_token=None):
        page = {"items": [{"contentDetails": {"videoId": video_id}} for video_id in video_ids]}
        if next_page_token:
            page["nextPageToken"] = next_page_token
        return page

    def test_collects_video_ids_from_all_pages(self):
        youtube = MagicMock()
        youtube.playlistItems.return_value.list.return_value.execute.side_effect = [
            self.make_page(["aaaaaaaaaaa", "bbbbbbbbbbb"], "page2"),
            self.make_page(["ccccccccccc"]),
        ]

        video_ids = get_playlist_video_ids(youtube, "playlist")

        self.assertEqual(video_ids, {"aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"})
        page_tokens = [c.kwargs["pageToken"] for c in youtube.playlistItems.return_value.list.call_args_list]
        self.assertEqual(page_tokens, [None, "page2"])

    def test_empty_playlist(self):
        youtube = MagicMock()
        youtube.playlistItems.return_value.list.return_value.execute.return_value = {"items": []}
        self.assertEqual(get_playlist_video_ids(youtube, "playlist"), set())

    def test_failure_in_the_middle_raises_instead_of_returning_partial_ids(self):
        youtube = MagicMock()
        youtube.playlistItems.return_value.list.return_value.execute.side_effect = [
            self.make_page(["aaaaaaaaaaa"], "page2"),
            make_http_error(500, ["backendError"]),
        ]

        with self.assertRaises(YoutubeApiError):
            get_playlist_video_ids(youtube, "playlist")


class AddPlaylistItemTest(SimpleTestCase):
    def test_inserts_video_to_playlist(self):
        youtube = MagicMock()

        add_playlist_item(youtube, "playlist", "aaaaaaaaaaa")

        youtube.playlistItems.return_value.insert.assert_called_once_with(part="snippet", body={
            "snippet": {
                "playlistId": "playlist",
                "resourceId": {"kind": "youtube#video", "videoId": "aaaaaaaaaaa"},
            }
        })

    def test_failure_raises_youtube_api_error_without_chaining(self):
        youtube = MagicMock()
        youtube.playlistItems.return_value.insert.return_value.execute.side_effect = make_http_error(404, ["videoNotFound"])

        with self.assertRaises(YoutubeApiError) as context:
            add_playlist_item(youtube, "playlist", "aaaaaaaaaaa")

        self.assertIsNone(context.exception.__cause__)
        self.assertTrue(context.exception.__suppress_context__)


class ToApiErrorTest(SimpleTestCase):
    def test_full_playlist(self):
        error = to_api_error(make_http_error(403, ["playlistContainsMaximumNumberOfVideos"]))
        self.assertIs(type(error), PlaylistFullError)

    def test_errors_that_keep_failing(self):
        errors = [
            make_http_error(403, ["quotaExceeded"]),
            make_http_error(403, ["rateLimitExceeded"]),
            make_http_error(400, [], detail_reasons=["API_KEY_INVALID"]),
            make_http_error(401, ["authError"]),
            make_http_error(401, []),
            make_http_error(403, ["playlistItemsNotAccessible"]),
            make_http_error(404, ["playlistNotFound"]),
            RefreshError("invalid_grant: dummy-refresh-token"),
        ]
        for error in errors:
            with self.subTest(error=error):
                self.assertIsInstance(to_api_error(error), YoutubeApiUnavailableError)

    def test_errors_of_one_video(self):
        errors = [
            make_http_error(404, ["videoNotFound"]),
            make_http_error(409, ["SERVICE_UNAVAILABLE"]),
            make_http_error(500, []),
            socket.timeout(),
        ]
        for error in errors:
            with self.subTest(error=error):
                self.assertIs(type(to_api_error(error)), YoutubeApiError)

    def test_message_does_not_contain_credentials(self):
        self.assertNotIn("dummy-key", str(to_api_error(make_http_error(403, ["quotaExceeded"]))))
        self.assertNotIn("dummy-refresh-token", str(to_api_error(RefreshError("dummy-refresh-token"))))
        self.assertNotIn("dummy-secret", str(to_api_error(ValueError("dummy-secret"))))
