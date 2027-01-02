from django.core.management.base import BaseCommand, CommandError
from django.db.models import Prefetch
from django.utils import timezone
from config.local_settings import ERROR_DISCORD_URL
from subekashi.constants.constants import SUBEANA_PLAYLIST_IDS
from subekashi.lib.discord import send_discord
from subekashi.lib.url import get_youtube_id, is_youtube_url
from subekashi.lib.youtube import (
    YOUTUBE_API_MAX_IDS,
    YoutubeApiError,
    YoutubeApiUnavailableError,
    get_youtube_api_batch,
)
from subekashi.lib.youtube_playlist import (
    PlaylistFullError,
    add_playlist_item,
    get_api_key_service,
    get_oauth_service,
    get_playlist_video_ids,
)
from subekashi.models import Song, SongLink
from time import sleep


DAILY_LIMIT = 50

# 動画1本の追加の失敗は次の動画に進むが、この回数に達したら打ち切る
MAX_FAILURES = 10


class Command(BaseCommand):
    help = (
        "カテゴリが曲のすべあな界隈曲の動画を、投稿年ごとのYouTubeの再生リストに追加する。"
        f"再生リストに無い曲の動画を、追加する動画の投稿日時の古い順に1回の実行で{DAILY_LIMIT}本まで追加する（1日1回の実行を想定）"
    )

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=DAILY_LIMIT, help="追加する動画の本数の上限")
        parser.add_argument(
            "--dry-run", action="store_true",
            help="再生リストに追加せず、追加する動画を表示する（OAuthの設定が無ければYOUTUBE_API_KEYを使い、公開の再生リストのみ読める）",
        )

    def handle(self, *args, **options):
        limit = options["limit"]
        dry_run = options["dry_run"]
        if limit < 1:
            raise CommandError("--limitには1以上を指定してください")

        # どこまで追加したかはDBに持たず、再生リストにある動画から判断する
        try:
            youtube = self.get_service(dry_run)
        except YoutubeApiError as e:
            self.abort(e)

        added_ids = set()
        for year, playlist_id in SUBEANA_PLAYLIST_IDS.items():
            try:
                added_ids |= get_playlist_video_ids(youtube, playlist_id)
            except YoutubeApiError as e:
                self.abort(f"{year}年の再生リストを読み取れません。{e}")

        songs = self.get_target_songs()
        pending = [song for song in songs if added_ids.isdisjoint(song.video_ids)]
        self.stdout.write(f"対象の曲：{len(songs)}曲（追加済み{len(songs) - len(pending)}曲、未追加{len(pending)}曲）")

        count, errors = self.add_videos(youtube, pending, added_ids, limit, dry_run)

        remaining = sum(1 for song in pending if added_ids.isdisjoint(song.video_ids))
        result = f"{count}本を追加しました" if not dry_run else f"（dry-run）{count}本を追加します"
        self.stdout.write(self.style.SUCCESS(f"{result}。未追加の曲は残り{remaining}曲です"))

        if errors:
            self.abort("。".join(errors))

    # dry-runはOAuthの設定が無い環境でも実行できる
    def get_service(self, dry_run):
        try:
            return get_oauth_service()
        except YoutubeApiUnavailableError:
            if not dry_run:
                raise
            return get_api_key_service()

    # ERROR_DISCORD_URLは公開チャンネルのため、エラーのメッセージには認証情報を含めない
    # PythonAnywhereのtasksで失敗を検知できるよう、CommandErrorを送出して0以外の終了コードで終える
    def abort(self, error):
        message = f"{error}。playlistコマンドの処理を打ち切りました"
        send_discord(ERROR_DISCORD_URL, message)
        raise CommandError(message) from None

    # YouTubeの動画がある追加の対象の曲を返す。動画IDのリストはvideo_idsに入れる
    # is_limitedは作者の要望で検索にヒットしないようにしている曲のため、再生リストにも追加しない
    def get_target_songs(self):
        songs = (
            Song.objects.filter(category="song", is_subeana=True, is_deleted=False, is_limited=False)
            .order_by("pk")
            .only("pk", "upload_time")
            .prefetch_related(Prefetch("links", queryset=SongLink.objects.order_by("pk")))
        )

        targets = []
        for song in songs:
            song.video_ids = [get_youtube_id(link.url) for link in song.links.all() if is_youtube_url(link.url)]
            if song.video_ids:
                targets.append(song)
        return targets

    # 公開されている動画のうち、最初に登録された動画を追加する
    def choose_video_id(self, song, upload_times):
        return next((video_id for video_id in song.video_ids if video_id in upload_times), None)

    # 追加する動画の投稿日時の古い順（不明な曲は最後）に並べる
    # 複数の動画がある曲のupload_timeは最も新しい動画の投稿日時で、追加する動画の投稿日時とは限らないためAPIで確認する
    # 動画が1本の曲のupload_timeはその動画の投稿日時のため、呼び出しを増やさずに使う
    def sort_by_video_upload_time(self, songs):
        uncertain = [song for song in songs if len(song.video_ids) > 1 or song.upload_time is None]
        upload_times = self.get_upload_times(
            list(dict.fromkeys(video_id for song in uncertain for video_id in song.video_ids))
        )

        def sort_key(song):
            upload_time = upload_times.get(self.choose_video_id(song, upload_times)) or song.upload_time
            return upload_time is None, upload_time, song.pk

        return sorted(songs, key=sort_key)

    # 公開されている動画がある曲の(song_id, 追加する動画ID, 動画の投稿日時)を、動画の投稿日時の古い順に返す
    # 追加に失敗する呼び出しもクォータを50ユニット消費するため、先に1ユニットで50本まとめて公開状況を確認する
    def iter_addable_videos(self, pending, added_ids):
        pending = self.sort_by_video_upload_time(pending)
        for i in range(0, len(pending), YOUTUBE_API_MAX_IDS):
            chunk = pending[i:i + YOUTUBE_API_MAX_IDS]
            upload_times = self.get_upload_times(
                list(dict.fromkeys(video_id for song in chunk for video_id in song.video_ids))
            )

            for song in chunk:
                # 先に追加した曲と動画を共有している曲は、追加済みになっている
                if not added_ids.isdisjoint(song.video_ids):
                    continue

                video_id = self.choose_video_id(song, upload_times)
                if video_id is None:
                    self.stdout.write(f"公開されている動画が無いためスキップしました（song_id：{song.pk}）")
                    continue
                yield song.pk, video_id, upload_times[video_id] or song.upload_time

    # 公開されている動画の{動画ID: 投稿日時（情報を解析できなければNone）}を返す
    def get_upload_times(self, video_ids):
        upload_times = {}
        for i in range(0, len(video_ids), YOUTUBE_API_MAX_IDS):
            chunk = video_ids[i:i + YOUTUBE_API_MAX_IDS]
            video_infos, _ = get_youtube_api_batch(chunk)
            for video_id in chunk:
                # 削除・非公開の動画の情報は{}になる。情報の解析に失敗した動画はvideo_infosに無いが、動画は存在する
                info = video_infos.get(video_id)
                if info != {}:
                    upload_times[video_id] = info["upload_time"] if info else None
        return upload_times

    # pendingの動画をlimit本まで追加し、(追加した本数, 対応が必要なエラーのメッセージのリスト)を返す
    def add_videos(self, youtube, pending, added_ids, limit, dry_run):
        count = 0
        failure_count = 0
        # 追加できる再生リストが無い年。同じ年の曲は呼び出さずにスキップし、他の年の曲の追加は続ける
        unavailable_years = {}

        try:
            for song_id, video_id, upload_time in self.iter_addable_videos(pending, added_ids):
                if upload_time is None:
                    self.stdout.write(f"投稿日時が分からないためスキップしました（song_id：{song_id}）")
                    continue

                year = timezone.localtime(upload_time).year
                if year in unavailable_years:
                    continue
                if year not in SUBEANA_PLAYLIST_IDS:
                    self.stdout.write(f"{year}年の再生リストが無いためスキップしました（song_id：{song_id}）")
                    # 最初の年より前の動画は追加しない。新しい年は再生リストを足す必要があるため通知する
                    if year > max(SUBEANA_PLAYLIST_IDS):
                        unavailable_years[year] = f"{year}年の再生リストがありません。SUBEANA_PLAYLIST_IDSに追加してください"
                    continue

                if not dry_run:
                    sleep(1)
                    try:
                        add_playlist_item(youtube, SUBEANA_PLAYLIST_IDS[year], video_id)
                    except YoutubeApiUnavailableError:
                        raise
                    except PlaylistFullError:
                        unavailable_years[year] = f"{year}年の再生リストが満杯です"
                        continue
                    except YoutubeApiError as e:
                        failure_count += 1
                        self.stderr.write(self.style.WARNING(f"{e}。追加をスキップしました（song_id：{song_id}）"))
                        if failure_count >= MAX_FAILURES:
                            raise YoutubeApiUnavailableError(f"動画の追加に{MAX_FAILURES}回失敗しました（直近：{e}）")
                        continue

                added_ids.add(video_id)
                count += 1
                self.stdout.write(f"song_id：{song_id} {year}年 https://youtu.be/{video_id}")
                if count >= limit:
                    break

        except YoutubeApiError as e:
            return count, [*unavailable_years.values(), str(e)]

        return count, list(unavailable_years.values())
