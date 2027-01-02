"""
article アプリのビューテスト

ArticlesView・DefaultArticleView の HTTP レスポンスを検証する。
"""
import re
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, Client, override_settings
from django.urls import reverse
from django.utils import timezone
from article.lib.html_utils import remove_links
from article.models import Article


STATIC_STORAGE = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=STATIC_STORAGE)
class ArticlesViewTest(TestCase):
    """ArticlesView (/articles/) のテスト"""

    def setUp(self):
        self.client = Client()
        self.article = Article.objects.create(
            article_id="test-articles-001",
            title="テスト記事タイトル",
            author="テスト筆者",
            tag="news",
            text="テスト記事本文",
            post_time=timezone.now(),
            is_open=True,
        )

    def test_get_returns_200(self):
        response = self.client.get("/articles/")
        self.assertEqual(response.status_code, 200)

    def test_tag_filter_returns_200(self):
        response = self.client.get("/articles/", {"tag": "news"})
        self.assertEqual(response.status_code, 200)

    def test_keyword_filter_returns_matching_article(self):
        response = self.client.get("/articles/", {"keyword": "テスト記事タイトル"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "テスト記事タイトル")

    def test_keyword_no_match_returns_200(self):
        response = self.client.get("/articles/", {"keyword": "存在しないキーワードXYZ"})
        self.assertEqual(response.status_code, 200)

    def test_title_link_is_removed_inside_article_link(self):
        # 記事へのリンクの中にタイトルを表示するため、<a>が入れ子にならないようタイトル中のリンクは外す（#483）
        Article.objects.create(
            article_id="test-articles-link",
            title="[リンク](https://example.com)と**太字**",
            tag="blog",
            post_time=timezone.now(),
            is_open=True,
        )
        response = self.client.get("/articles/")
        self.assertContains(response, '<span class="article-title-wrapper">リンクと<strong>太字</strong></span>')
        self.assertNotContains(response, 'href="https://example.com"')

    def test_article_wrapper_divs_are_balanced(self):
        # 記事の投稿方法・ニュース・それ以外の記事のいずれでも、記事ごとの<div>を余計に閉じない（#1244）
        # ニュースの記事はsetUpで作成している
        Article.objects.create(
            article_id="howToArticle",
            title="使い方記事",
            tag="howto",
            post_time=timezone.now() - timedelta(days=1),
            is_open=True,
        )
        Article.objects.create(
            article_id="test-articles-blog",
            title="ブログ記事",
            tag="blog",
            post_time=timezone.now(),
            is_open=True,
        )
        content = self.client.get("/articles/").content.decode()
        start = content.index('<article id="mainarticle">')
        main = content[start:content.index("</article>", start)]
        self.assertIn('id="how-to-article"', main)
        self.assertIn('class="single-news-wrapper"', main)
        self.assertIn('href="/articles/test-articles-blog/"', main)
        self.assertEqual(len(re.findall(r"<div[\s>]", main)), main.count("</div>"))

    def test_is_pinned_article_default_pins_howto_article_first(self):
        Article.objects.create(
            article_id="howToArticle",
            title="使い方記事",
            tag="howto",
            post_time=timezone.now() - timedelta(days=1),
            is_open=True,
        )
        response = self.client.get("/articles/")
        articles = list(response.context["articles"])
        self.assertEqual(articles[0].article_id, "howToArticle")

    def test_is_pinned_article_false_sorts_by_post_time_only(self):
        Article.objects.create(
            article_id="howToArticle",
            title="使い方記事",
            tag="howto",
            post_time=timezone.now() - timedelta(days=1),
            is_open=True,
        )
        self.client.cookies["is_pinned_article_v2"] = "False"
        response = self.client.get("/articles/")
        articles = list(response.context["articles"])
        self.assertEqual(articles[0].article_id, self.article.article_id)

    def test_old_pinned_cookie_does_not_unpin_howto_article(self):
        Article.objects.create(
            article_id="howToArticle",
            title="使い方記事",
            tag="howto",
            post_time=timezone.now() - timedelta(days=1),
            is_open=True,
        )
        self.client.cookies["is_pinned_article"] = "False"
        response = self.client.get("/articles/")
        articles = list(response.context["articles"])
        self.assertEqual(articles[0].article_id, "howToArticle")


class ArticleModelTest(TestCase):
    """Article.get_top_news_articles() のテスト"""

    def test_news_tag_article_is_included(self):
        article = Article.objects.create(
            article_id="news-1", title="ニュース記事", tag="news",
            post_time=timezone.now(), is_open=True,
        )
        self.assertIn(article, Article.get_top_news_articles())

    def test_release_tag_article_is_included(self):
        article = Article.objects.create(
            article_id="release-1", title="リリース記事", tag="release",
            post_time=timezone.now(), is_open=True,
        )
        self.assertIn(article, Article.get_top_news_articles())

    def test_handle_as_news_article_is_included_regardless_of_tag(self):
        article = Article.objects.create(
            article_id="blog-as-news", title="ニュース扱いブログ", tag="blog",
            post_time=timezone.now(), is_open=True, handle_as_news=True,
        )
        self.assertIn(article, Article.get_top_news_articles())

    def test_other_tag_article_is_excluded(self):
        article = Article.objects.create(
            article_id="blog-1", title="通常ブログ", tag="blog",
            post_time=timezone.now(), is_open=True,
        )
        self.assertNotIn(article, Article.get_top_news_articles())

    def test_closed_article_is_excluded(self):
        article = Article.objects.create(
            article_id="news-closed", title="非公開ニュース", tag="news",
            post_time=timezone.now(), is_open=False,
        )
        self.assertNotIn(article, Article.get_top_news_articles())

    def test_future_post_time_article_is_excluded(self):
        article = Article.objects.create(
            article_id="news-future", title="未来投稿ニュース", tag="news",
            post_time=timezone.now() + timedelta(days=1), is_open=True,
        )
        self.assertNotIn(article, Article.get_top_news_articles())

    def test_limited_to_three_articles(self):
        for i in range(5):
            Article.objects.create(
                article_id=f"news-{i}", title=f"ニュース{i}", tag="news",
                post_time=timezone.now() - timedelta(days=i), is_open=True,
            )
        self.assertEqual(len(Article.get_top_news_articles()), 3)

    def test_ordered_by_post_time_desc(self):
        older = Article.objects.create(
            article_id="news-older", title="古いニュース", tag="news",
            post_time=timezone.now() - timedelta(days=2), is_open=True,
        )
        newer = Article.objects.create(
            article_id="news-newer", title="新しいニュース", tag="news",
            post_time=timezone.now() - timedelta(days=1), is_open=True,
        )
        result = list(Article.get_top_news_articles())
        self.assertLess(result.index(newer), result.index(older))


class ArticleTitleMarkdownTest(TestCase):
    """Article.save() でのタイトルのマークダウン変換のテスト（#483）"""

    def _create(self, title, is_md=True):
        return Article.objects.create(article_id="title-md", title=title, is_md=is_md)

    def test_markdown_title_is_converted_to_html(self):
        article = self._create("**太字**と[リンク](https://example.com)")
        self.assertEqual(article.title, '<strong>太字</strong>と<a href="https://example.com">リンク</a>')

    def test_plain_title_is_not_wrapped_in_paragraph(self):
        article = self._create("バージョン2579のアップデート内容")
        self.assertEqual(article.title, "バージョン2579のアップデート内容")

    def test_html_title_is_kept(self):
        # マークダウン対応前にHTMLで書かれたタイトル（ニュースなど）は、保存し直しても変わらない
        title = '<p><a href="/articles/discord/" target="_blank">Discordサーバー</a>の参加者が200人を突破</p>'
        article = self._create(title)
        self.assertEqual(article.title, title)

    def test_resaving_converted_title_does_not_change_it(self):
        article = self._create("**太字**のタイトル & 記号")
        converted = article.title
        article.save()
        article.refresh_from_db()
        self.assertEqual(article.title, converted)

    def test_title_of_html_article_is_not_converted(self):
        article = self._create("**太字**", is_md=False)
        self.assertEqual(article.title, "**太字**")

    def test_clean_raises_when_converted_title_exceeds_max_length(self):
        # 入力は上限の500文字ちょうどでも、HTMLに変換すると上限を超える
        article = Article(title="**a**" * 100, is_md=True)
        with self.assertRaises(ValidationError) as cm:
            article.clean()
        self.assertIn("title", cm.exception.message_dict)

    def test_clean_does_not_raise_for_html_article(self):
        article = Article(title="**a**" * 100, is_md=False)
        article.clean()

    def test_title_without_links_removes_only_links(self):
        article = self._create('[リンク](https://example.com)と**太字**<br><i class="fab fa-discord"></i>')
        self.assertEqual(article.title_without_links, 'リンクと<strong>太字</strong><br><i class="fab fa-discord"></i>')

    def test_str_returns_title_without_tags(self):
        # 管理画面の一覧や削除の確認画面にタグが文字列のまま表示されないよう、タグを除いて文字参照を戻す
        article = self._create("**太字**の<br>タイトル & 記号")
        self.assertEqual(str(article), "太字のタイトル & 記号")


class RemoveLinksTest(SimpleTestCase):
    """remove_links() のテスト（#483）"""

    def test_link_with_gt_in_attribute_is_removed(self):
        # 正規表現では属性値の>でタグが終わったとみなし、タグの残骸が出力されていた
        self.assertEqual(remove_links('<a href="/x" title="a>b">リンク</a>の説明'), "リンクの説明")

    def test_uppercase_link_is_removed(self):
        self.assertEqual(remove_links('<A HREF="/x">リンク</A>'), "リンク")

    def test_tags_inside_link_are_kept(self):
        self.assertEqual(remove_links('<a href="/x">入れ子<strong>太字</strong></a>'), "入れ子<strong>太字</strong>")

    def test_html_without_links_is_kept(self):
        html = '<abbr title="略">略語</abbr><br><br/><i class="fab fa-discord"></i>A &amp; B &lt;c&gt; &#12354; <!-- コメント -->'
        self.assertEqual(remove_links(html), html)


@override_settings(STORAGES=STATIC_STORAGE)
class ArticleAdminTest(TestCase):
    """管理画面での記事の登録のテスト（#483）"""

    def setUp(self):
        self.client = Client()
        self.client.force_login(User.objects.create_superuser("admin", password="password"))

    def _post(self, title):
        return self.client.post(reverse("admin:article_article_add"), {
            "article_id": "admin-001",
            "title": title,
            "author": "テスト筆者",
            "tag": "blog",
            "text": "",
            "post_time_0": "",
            "post_time_1": "",
            "is_open": "on",
            "is_md": "on",
        })

    def test_markdown_title_is_saved_as_html(self):
        response = self._post("**太字**")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Article.objects.get(pk="admin-001").title, "<strong>太字</strong>")

    def test_title_over_max_length_after_conversion_shows_error(self):
        response = self._post("**a**" * 100)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "HTMLに変換すると1800文字になり、上限の500文字を超えます。")
        self.assertFalse(Article.objects.filter(pk="admin-001").exists())

    def test_changelist_shows_title_without_tags(self):
        self._post("**太字**")
        response = self.client.get(reverse("admin:article_article_changelist"))
        self.assertContains(response, '">太字</a>')
        self.assertNotContains(response, "&lt;strong&gt;")


@override_settings(STORAGES=STATIC_STORAGE)
class DefaultArticleViewTest(TestCase):
    """DefaultArticleView (/articles/<id>/) のテスト"""

    def setUp(self):
        self.client = Client()
        self.article = Article.objects.create(
            article_id="test-default-001",
            title="詳細テスト記事",
            author="テスト筆者",
            tag="news",
            text="# 見出し\n本文テキスト",
            post_time=timezone.now(),
            is_open=True,
            is_md=True,
        )
        self.closed_article = Article.objects.create(
            article_id="test-default-002",
            title="非公開テスト記事",
            author="テスト筆者",
            tag="blog",
            text="非公開記事本文",
            post_time=timezone.now(),
            is_open=False,
        )

    def test_existing_open_article_returns_200(self):
        response = self.client.get(f"/articles/{self.article.article_id}/")
        self.assertEqual(response.status_code, 200)

    def test_article_title_appears_in_response(self):
        response = self.client.get(f"/articles/{self.article.article_id}/")
        self.assertContains(response, "詳細テスト記事")

    def test_markdown_title_is_rendered_as_html_and_page_title_has_no_tags(self):
        # タイトルのマークダウンはHTMLで表示し、タブのタイトルにはタグを除いた文字列を使う（#483）
        md_title_article = Article.objects.create(
            article_id="test-default-010",
            title="**太字** & 記号",
            author="テスト筆者",
            tag="blog",
            post_time=timezone.now(),
            is_open=True,
            is_md=True,
        )

        response = self.client.get(f"/articles/{md_title_article.article_id}/")

        self.assertContains(response, '<h1 id="article-title"><strong>太字</strong> &amp; 記号</h1>')
        self.assertContains(response, "<title>太字 &amp; 記号 | 全て歌詞の所為です。</title>")

    def test_markdown_table_syntax_is_rendered_as_html_table(self):
        # markdown.markdown()にtables拡張を渡していないと、パイプ区切りのテーブル記法が
        # 素通りしてしまい<table>要素にならない（回帰防止）
        table_article = Article.objects.create(
            article_id="test-default-003",
            title="テーブルテスト記事",
            author="テスト筆者",
            tag="news",
            text="| 見出し1 | 見出し2 |\n| ---- | ---- |\n| 値1 | 値2 |",
            post_time=timezone.now(),
            is_open=True,
            is_md=True,
        )

        response = self.client.get(f"/articles/{table_article.article_id}/")

        self.assertContains(response, "<table>")
        self.assertContains(response, "<th>見出し1</th>")
        self.assertContains(response, "<td>値1</td>")

    def _create_image_article(self, article_id, text, is_md=True):
        return Article.objects.create(
            article_id=article_id,
            title="画像テスト記事",
            author="テスト筆者",
            tag="news",
            text=text,
            post_time=timezone.now(),
            is_open=True,
            is_md=is_md,
        )

    def test_markdown_image_is_wrapped_in_scroll_container(self):
        # 狭い画面でも画像を縮小せず横スクロールで見られるよう、マークダウンの画像はspan.article-imageで囲む（#1167）
        image_article = self._create_image_article("test-default-006", "本文\n![画像](/static/article/image/test.png)")

        response = self.client.get(f"/articles/{image_article.article_id}/")

        self.assertContains(response, '<span class="article-image"><img alt="画像" src="/static/article/image/test.png" /></span>')

    def test_text_after_markdown_image_is_kept(self):
        image_article = self._create_image_article("test-default-007", "![画像1](/static/article/image/test1.png)\n![画像2](/static/article/image/test2.png) 画像の後の本文")

        response = self.client.get(f"/articles/{image_article.article_id}/")

        self.assertContains(response, '<span class="article-image"><img alt="画像1" src="/static/article/image/test1.png" /></span>\n<span class="article-image">')
        self.assertContains(response, '<img alt="画像2" src="/static/article/image/test2.png" /></span> 画像の後の本文')

    def test_html_image_in_markdown_article_is_not_wrapped(self):
        # Googleドキュメントから書き出した記事など、HTMLで直接書かれた画像は独自のレイアウトが崩れないよう囲まない
        image_article = self._create_image_article("test-default-008", '<p><img src="/static/article/image/test.png"></p>')

        response = self.client.get(f"/articles/{image_article.article_id}/")

        self.assertContains(response, '<p><img src="/static/article/image/test.png"></p>')
        self.assertNotContains(response, 'class="article-image"')

    def test_image_in_html_article_is_not_wrapped(self):
        image_article = self._create_image_article("test-default-009", '<p><img src="/static/article/image/test.png"></p>', is_md=False)

        response = self.client.get(f"/articles/{image_article.article_id}/")

        self.assertContains(response, '<p><img src="/static/article/image/test.png"></p>')
        self.assertNotContains(response, 'class="article-image"')

    def test_image_viewer_and_script_are_rendered(self):
        # 本文の画像をクリックで画面いっぱいに表示するため、拡大表示用のdialogとJSを出力する（#1303）
        image_article = self._create_image_article("test-default-011", "![画像](/static/article/image/test.png)")

        response = self.client.get(f"/articles/{image_article.article_id}/")

        self.assertContains(response, '<dialog id="image-viewer"')
        self.assertContains(response, 'id="image-viewer-img"')
        self.assertContains(response, 'id="image-viewer-close"')
        self.assertContains(response, '<script defer src="/static/article/js/default_article.js"></script>')

    def test_nonexistent_article_returns_404(self):
        response = self.client.get("/articles/nonexistent-id-xyz/")
        self.assertEqual(response.status_code, 404)

    def test_closed_article_returns_404(self):
        response = self.client.get(f"/articles/{self.closed_article.article_id}/")
        self.assertEqual(response.status_code, 404)

    def test_script_in_article_text_gets_csp_nonce(self):
        # 記事本文は管理者が書いた信頼済みのHTMLのため、本文中の<script>もCSPのnonceで実行を許可する（#1126）
        script_article = Article.objects.create(
            article_id="test-default-004",
            title="スクリプトテスト記事",
            author="テスト筆者",
            tag="blog",
            text='<p id="target"></p><script>document.getElementById("target").textContent = "ok";</script>',
            post_time=timezone.now(),
            is_open=True,
            is_md=False,
        )

        response = self.client.get(f"/articles/{script_article.article_id}/")

        nonce = re.search(r"'nonce-([^']+)'", response["Content-Security-Policy"]).group(1)
        self.assertContains(response, f'<script nonce="{nonce}">document.getElementById("target")')

    def test_article_without_text_returns_200(self):
        empty_article = Article.objects.create(
            article_id="test-default-005",
            title="本文なし記事",
            author="テスト筆者",
            tag="blog",
            text=None,
            post_time=timezone.now(),
            is_open=True,
            is_md=False,
        )

        response = self.client.get(f"/articles/{empty_article.article_id}/")

        self.assertEqual(response.status_code, 200)
