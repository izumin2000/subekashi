import random
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache
from django_ratelimit.decorators import ratelimit
from subekashi.models import Song
from subekashi.views.top import get_top_songs


# 表示する曲はcookieの設定とランダムな抽出で変わるため、キャッシュさせない
# トップ画面を開くたびに呼ぶため、検索のAPI（毎秒2回）より緩くする。毎秒2回では、同じIPから10件以上が重なると再試行しても取得できない
@never_cache
@ratelimit(key='ip', rate='5/second', method=['GET', 'POST'], block=True)
def top_songs(request):
    sections = get_top_songs(request.COOKIES)

    # 未完成の曲は、対象の曲の中からランダムに選んで、ランダムな順に表示する
    lack_qs, lack_count = sections["lack"]
    lack_ids = list(lack_qs.values_list("id", flat=True)) if lack_count else []
    lack_ids = random.sample(lack_ids, min(lack_count, len(lack_ids)))
    sections["lack"] = (Song.objects.filter(id__in=lack_ids), lack_count)

    songs = {
        name: list(song_qs.prefetch_related('links', 'authors')[:count])
        for name, (song_qs, count) in sections.items()
    }
    # id__inで取得した順はランダムではないため、並べ替える
    random.shuffle(songs["lack"])

    result = {
        name: [render_to_string('subekashi/components/song_card.html', {'song': song}) for song in section_songs]
        for name, section_songs in songs.items()
    }
    return JsonResponse(result)
