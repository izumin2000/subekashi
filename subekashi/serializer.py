from rest_framework import serializers
from article.models import Article
from .models import *

class AuthorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Author
        fields = ['id', 'name']

class SongSerializer(serializers.ModelSerializer):
    authors = AuthorSerializer(many=True, read_only=True)
    # Song.urlフィールドの代わりにSongLinkテーブルから取得したURLリストを返す
    # レスポンス形式: "url": ["https://youtu.be/...", ...]
    url = serializers.SerializerMethodField()
    # imitateds は逆参照のため明示的に宣言（__all__に含まれない）
    imitateds = serializers.PrimaryKeyRelatedField(many=True, read_only=True)
    # プレラ（#1064）はidではなく名前を返す。プレラが無ければnull
    prush = serializers.SlugRelatedField(slug_field='name', read_only=True)

    def get_url(self, obj):
        return list(obj.links.values_list('url', flat=True))

    class Meta:
        model = Song
        # APIは削除した曲（#1239）を返さず常にFalseになるため、is_removedは含めない
        exclude = ['is_removed']


class SongLinkSongSerializer(serializers.ModelSerializer):
    authors = AuthorSerializer(many=True, read_only=True)
    is_lack = serializers.SerializerMethodField()

    def get_is_lack(self, obj):
        # SongLinkAPIのクエリセットでannotateされたis_lackを優先使用（N+1回避）
        if hasattr(obj, 'is_lack'):
            return obj.is_lack
        from subekashi.lib.query_filters import filter_by_lack
        return Song.objects.filter(pk=obj.pk).filter(filter_by_lack()).exists()

    class Meta:
        model = Song
        fields = ['id', 'title', 'authors', 'is_lack']


class SongLinkSerializer(serializers.ModelSerializer):
    songs = SongLinkSongSerializer(many=True, read_only=True)

    class Meta:
        model = SongLink
        fields = ['id', 'url', 'is_removed', 'allow_dup', 'songs']


class AiSerializer(serializers.ModelSerializer):
    FEATURED_ERROR = "掲載中の歌詞の評価は管理サイトでのみ変更できます。"

    class Meta:
        model = Ai
        fields = '__all__'
        # AiAPIで変更できるのはscoreのみ。lyrics・genetypeは条件付きの一意制約に含まれるため、
        # 書き込み可能だとDRF（3.18.2以降）がモデルの既定値（空文字）を補い、scoreだけのPUTで上書きされる
        read_only_fields = ['lyrics', 'genetype']
        # 掲載する点数は管理サイトでしか付けられない（#1412）。
        # requiredにしないと、scoreの無いPUTで既定値の0が補われ、未評価に戻せてしまう
        extra_kwargs = {'score': {'required': True, 'min_value': 1, 'max_value': Ai.SCORE_FEATURED - 1}}

    def validate(self, attrs):
        if self.instance and self.instance.score == Ai.SCORE_FEATURED:
            raise serializers.ValidationError(self.FEATURED_ERROR)
        return attrs

    # 検証の後に管理サイトで掲載・削除された歌詞を上書きしないように、掲載中でない行のscoreだけを更新する
    def update(self, instance, validated_data):
        if not validated_data:
            return instance
        if not Ai.objects.filter(pk=instance.pk).exclude(score=Ai.SCORE_FEATURED).update(**validated_data):
            raise serializers.ValidationError(self.FEATURED_ERROR)
        instance.score = validated_data['score']
        return instance

    
class AdSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ad
        fields = '__all__'


class AuthorAliasSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuthorAlias
        fields = ['name', 'alias_type']


# 作者のAPI（#1243）は、曲のAPIのauthorsと違い作者が登録した別名・リンクも返す
class AuthorDetailSerializer(serializers.ModelSerializer):
    aliases = AuthorAliasSerializer(many=True, read_only=True)
    links = serializers.SlugRelatedField(slug_field='url', many=True, read_only=True)

    class Meta:
        model = Author
        fields = ['id', 'name', 'aliases', 'links']


class PrushSerializer(serializers.ModelSerializer):
    class Meta:
        model = Prush
        fields = ['id', 'name', 'date']


class HistorySerializer(serializers.ModelSerializer):
    # 編集者はidだけを返す。編集履歴を非公開にしている編集者は、画面の「編集者: 非公開」と同じくnullにする
    editor = serializers.SerializerMethodField()

    def get_editor(self, obj):
        if obj.editor.is_open or obj.editor.is_forced_open:
            return obj.editor_id
        return None

    class Meta:
        model = History
        fields = ['id', 'song', 'author', 'title', 'history_type', 'create_time', 'changes', 'editor']


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contact
        fields = ['id', 'detail', 'post_time', 'answer']


class WordSerializer(serializers.ModelSerializer):
    class Meta:
        model = Word
        fields = '__all__'


class StatsSerializer(serializers.ModelSerializer):
    class Meta:
        model = Stats
        fields = '__all__'


class ArticleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Article
        # APIは非公開の記事を返さず常にTrueになるため、is_openは含めない
        exclude = ['is_open']


class IsOpenSerializer(serializers.Serializer):
    ip = serializers.CharField()
    is_open = serializers.BooleanField(required=False)


class NewsSerializer(serializers.Serializer):
    # article_idは記事のURL（/articles/<article_id>/）になるため、英数字・_・-のみ許可する
    article_id = serializers.SlugField(max_length=100)
    title = serializers.CharField()
