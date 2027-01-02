from django.shortcuts import render
from django.db.models import Q, Case, When
from django.utils import timezone
from django.views import View
from article.models import Article


class ArticlesView(View):
    def get(self, request):
        tag_filter = request.GET.get("tag", "")
        keyword = request.GET.get("keyword", "")
        
        
        # ピンを外した人にも再び表示するときは番号を上げる。保存側（articles.html）のCookie名も合わせる
        is_pinned_article = request.COOKIES.get("is_pinned_article_v2", "True") == "True"
        if is_pinned_article:
            articles_qs = (
                Article.objects.filter(is_open=True, post_time__lte=timezone.now())
                .annotate(
                    sort_order=Case(
                        When(pk="howToArticle", then=0),
                        default=1,
                    )
                )
                .order_by("sort_order", "-post_time")
            )
            
        else :
            articles_qs = Article.objects.filter(is_open=True, post_time__lte=timezone.now()).order_by("-post_time")
            
        if tag_filter and tag_filter != "all":
            articles_qs = articles_qs.filter(tag=tag_filter)

        if keyword:
            articles_qs = articles_qs.filter(
                Q(title__icontains=keyword) |
                Q(author__icontains=keyword) |
                Q(text__icontains=keyword)
            )

        context = {
            "metatitle": "記事一覧",
            "is_pinned_article": is_pinned_article,
            "articles": articles_qs,
            "selected_tag": tag_filter,
            "keyword": keyword,
            "tags": Article.TAGS
        }
        return render(request, 'article/articles.html', context)
