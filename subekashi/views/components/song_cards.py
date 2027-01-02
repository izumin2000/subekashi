from django.template.loader import render_to_string
from django.utils.html import escape
from django.http import JsonResponse
from subekashi.models import Song
from subekashi.lib.song_search import song_search
from subekashi.lib.query_utils import clean_query_params
from django_ratelimit.decorators import ratelimit
from rest_framework.exceptions import ValidationError


@ratelimit(key='ip', rate='2/second', method=['GET', 'POST'], block=True)
def song_cards(request):
    result = []
    query = dict(request.GET)

    # クエリパラメータをクリーンアップ
    cleaned_query = clean_query_params(query)

    page_value = cleaned_query.get("page")
    page = int(page_value) if page_value and (page_value != 'undefined') else 1
    cleaned_query["count"] = True
    cleaned_query["page"] = page

    try:
        song_qs, statistics = song_search(cleaned_query)
    except ValidationError as e:
        # バリデーションエラーをHTMLとして返す
        error_detail = e.detail
        if isinstance(error_detail, dict) and "error" in error_detail:
            error_message = error_detail["error"]
        else:
            error_message = str(error_detail)
        result.append(f"<p class='error'>エラー: {escape(error_message)}</p>")
        return JsonResponse(result, safe=False)

    if page == 1:
        # ヒット数を追加（有効なフィルタの案内は、曲の検索画面のsongs.jsで表示する）
        result.append(f"<p class='search-count'>{Song.objects.count()}件中{statistics['count']}件ヒットしました</p>")

    for song in song_qs:
        result.append(render_to_string('subekashi/components/song_card.html', {'song': song}))

    if (page != statistics["max_page"]) and statistics["count"]:
        result.append("<span id='next-page-loading'></span>")

    return JsonResponse(result, safe=False)