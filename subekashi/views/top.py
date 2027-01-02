from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache
from subekashi.models import Song, Ai, Ad
from subekashi.lib.query_filters import filter_by_lack
from subekashi.constants.constants import RECOMEND_ARTICLES, LONG_TERM_COOKIE_AGE
from subekashi.views.songs import get_search_form_context
from subekashi.views.setting import ALLOWED_SETTING_VALUES, get_top_sections
from article.models import Article
import random


# 表示の設定をcookieから返す。cookieが無い場合と不正な値の場合はデフォルトとする
def get_setting(cookies, name, default):
    value = cookies.get(name, default)
    return value if value in ALLOWED_SETTING_VALUES[name] else default


# トップ画面の曲の一覧（新着・投稿予定・未完成）ごとに、対象の曲と表示する曲数を返す
# TopViewは見出しと読み込み中の高さに曲数を使い、曲のカードはAPI（html/top_songs）で返す（#1345）
def get_top_songs(cookies):
    def get_count(cookie_name):
        return int(get_setting(cookies, cookie_name, "5"))

    songs = Song.get_for_range(cookies.get("songrange", "subeana"), cookies.get("jokerange", "off"))
    return {
        "new": (songs.order_by('-id'), get_count("is_shown_new")),
        # 投稿予定はYouTubeの投稿日が未来の曲を、投稿日の早い順に表示する（#376）
        "upcoming": (songs.filter(upload_time__gt=timezone.now()).order_by('upload_time', 'id'), get_count("is_shown_upcoming")),
        # 未完成の曲は新しい曲に多いため、新しい順にすると、件数を数えるときに表示する曲数へ早く達して打ち切れる
        "lack": (songs.filter(filter_by_lack()).order_by('-id'), get_count("is_shown_lack")),
    }


@method_decorator(never_cache, name='dispatch')
class TopView(View):
    def get(self, request):
        recomend_articles = [
            {
                "url": article["url"] if "url" in article else reverse(article["url_name"], args=article["args"]),
                "title": article["title"],
                "external": "url" in article,
            }
            for article in RECOMEND_ARTICLES
        ]
        
        context = {
            "metatitle": "トップ",
            "RECOMEND_ARTICLES": recomend_articles
        }

        # トップ画面の項目は、設定画面で並べた順に表示する（#1421）
        context["top_section_templates"] = [
            f"subekashi/components/top/{name}.html" for name in get_top_sections(request.COOKIES)
        ]

        # 初心者向け案内の表示設定（「表示しない」ボタンで閉じるとtop.jsでoffにする、#1236）
        is_shown_guide = get_setting(request.COOKIES, "is_shown_guide", "on") == "on"
        context["is_shown_guide"] = is_shown_guide
        if is_shown_guide:
            context["guide_cookie_age"] = LONG_TERM_COOKIE_AGE

        # ニュースの表示設定（single: 1つずつ、all: 一度に全て、off: 非表示）
        context["news_type"] = get_setting(request.COOKIES, "news_type", "single")

        article_qs = Article.get_top_news_articles()

        news_htmls = ""
        for article in article_qs:
            should_link = article.handle_as_news or article.tag != "news"
            if should_link:
                article_url = reverse('article:default_article', args=[article.article_id])
                news_html = f"<a href='{article_url}'>{article.title_without_links}</a>"
            else:
                news_html = article.title
            news_htmls += f"<span>{news_html}</span>"
        context["news_htmls"] = news_htmls

        # 検索の表示設定（all: 検索画面と同じフォーム、on: キーワードのみ、off: 非表示）
        is_shown_search = get_setting(request.COOKIES, "is_shown_search", "on")
        context["is_shown_search"] = is_shown_search
        if is_shown_search == "all":
            # トップ画面では検索の選択肢のcookieを保存しないため、URLクエリは渡さない
            search_form_context, _ = get_search_form_context(request, {})
            context.update(search_form_context)

        # 曲のカードは表示後にAPIから取得するため、ここでは表示する曲数のみを数える（#1345）
        context["song_counts"] = {
            name: songs[:count].count() for name, (songs, count) in get_top_songs(request.COOKIES).items()
        }

        # 作成された歌詞の表示設定
        is_ai_shown = get_setting(request.COOKIES, "is_shown_ai", "on") == "on"
        if is_ai_shown:
            aiInsL = list(Ai.get_top_scored())[::-1]
            if aiInsL:
                context["aiInsL"] = aiInsL[min(10, len(aiInsL))::-1]

        # 宣伝の表示設定
        is_shown_ad = get_setting(request.COOKIES, "is_shown_ad", "on") == "on"
        context["is_shown_ad"] = is_shown_ad
        if is_shown_ad:
            adInsL = list(Ad.get_active())
            if adInsL:
                adInsL = random.sample(adInsL, min(len(adInsL), 10))
                adInsL = [adIns for adIns in adInsL for _ in range(adIns.dup)]
                adIns = random.choice(adInsL) if adInsL else []
                context["adIns"] = adIns

        return render(request, 'subekashi/top.html', context)
