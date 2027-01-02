from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from .models import *


class SongAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'is_removed')
    search_fields = ('title',)
    # ユーザーが削除した曲（#1239）も表示し、is_removedのチェックを外して復元できるようにする
    list_filter = ('is_removed',)

    def get_queryset(self, request):
        return Song.all_objects.all()

admin.site.register(Song, SongAdmin)


class ContactAdmin(admin.ModelAdmin):
    list_display = ('id', '__str__', 'post_time', 'is_private', 'editor', 'editor_is_banned')
    list_filter = ('is_private', 'editor__is_banned')
    list_select_related = ('editor',)
    # 荒らしの問い合わせから、送信した編集者の変更画面を開いてis_bannedにできるようにする（#1342）
    fields = ('detail', 'reply_to', 'post_time', 'answer', 'is_private', 'editor_link')
    readonly_fields = ('editor_link',)

    @admin.display(description='BAN', boolean=True, ordering='editor__is_banned')
    def editor_is_banned(self, obj):
        return None if obj.editor is None else obj.editor.is_banned

    @admin.display(description='編集者')
    def editor_link(self, obj):
        if obj.editor_id is None:
            return '-'
        return format_html('<a href="{}">{}</a>', reverse('admin:subekashi_editor_change', args=[obj.editor_id]), obj.editor)

admin.site.register(Contact, ContactAdmin)


class EditorAdmin(admin.ModelAdmin):
    list_display = ('id', 'is_open', 'is_forced_open', 'is_banned')
    list_filter = ('is_banned',)

admin.site.register(Editor, EditorAdmin)


class ApiKeyAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'is_active', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('name',)
    # keyは作成時に自動で発行する。管理サイトでは読み取り専用で表示してコピーできるようにする
    readonly_fields = ('key', 'created_at')

admin.site.register(ApiKey, ApiKeyAdmin)


class HistoryAdmin(admin.ModelAdmin):
    pass

admin.site.register(History, HistoryAdmin)


class AuthorAdmin(admin.ModelAdmin):
    list_display = ('id', 'name')
    search_fields = ('name',)
    ordering = ('id',)

admin.site.register(Author, AuthorAdmin)


class AuthorAliasAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'author', 'alias_type')
    search_fields = ('name', 'author__name')
    list_filter = ('alias_type',)

admin.site.register(AuthorAlias, AuthorAliasAdmin)


class AuthorLinkAdmin(admin.ModelAdmin):
    list_display = ('id', 'author', 'url')
    search_fields = ('author__name', 'url')

admin.site.register(AuthorLink, AuthorLinkAdmin)


class SongLinkAdmin(admin.ModelAdmin):
    list_display = ('id', 'url', 'is_removed', 'allow_dup')
    search_fields = ('url', 'songs__title')
    list_filter = ('is_removed', 'allow_dup')

admin.site.register(SongLink, SongLinkAdmin)


class StatsAdmin(admin.ModelAdmin):
    list_display = ('id', 'year', 'month', 'songrange', 'song_count', 'total_view', 'total_like', 'total_authors', 'total_imitated_authors', 'total_imitateds')
    list_filter = ('songrange',)
    ordering = ('-year', '-month', 'songrange')

admin.site.register(Stats, StatsAdmin)


class PrushAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'date')
    search_fields = ('name',)

admin.site.register(Prush, PrushAdmin)


class SongTimelineAdmin(admin.ModelAdmin):
    list_display = ('id', 'song', 'year', 'row', 'is_lyrics_blank')
    list_filter = ('year', 'is_lyrics_blank')
    # 曲の選択肢が約14000件になるため、セレクトボックスではなくidで指定する
    raw_id_fields = ('song',)

admin.site.register(SongTimeline, SongTimelineAdmin)


class AiAdmin(admin.ModelAdmin):
    list_display = ('id', 'lyrics', 'score', 'genetype')
    # トップと/ai/に掲載する歌詞は、一覧でscoreを5にして選ぶ（#1412）
    list_editable = ('score',)
    list_filter = ('genetype', 'score')
    search_fields = ('lyrics',)
    ordering = ('-id',)

    # モデルには点数の範囲の指定が無いため、打ち間違いを防ぐためにフォームで0〜5に限る
    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == 'score':
            kwargs.update(min_value=0, max_value=Ai.SCORE_FEATURED)
        return super().formfield_for_dbfield(db_field, request, **kwargs)

admin.site.register(Ai, AiAdmin)
