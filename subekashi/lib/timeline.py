from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from django.conf import settings
from subekashi.lib.youtube import get_error_reasons
from dataclasses import dataclass
from datetime import date
import re
import unicodedata


# すべあな界隈年表の読み取り・解析に失敗した
class TimelineError(Exception):
    pass


# 年ごとのシートがある最初の年
FIRST_YEAR = 2018

# 年ごとのシートの見出し。見出しが空の列は直前の列の続き（2つ目以降の解読URL・配信URL）
EXPECTED_HEADER = [
    "日付", "プ", "作品名/出来事", "作者", "バッジ", "カテゴリ", "モチーフ1", "モチーフ2", "URL", "URL2",
    "解読日", "解読URL", "", "", "歌詞", "配信", "配信2", "配信URL", "", "", "備考",
]

# プ列（プレラ）の列番号
PREMIERE_RUSH_COLUMN = 1

# 歌詞列（全て歌詞の所為です。の曲のページのURL）の列番号
LYRICS_COLUMN = 14

DATE_PATTERN = re.compile(r"(\d{1,2})/(\d{1,2})")

# 年表のプ列の名前が同じでも別の開催のプレラを、別のプレラとして登録するための読み替え（#1381）
# （年表のプ列の名前、この日付以降の行、読み替え後の名前）。年表は修正できないため、衝突に気づいたらここに足す
PREMIERE_RUSH_RENAMES = [
    ("年末プレラ3", date(2026, 12, 1), "年末プレラ3(Scratch)"),
]


@dataclass
class TimelineRow:
    year: int
    row: int
    date: date | None
    premiere_rush: str
    title: str
    author: str
    badge: str
    category: str
    motif1: str
    motif2: str
    urls: list[str]
    decode_date: str
    decode_urls: list[str]
    lyrics_url: str
    distribution: str
    distribution2: str
    distribution_urls: list[str]
    notes: list[str]
    # シートのID（URLのgid）。曲のページの「年表で見る」ボタンのURLに使う（#1269）
    sheet_id: int | None = None


def get_sheet_title(year):
    return f"{year}年"


# 年表のシートを、その行（columnを指定した場合はその列のセル）を選択した状態で開くURL。スプレッドシートのIDが設定されていなければNoneを返す（#1269）
def get_timeline_url(sheet_id, row, column=None):
    spreadsheet_id = getattr(settings, "GOOGLE_SHEETS_SPREADSHEET_ID", "")
    if not spreadsheet_id:
        return None
    cell_range = f"{chr(ord('A') + column)}{row}" if column is not None else f"{row}:{row}"
    return f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit#gid={sheet_id}&range={cell_range}"


def get_cell(cells, index):
    return cells[index] if index < len(cells) else ""


# 見出しの無い列（備考より右の列）も備考として扱うため、endを省略すると行の最後までを返す
def get_cells(cells, start, end=None):
    return [cell for cell in cells[start:end] if cell]


# 「月/日」形式でない、または存在しない日付ならNoneを返す
def parse_date(year, text):
    match = DATE_PATTERN.fullmatch(text)
    if not match:
        return None
    try:
        return date(year, int(match[1]), int(match[2]))
    except ValueError:
        return None


# プ列で、直前の行と同じプレラであることを表す記号（「︙」「⋮」「...」）
def is_premiere_rush_continuation(text):
    return bool(text) and set(text) <= set("︙⋮.…")


# プ列（プレラ）は、プレラの行をセル結合し、APIは結合したセルの値を一番上の行にしか返さないため、結合した範囲の行に一番上の行の値を入れる（#1064）
def get_premiere_rushes(values, merges):
    premiere_rushes = {}
    for merge in merges:
        if not merge.get("startColumnIndex", 0) <= PREMIERE_RUSH_COLUMN < merge.get("endColumnIndex", 0):
            continue
        start = merge.get("startRowIndex", 0)
        top_cells = values[start] if start < len(values) else []
        for index in range(start, merge.get("endRowIndex", start)):
            premiere_rushes[index] = get_cell(top_cells, PREMIERE_RUSH_COLUMN).strip()
    return premiere_rushes


# 結合した範囲の後の行には「︙」などを書いてプレラの続きを表している。年末のプレラは翌年のシートの先頭まで続くため、年をまたいで直前の行のプレラにする
def fill_premiere_rush_continuations(rows):
    previous = ""
    for row in rows:
        if is_premiere_rush_continuation(row.premiere_rush):
            row.premiere_rush = previous
        previous = row.premiere_rush


# プレラの名前は、年末のプレラが翌年まで続くときなどに全角・半角が違うことがある（「年末プレラ３」と「年末プレラ3」）ため、揃えて比べる
def get_prush_key(name):
    return unicodedata.normalize("NFKC", name).strip()


# PREMIERE_RUSH_RENAMESに一致する行のプレラの名前を読み替える。全角・半角を揃えて比べ、日付の無い行は読み替えない
def rename_premiere_rushes(rows):
    renames = [(get_prush_key(name), start_date, new_name) for name, start_date, new_name in PREMIERE_RUSH_RENAMES]
    for row in rows:
        if not row.premiere_rush or row.date is None:
            continue
        key = get_prush_key(row.premiere_rush)
        for name_key, start_date, new_name in renames:
            if key == name_key and row.date >= start_date:
                row.premiere_rush = new_name
                break


# 列の並びが変わったまま読み取ると別の列の値が入るため、見出しが想定と異なる場合はTimelineErrorを送出する
def parse_sheet(year, values, merges=(), sheet_id=None):
    if not values or [cell.strip() for cell in values[0][:len(EXPECTED_HEADER)]] != EXPECTED_HEADER:
        raise TimelineError(f"{get_sheet_title(year)}のシートの見出しが想定と異なります")

    merged_premiere_rushes = get_premiere_rushes(values, merges)
    rows = []
    current_date = None
    # 1行目は見出しのため、2行目から読み取る
    for row_number, raw_cells in enumerate(values[1:], start=2):
        cells = [cell.strip() for cell in raw_cells]
        if not any(cells):
            continue

        # 日付が空の行は、直前の行と同じ日付
        if cells[0]:
            current_date = parse_date(year, cells[0])

        rows.append(TimelineRow(
            year=year,
            row=row_number,
            date=current_date,
            premiere_rush=merged_premiere_rushes.get(row_number - 1, get_cell(cells, PREMIERE_RUSH_COLUMN)),
            # 全角スペースのみのタイトルなど、空白文字のみの値も曲のタイトル・作者として扱うため、そのまま残す
            title=get_cell(cells, 2) or get_cell(raw_cells, 2),
            author=get_cell(cells, 3) or get_cell(raw_cells, 3),
            badge=get_cell(cells, 4),
            category=get_cell(cells, 5),
            motif1=get_cell(cells, 6),
            motif2=get_cell(cells, 7),
            urls=get_cells(cells, 8, 10),
            decode_date=get_cell(cells, 10),
            decode_urls=get_cells(cells, 11, 14),
            lyrics_url=get_cell(cells, LYRICS_COLUMN),
            distribution=get_cell(cells, 15),
            distribution2=get_cell(cells, 16),
            distribution_urls=get_cells(cells, 17, 20),
            notes=get_cells(cells, 20),
            sheet_id=sheet_id,
        ))

    return rows


# yearsの年のシートを読み取り、{年: TimelineRowのリスト}を返す。シートが無い年は含めない
# APIキーでは公開されているスプレッドシートの読み取りしかできないため、スプレッドシートを書き換えることはない
# 元の例外の文字列にはAPIキーを含むURLが入るため、例外は連鎖させず（from None）、メッセージにはAPIキーを含まない情報のみを入れる
def get_timeline(years):
    # local_settings.pyに設定が無い環境でも、importで止まらずに「設定されていません」と通知できるよう、getattrで読む
    api_key = getattr(settings, "GOOGLE_SHEETS_API_KEY", "")
    spreadsheet_id = getattr(settings, "GOOGLE_SHEETS_SPREADSHEET_ID", "")
    if not api_key or not spreadsheet_id:
        raise TimelineError("GOOGLE_SHEETS_API_KEYまたはGOOGLE_SHEETS_SPREADSHEET_IDが設定されていません")

    try:
        spreadsheets = build("sheets", "v4", developerKey=api_key, cache_discovery=False).spreadsheets()
        spreadsheet = spreadsheets.get(
            spreadsheetId=spreadsheet_id,
            fields="sheets(properties(title,sheetId),merges)"
        ).execute()
        sheets = {sheet["properties"]["title"]: sheet for sheet in spreadsheet.get("sheets", [])}

        target_years = [year for year in years if get_sheet_title(year) in sheets]
        if not target_years:
            return {}

        response = spreadsheets.values().batchGet(
            spreadsheetId=spreadsheet_id,
            ranges=[f"'{get_sheet_title(year)}'" for year in target_years]
        ).execute()

    except HttpError as e:
        detail = " ".join([f"HTTP {e.status_code}", *get_error_reasons(e)])
        raise TimelineError(f"Google Sheets APIの呼び出しに失敗しました（{detail}）") from None
    except Exception as e:
        raise TimelineError(f"Google Sheets APIの呼び出しに失敗しました（{type(e).__name__}）") from None

    # valueRangesはrangesと同じ順で返る
    value_ranges = response.get("valueRanges", [])
    if len(value_ranges) != len(target_years):
        raise TimelineError("Google Sheets APIのレスポンスを解析できませんでした")

    timeline = {}
    for year, value_range in zip(target_years, value_ranges):
        sheet = sheets[get_sheet_title(year)]
        # APIは値が0の項目をレスポンスから省くため、シートのIDが無ければ0（最初に作られたシート）にする
        sheet_id = sheet["properties"].get("sheetId", 0)
        timeline[year] = parse_sheet(year, value_range.get("values", []), sheet.get("merges", []), sheet_id)
    rows = [row for year in sorted(timeline) for row in timeline[year]]
    fill_premiere_rush_continuations(rows)
    rename_premiere_rushes(rows)
    return timeline
