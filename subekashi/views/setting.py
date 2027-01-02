from django.shortcuts import render
from django.http import JsonResponse
from django.views import View
from subekashi.lib.ip import get_ip
from subekashi.models import Editor
from subekashi.constants.constants import LONG_TERM_COOKIE_AGE, FORM_BUTTON_CHOICES, FORM_BUTTON_DEFAULT, FONT_CHOICES, FONT_DEFAULT, SEARCH_FORMS, TOP_SECTIONS
from subekashi.views.songs import CUSTOM_FORMS_COOKIE, get_custom_forms, parse_custom_forms
import json

# トップ画面の項目の並び順を保存するcookie（#1421）
TOP_SECTIONS_COOKIE = 'top_sections'

# 設定可能なcookieキーのホワイトリスト
ALLOWED_SETTING_KEYS = {
    'songrange', 'jokerange', 'is_shown_guide', 'news_type', 'is_shown_search',
    'is_shown_new', 'is_shown_upcoming', 'is_shown_ad', 'is_shown_ai', 'is_shown_lack',
    'is_saved_select', 'form_button', 'brlyrics', 'pc_menu_position', 'font', CUSTOM_FORMS_COOKIE,
    TOP_SECTIONS_COOKIE
}

# 各設定の許可される値
ALLOWED_SETTING_VALUES = {
    'songrange': {'all', 'subeana', 'xx'},
    'jokerange': {'on', 'off'},
    'is_shown_guide': {'on', 'off'},
    'news_type': {'single', 'all', 'off'},
    'is_shown_search': {'all', 'on', 'off'},
    'is_shown_new': {'0', '5', '10', '15'},
    'is_shown_upcoming': {'0', '5', '10', '15'},
    'is_shown_ad': {'on', 'off'},
    'is_shown_ai': {'on', 'off'},
    'is_shown_lack': {'0', '5', '10', '15'},
    'is_saved_select': {'on', 'off'},
    'form_button': FORM_BUTTON_CHOICES,
    'brlyrics': {'normal', 'pack', 'brless'},
    'pc_menu_position': {'header', 'aside'},
    'font': FONT_CHOICES
}


# トップ画面に表示する順の項目を、cookieの値（カンマ区切り）から返す
# 存在しない項目と重複は除き、指定されていない項目は後ろに初期の順で並べる
def parse_top_sections(value):
    names = [name for name in value.split(",") if name in TOP_SECTIONS]
    return list(dict.fromkeys([*names, *TOP_SECTIONS]))


def get_top_sections(cookies):
    return parse_top_sections(cookies.get(TOP_SECTIONS_COOKIE, ""))


def is_allowed_setting_value(key, value):
    # ★タブの項目は複数の値をカンマ区切りで保存するため、値の一覧ではなく形式で検証する（#1349）
    if key == CUSTOM_FORMS_COOKIE:
        return isinstance(value, str) and value == ",".join(parse_custom_forms(value))
    # トップ画面の項目の並び順は、全ての項目を1つずつ含む形式のみ保存する
    if key == TOP_SECTIONS_COOKIE:
        return isinstance(value, str) and value == ",".join(parse_top_sections(value))
    return value in ALLOWED_SETTING_VALUES.get(key, set())


class SettingView(View):
    def get(self, request):
        ip = get_ip(request)
        editor = Editor.get_or_create_from_ip(ip)

        # 現在のcookie値を取得
        songrange = request.COOKIES.get("songrange", "subeana")
        jokerange = request.COOKIES.get("jokerange", "off")
        is_shown_guide = request.COOKIES.get("is_shown_guide", "on")
        news_type = request.COOKIES.get("news_type", "single")
        is_shown_search = request.COOKIES.get("is_shown_search", "on")
        is_shown_new = request.COOKIES.get("is_shown_new", "5")
        is_shown_upcoming = request.COOKIES.get("is_shown_upcoming", "5")
        is_shown_ad = request.COOKIES.get("is_shown_ad", "on")
        is_shown_ai = request.COOKIES.get("is_shown_ai", "on")
        is_shown_lack = request.COOKIES.get("is_shown_lack", "5")
        is_saved_select = request.COOKIES.get("is_saved_select", "on")
        form_button = request.COOKIES.get("form_button", FORM_BUTTON_DEFAULT)
        brlyrics = request.COOKIES.get("brlyrics", "normal")
        pc_menu_position = request.COOKIES.get("pc_menu_position", "header")
        font = request.COOKIES.get("font", FONT_DEFAULT)
        if font not in FONT_CHOICES:
            font = FONT_DEFAULT

        settings_data = {
            'top': [
                {
                    'label': '界隈曲の表示',
                    'id': 'songrange',
                    'options': [
                        {'value': 'all', 'text': '全て表示', 'selected': songrange == 'all'},
                        {'value': 'subeana', 'text': 'すべあな界隈曲のみを表示', 'selected': songrange == 'subeana'},
                        {'value': 'xx', 'text': 'すべあな界隈曲以外を表示', 'selected': songrange == 'xx'},
                    ]
                },
                {
                    'label': 'ネタ曲の表示',
                    'id': 'jokerange',
                    'options': [
                        {'value': 'on', 'text': '表示', 'selected': jokerange == 'on'},
                        {'value': 'off', 'text': '非表示', 'selected': jokerange == 'off'},
                    ]
                },
                {
                    'label': '初心者向け案内の表示',
                    'id': 'is_shown_guide',
                    # トップ画面ではoff以外の値を表示とするため、不正な値の場合も表示を選択する
                    'options': [
                        {'value': 'on', 'text': '表示', 'selected': is_shown_guide != 'off'},
                        {'value': 'off', 'text': '非表示', 'selected': is_shown_guide == 'off'},
                    ]
                },
            ],
            # 並べ替える項目の設定。ボタンを押すごとにこの順で切り替え、先頭はcookieが不正な値の場合にも選択する（#1421）
            # キーワードのみは、以前の「表示」の設定を引き継ぐためonとする
            'top_sections': {
                'news_type': [
                    {'value': 'single', 'text': '1つずつ表示', 'selected': news_type == 'single'},
                    {'value': 'all', 'text': '一度に全て表示', 'selected': news_type == 'all'},
                    {'value': 'off', 'text': '非表示', 'selected': news_type == 'off'},
                ],
                'is_shown_search': [
                    {'value': 'on', 'text': 'キーワードのみ', 'selected': is_shown_search == 'on'},
                    {'value': 'all', 'text': '全て表示', 'selected': is_shown_search == 'all'},
                    {'value': 'off', 'text': '非表示', 'selected': is_shown_search == 'off'},
                ],
                'is_shown_new': [
                    {'value': '5', 'text': '5曲表示', 'selected': is_shown_new == '5'},
                    {'value': '10', 'text': '10曲表示', 'selected': is_shown_new == '10'},
                    {'value': '15', 'text': '15曲表示', 'selected': is_shown_new == '15'},
                    {'value': '0', 'text': '非表示', 'selected': is_shown_new == '0'},
                ],
                'is_shown_upcoming': [
                    {'value': '5', 'text': '5曲表示', 'selected': is_shown_upcoming == '5'},
                    {'value': '10', 'text': '10曲表示', 'selected': is_shown_upcoming == '10'},
                    {'value': '15', 'text': '15曲表示', 'selected': is_shown_upcoming == '15'},
                    {'value': '0', 'text': '非表示', 'selected': is_shown_upcoming == '0'},
                ],
                'is_shown_ad': [
                    {'value': 'on', 'text': '表示', 'selected': is_shown_ad == 'on'},
                    {'value': 'off', 'text': '非表示', 'selected': is_shown_ad == 'off'},
                ],
                'is_shown_ai': [
                    {'value': 'on', 'text': '表示', 'selected': is_shown_ai == 'on'},
                    {'value': 'off', 'text': '非表示', 'selected': is_shown_ai == 'off'},
                ],
                'is_shown_lack': [
                    {'value': '5', 'text': '5曲表示', 'selected': is_shown_lack == '5'},
                    {'value': '10', 'text': '10曲表示', 'selected': is_shown_lack == '10'},
                    {'value': '15', 'text': '15曲表示', 'selected': is_shown_lack == '15'},
                    {'value': '0', 'text': '非表示', 'selected': is_shown_lack == '0'},
                ],
            },
            'search': [
                {
                    'label': '検索の選択肢の保存',
                    'id': 'is_saved_select',
                    'tutorial': 'select',
                    'options': [
                        {'value': 'on', 'text': '保存', 'selected': is_saved_select == 'on'},
                        {'value': 'off', 'text': '未保存', 'selected': is_saved_select == 'off'},
                    ]
                },
                {
                    'label': 'フォームボタン',
                    'id': 'form_button',
                    'options': [
                        {'value': 'icon', 'text': 'アイコンのみ', 'selected': form_button == 'icon'},
                        {'value': 'icon_text', 'text': 'アイコンと文字', 'selected': form_button == 'icon_text'},
                    ]
                },
            ],
            'song': [
                {
                    'label': '歌詞の改行',
                    'id': 'brlyrics',
                    'options': [
                        {'value': 'normal', 'text': '全ての改行を表示', 'selected': brlyrics == 'normal'},
                        {'value': 'pack', 'text': '連続した改行を非表示', 'selected': brlyrics == 'pack'},
                        {'value': 'brless', 'text': '全ての改行を非表示', 'selected': brlyrics == 'brless'},
                    ]
                },
            ],
            'display': [
                {
                    'label': 'PCメニューの位置',
                    'id': 'pc_menu_position',
                    'options': [
                        {'value': 'header', 'text': 'トップ', 'selected': pc_menu_position == 'header'},
                        {'value': 'aside', 'text': 'サイド', 'selected': pc_menu_position == 'aside'},
                    ]
                },
                {
                    'label': 'フォント',
                    'id': 'font',
                    'options': [
                        {'value': 'imitate', 'text': '源全ゴシック', 'selected': font == 'imitate'},
                        {'value': 'k8x12s', 'text': 'k8x12S', 'selected': font == 'k8x12s'},
                    ]
                },
            ],
            'edit': [
                {
                    'label': '編集の公開',
                    'id': 'is_open',
                    'options': [
                        {'value': 'on', 'text': '公開', 'selected': editor.is_open},
                        {'value': 'off', 'text': '非公開', 'selected': not editor.is_open},
                    ]
                },
            ],
        }

        # ★タブの項目は、表示する項目を★タブに表示する順で上に並べ、表示しない項目を後ろに並べる（#1349）
        custom_forms = get_custom_forms(request.COOKIES)
        custom_form_items = sorted(
            ({**form, "checked": form["value"] in custom_forms} for form in SEARCH_FORMS),
            key=lambda form: custom_forms.index(form["value"]) if form["checked"] else len(custom_forms),
        )

        # 並べ替える項目は、トップ画面に表示する順に並べる（#1421）
        top_section_items = []
        for name in get_top_sections(request.COOKIES):
            section = TOP_SECTIONS[name]
            options = settings_data["top_sections"][section["setting"]]
            # cookieが不正な値の場合も、ボタンに表示する選択肢が無くならないようにする
            if not any(option["selected"] for option in options):
                options[0]["selected"] = True
            top_section_items.append({**section, "name": name, "options": options})

        context = {
            "metatitle": "設定",
            "editor": editor,
            "settings": settings_data,
            "custom_form_items": custom_form_items,
            "top_section_items": top_section_items,
        }
        return render(request, "subekashi/setting.html", context)


class SaveSettingsView(View):
    """設定画面のcookieを保存するバックエンドエンドポイント"""

    def post(self, request):
        try:
            data = json.loads(request.body)
            cookies = data.get('cookies', {})

            # レスポンスを作成
            response = JsonResponse({'status': 'success', 'message': '設定を保存しました'})

            # 各cookieを設定 (365日間有効)
            for key, value in cookies.items():
                # キーのバリデーション
                if key not in ALLOWED_SETTING_KEYS:
                    continue

                # 値のバリデーション
                if not is_allowed_setting_value(key, value):
                    continue

                response.set_cookie(
                    key=key,
                    value=str(value),
                    max_age=LONG_TERM_COOKIE_AGE,
                    path='/',
                    samesite='Lax'
                )

            return response

        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON'}, status=400)
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=500)
