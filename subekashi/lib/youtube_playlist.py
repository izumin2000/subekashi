from django.conf import settings
from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from subekashi.lib.youtube import (
    CONFIG_ERROR_REASONS,
    QUOTA_EXCEEDED_REASONS,
    YoutubeApiError,
    YoutubeApiUnavailableError,
    get_error_reasons,
)

YOUTUBE_SCOPES = ["https://www.googleapis.com/auth/youtube"]
TOKEN_URI = "https://oauth2.googleapis.com/token"

# 追加する動画を変えても失敗し続ける理由
UNAVAILABLE_REASONS = QUOTA_EXCEEDED_REASONS | CONFIG_ERROR_REASONS | {
    "authError",
    "channelClosed",
    "channelSuspended",
    "insufficientPermissions",
    "playlistForbidden",
    "playlistItemsNotAccessible",
    "playlistNotFound",
    "rateLimitExceeded",
    "youtubeSignupRequired",
}


class PlaylistFullError(YoutubeApiError):
    pass


# 再生リストの変更にはAPIキーではなく、再生リストを持つチャンネルのOAuth認証が必要
def get_oauth_service():
    client_id = getattr(settings, "YOUTUBE_OAUTH_CLIENT_ID", "")
    client_secret = getattr(settings, "YOUTUBE_OAUTH_CLIENT_SECRET", "")
    refresh_token = getattr(settings, "YOUTUBE_OAUTH_REFRESH_TOKEN", "")
    if not (client_id and client_secret and refresh_token):
        raise YoutubeApiUnavailableError(
            "YOUTUBE_OAUTH_CLIENT_ID・YOUTUBE_OAUTH_CLIENT_SECRET・YOUTUBE_OAUTH_REFRESH_TOKENが設定されていません"
        )

    credentials = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=TOKEN_URI,
        client_id=client_id,
        client_secret=client_secret,
        scopes=YOUTUBE_SCOPES,
    )
    return build("youtube", "v3", credentials=credentials, cache_discovery=False)


# 公開されている再生リストの読み取りのみできる
def get_api_key_service():
    api_key = getattr(settings, "YOUTUBE_API_KEY", "")
    if not api_key:
        raise YoutubeApiUnavailableError("YOUTUBE_API_KEYが設定されていません")
    return build("youtube", "v3", developerKey=api_key, cache_discovery=False)


# 元の例外の文字列にはAPIキーを含むURLや認証情報が入り得るため、メッセージには含めない
def to_api_error(error):
    if isinstance(error, RefreshError):
        return YoutubeApiUnavailableError("YouTubeの認証に失敗しました。リフレッシュトークンを確認してください")
    if not isinstance(error, HttpError):
        return YoutubeApiError(f"YouTube Data APIの呼び出しに失敗しました（{type(error).__name__}）")

    reasons = get_error_reasons(error)
    detail = " ".join([f"HTTP {error.status_code}", *reasons])
    message = f"YouTube Data APIの呼び出しに失敗しました（{detail}）"
    if "playlistContainsMaximumNumberOfVideos" in reasons:
        return PlaylistFullError(message)
    if error.status_code == 401 or any(reason in UNAVAILABLE_REASONS or reason.startswith("API_KEY_") for reason in reasons):
        return YoutubeApiUnavailableError(message)
    return YoutubeApiError(message)


# 再生リストにある全ての動画の動画IDを返す
# 途中で失敗した場合に一部だけを返すと同じ動画を追加し直してしまうため、例外を送出する
def get_playlist_video_ids(youtube, playlist_id):
    video_ids = set()
    page_token = None
    while True:
        try:
            response = youtube.playlistItems().list(
                part="contentDetails", playlistId=playlist_id, maxResults=50, pageToken=page_token
            ).execute()
            video_ids.update(item["contentDetails"]["videoId"] for item in response.get("items", []))
            page_token = response.get("nextPageToken")
        except Exception as e:
            raise to_api_error(e) from None

        if not page_token:
            return video_ids


# 再生リストの末尾に動画を追加する。1回で50ユニットのクォータを消費する
def add_playlist_item(youtube, playlist_id, video_id):
    body = {
        "snippet": {
            "playlistId": playlist_id,
            "resourceId": {"kind": "youtube#video", "videoId": video_id},
        }
    }
    try:
        youtube.playlistItems().insert(part="snippet", body=body).execute()
    except Exception as e:
        raise to_api_error(e) from None
