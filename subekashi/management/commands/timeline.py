from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from config.settings import ROOT_URL
from config.local_settings import ERROR_DISCORD_URL
from subekashi.lib.discord import send_discord
from subekashi.lib.timeline import FIRST_YEAR, TimelineError, get_sheet_title, get_timeline, get_timeline_url
from subekashi.lib.timeline_import import import_timeline
from collections import Counter
from dataclasses import asdict
from urllib.parse import urlparse
import json
import re


YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
URL_PATTERN = re.compile(r"https?://\S+")

# url.txtに保存する対象のカテゴリ
URL_TARGET_CATEGORIES = {"曲", "DSC", "逆再生枠"}


# カテゴリ列が「曲」「DSC」「逆再生枠」の行のURL列・URL2列から、YouTubeのURLだけを取り出す（重複は最初の1件に絞る）
def extract_youtube_urls(rows):
    urls = []
    for row in rows:
        if row.category not in URL_TARGET_CATEGORIES:
            continue
        for cell in row.urls:
            # 1つのセルに複数のURLが入っていても拾えるよう、正規表現で切り出す
            for url in URL_PATTERN.findall(cell):
                if urlparse(url).hostname in YOUTUBE_HOSTS:
                    urls.append(url)
    return list(dict.fromkeys(urls))


class Command(BaseCommand):
    help = "すべあな界隈年表（Googleスプレッドシート）の2018年〜今年のシートを読み取り、曲を登録・更新する。yearオプションを加えることでその年のシートのみを読み取る"

    def handle(self, *args, **options):
        # サーバーOSのタイムゾーン（本番はUTC）によらず、日本時間の今年までを対象にする
        this_year = timezone.localtime(timezone.now()).year
        years = options["year"] or list(range(FIRST_YEAR, this_year + 1))

        # PythonAnywhereのtasksで失敗を検知できるよう、CommandErrorを送出して0以外の終了コードで終える
        try:
            timeline = get_timeline(years)
        except TimelineError as e:
            message = f"{e}。timelineコマンドの処理を打ち切りました"
            send_discord(ERROR_DISCORD_URL, message)
            raise CommandError(message) from None

        for year in years:
            if year not in timeline:
                self.stderr.write(self.style.WARNING(f"{get_sheet_title(year)}のシートがありません"))

        if options["urls"]:
            self.write_url_file(timeline)

        if options["json"]:
            rows = [asdict(row) for rows in timeline.values() for row in rows]
            self.stdout.write(json.dumps(rows, ensure_ascii=False, indent=2, default=str))
            return

        for year, rows in timeline.items():
            self.stdout.write(f"{get_sheet_title(year)}：{len(rows)}件")

        rows = [row for rows in timeline.values() for row in rows]
        # ERROR_DISCORD_URLは公開チャンネルのため、DBのエラーなどの詳細は送らず、例外のクラス名のみを通知する
        # 詳細はトレースバックとしてtasksのログに残る。保存済みの行は、次回の実行では変更なしになる
        try:
            if options["dry_run"]:
                with transaction.atomic():
                    result = import_timeline(rows)
                    transaction.set_rollback(True)
            else:
                result = import_timeline(rows)
        except Exception as e:
            send_discord(ERROR_DISCORD_URL, f"曲の登録・更新中にエラーが発生しました（{type(e).__name__}）。timelineコマンドの処理を打ち切りました")
            raise

        self.write_result(result, options["verbosity"], options["dry_run"])

    # URL列・URL2列のYouTubeのURLを、改行区切りでurl.txtに保存する
    def write_url_file(self, timeline):
        urls = extract_youtube_urls([row for rows in timeline.values() for row in rows])
        with open("url.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(urls) + "\n" if urls else "")
        self.stdout.write(f"url.txt：YouTubeのURLを{len(urls)}件保存しました")

    def write_result(self, result, verbosity, dry_run):
        for song in result.created:
            self.stdout.write(f"{song.title}を新規作成（{ROOT_URL}/songs/{song.id}）")
        for song, history in result.updated:
            self.stdout.write(f"{history.title}（{ROOT_URL}/songs/{song.id}）")
        if verbosity >= 2:
            for row, reason in result.skipped:
                self.stdout.write(f"スキップ：{get_sheet_title(row.year)}{row.row}行目 {row.title}（{reason}）")

        for category, count in Counter(row.category for row in result.unknown_categories).items():
            self.stderr.write(self.style.WARNING(
                f"カテゴリ「{category}」の{count}行は、登録・更新するかが決まっていないためスキップしました"
            ))

        # 年表の同名の別の開催が同じプレラになっていないかの確認（#1381）。付け終わった曲は警告を繰り返さないため、通知は1回で済む
        # ERROR_DISCORD_URLは公開チャンネルのため、年表（公開）の情報だけを送る。dry-runでは通知しない
        for warning in result.prush_gap_warnings:
            message = self.get_prush_gap_message(warning)
            self.stderr.write(self.style.WARNING(message))
            if not dry_run:
                send_discord(ERROR_DISCORD_URL, message)

        self.stdout.write(self.style.SUCCESS(
            f"{'（dry-run）' if dry_run else ''}新規作成：{len(result.created)}件、更新：{len(result.updated)}件、"
            f"変更なし：{result.unchanged}件、ロックのためスキップ：{result.lock}件、"
            f"対象外のカテゴリ：{result.excluded}件、スキップ：{len(result.skipped)}件"
        ))
        for reason, count in Counter(reason for _, reason in result.skipped).most_common():
            self.stdout.write(f"  {reason}：{count}件")

    def get_prush_gap_message(self, warning):
        row = warning.row
        days = (row.date - warning.prush_date).days
        message = (
            f"プレラ「{warning.prush_name}」（{warning.prush_date}から）に、{days}日離れた行の曲を{warning.count}件付けました"
            f"（最初の行：{get_sheet_title(row.year)}{row.row}行目、{row.date}）。"
            "年表の別の開催が同じ名前になっていないか確認し、そうならPREMIERE_RUSH_RENAMESに読み替えを追加してください"
        )
        url = get_timeline_url(row.sheet_id, row.row) if row.sheet_id is not None else None
        return f"{message}\n{url}" if url else message

    def add_arguments(self, parser):
        parser.add_argument("-y", "--year", nargs="+", type=int, help="読み取る年（複数指定可）")
        parser.add_argument("--json", action="store_true", help="読み取った行をJSONで出力する（曲の登録・更新はしない）")
        parser.add_argument("--dry-run", action="store_true", help="曲の登録・更新の結果を出力するが、DBには保存しない")
        parser.add_argument("--urls", action="store_true", help="URL列・URL2列のYouTubeのURLを、改行区切りでurl.txtに保存する")