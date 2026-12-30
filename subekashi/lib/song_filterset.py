import django_filters
from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Case, Count, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Coalesce
from subekashi.models import Song
from subekashi.lib.query_filters import (
    filter_by_keyword,
    filter_by_imitate,
    filter_by_imitated,
    filter_by_guesser,
    filter_by_mediatypes,
    filter_by_categorys,
    filter_by_lack,
    filter_by_collab,
    filter_by_author,
    filter_by_author_exact,
)
from subekashi.lib.url import clean_url
from subekashi.lib.query_utils import has_youtube_filter_or_sort, has_view_filter_or_sort, has_like_filter_or_sort, has_upload_time_sort

# URLパラメータのソートフィールド名 → Django ORM のフィールド名マッピング
AUTHOR_SORT_MAP = {'author': 'authors__name', '-author': '-authors__name'}
# URLパラメータ値をDjango ORM向けに変換する必要があるソートのマッピング
DISTINCT_SORT_MAP = {'random': '?', **AUTHOR_SORT_MAP}
# 模倣元の数・模倣曲の数のソート → 数える Song.imitates の中間テーブルの(曲側のフィールド名, 数える相手側のフィールド名)（#542）
IMITATE_COUNT_SORT_MAP = {'imitate_count': ('from_song', 'to_song'), 'imitated_count': ('to_song', 'from_song')}


def order_by_sort(queryset, sort):
    """URLパラメータのソートをquerysetに適用する"""
    field = sort.lstrip('-')
    if field in IMITATE_COUNT_SORT_MAP:
        # imitatesをJOINすると曲が重複するため、曲ごとに数えたサブクエリで並び替える
        through_field, counted_field = IMITATE_COUNT_SORT_MAP[field]
        counts = (
            Song.imitates.through.objects
            # 削除した曲（#1239）は数えない
            .filter(**{through_field: OuterRef('pk'), f'{counted_field}__is_removed': False})
            .values(through_field)
            .annotate(count=Count('pk'))
            .values('count')
        )
        # Songに同名のフィールドが追加されても衝突しないよう、annotateの名前には"_"を付ける
        annotation = f'_{field}'
        order = f'-{annotation}' if sort.startswith('-') else annotation
        # 同じ数の曲が多いため、ページをまたいでも順序が変わらないよう登録日の遅い順で並べる
        return queryset.annotate(**{annotation: Coalesce(Subquery(counts), 0)}).order_by(order, '-id')
    return queryset.order_by(DISTINCT_SORT_MAP.get(sort, sort))


# YouTubeの情報がある曲の条件
# 曲の検索（SongFilter.qs）ではYouTube関連のフィルタ・並び替えで条件を満たさない曲を除外し、作者ページ（#606）では除外せず末尾に並べる
YOUTUBE_DATA_CONDITIONS = {
    'upload_time': Q(upload_time__isnull=False),
    'view': Q(view__gte=1),
    'like': Q(like__gte=1),
}


def order_by_sort_with_missing_last(queryset, sort):
    """検索では除外される曲も除外せず、末尾に並べて並び替える（作者ページ、#606）"""
    condition = YOUTUBE_DATA_CONDITIONS.get(sort.lstrip('-'))
    if condition is None:
        return order_by_sort(queryset, sort)
    is_missing = Case(When(condition, then=Value(0)), default=Value(1))
    return queryset.order_by(is_missing, sort, '-id')


def validate_positive_integer(value):
    """正の整数であることを検証（1以上）"""
    if value is not None and value < 1:
        raise ValidationError(f'値は1以上である必要があります: {value}')
    return value


def validate_max_length(max_length):
    """最大文字列長を検証するバリデータを返す"""
    def validator(value):
        if value and len(value) > max_length:
            raise ValidationError(
                f'文字列長は{max_length}文字以下である必要があります（現在: {len(value)}文字）'
            )
        return value
    return validator


class SearchCharField(forms.CharField):
    """前後の空白を除去するが、空白のみの入力はそのまま検索語として残す（#1125）

    標準のCharFieldは「　」や「 」を空文字にしてしまい、フィルタが適用されなくなるため
    """

    def __init__(self, *args, **kwargs):
        kwargs['strip'] = False
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        value = super().to_python(value)
        return value.strip() or value


class SearchCharFilter(django_filters.CharFilter):
    field_class = SearchCharField


class SongFilter(django_filters.FilterSet):
    """
    SongモデルのためのDjango-filter FilterSet
    """

    # 大文字小文字を区別しない部分一致テキストフィールド
    # models.pyの max_length に準拠したバリデーション
    title = SearchCharFilter(
        lookup_expr='icontains',
        validators=[validate_max_length(500)]
    )
    author = SearchCharFilter(
        method='filter_author',
        validators=[validate_max_length(500)]
    )
    lyrics = SearchCharFilter(
        lookup_expr='icontains',
        validators=[validate_max_length(10000)]
    )
    url = SearchCharFilter(
        method='filter_url',
        validators=[validate_max_length(500)]
    )

    # 完全一致フィルタ（後方互換性のため_exactサフィックスを使用）
    title_exact = SearchCharFilter(
        field_name='title',
        lookup_expr='exact',
        validators=[validate_max_length(500)]
    )
    author_exact = SearchCharFilter(
        method='filter_author_exact',
        validators=[validate_max_length(500)]
    )

    # YouTubeデータのgte/lteフィルタ
    # 負の値を許可しない
    view_gte = django_filters.NumberFilter(
        field_name='view',
        lookup_expr='gte',
        validators=[validate_positive_integer]
    )
    view_lte = django_filters.NumberFilter(
        field_name='view',
        lookup_expr='lte',
        validators=[validate_positive_integer]
    )
    like_gte = django_filters.NumberFilter(
        field_name='like',
        lookup_expr='gte',
        validators=[validate_positive_integer]
    )
    like_lte = django_filters.NumberFilter(
        field_name='like',
        lookup_expr='lte',
        validators=[validate_positive_integer]
    )
    upload_time_gte = django_filters.DateTimeFilter(field_name='upload_time', lookup_expr='gte')
    upload_time_lte = django_filters.DateTimeFilter(field_name='upload_time', lookup_expr='lte')

    # 真偽値フィルタ
    is_subeana = django_filters.BooleanFilter()
    is_joke = django_filters.BooleanFilter()
    is_draft = django_filters.BooleanFilter()
    is_original = django_filters.BooleanFilter()
    is_inst = django_filters.BooleanFilter()
    is_deleted = django_filters.BooleanFilter()
    is_limited = django_filters.BooleanFilter()
    is_questionable = django_filters.BooleanFilter()
    is_special = django_filters.BooleanFilter()

    # カスタムフィルタ
    keyword = SearchCharFilter(
        method='filter_keyword',
        validators=[validate_max_length(500)]
    )
    imitate = django_filters.NumberFilter(method='filter_imitate')
    imitated = django_filters.NumberFilter(method='filter_imitated')
    guesser = SearchCharFilter(
        method='filter_guesser',
        validators=[validate_max_length(500)]
    )
    mediatypes = django_filters.CharFilter(
        method='filter_mediatypes',
        validators=[validate_max_length(100)]
    )
    categorys = django_filters.CharFilter(
        method='filter_categorys',
        validators=[validate_max_length(100)]
    )
    # プレラ（#1064）は名前の完全一致。曲ページのタグのリンクでも使うため、部分一致にはしない（「夏プレラ」で「晩夏プレラ6」が見つからないように）
    prush = SearchCharFilter(
        field_name='prush__name',
        lookup_expr='exact',
        validators=[validate_max_length(255)]
    )
    is_lack = django_filters.BooleanFilter(method='filter_is_lack')
    is_collab = django_filters.BooleanFilter(method='filter_is_collab')
    # すべあな界隈年表に載っているか。指定した場合はすべあな界隈曲に絞り込む（filter_queryset、#1336）
    is_on_timeline = django_filters.BooleanFilter(method='filter_is_on_timeline')

    # ソート (randomをサポートするためCharFilterを使用)
    sort = django_filters.CharFilter(
        method='filter_sort',
        validators=[validate_max_length(100)]
    )

    class Meta:
        model = Song
        fields = []  # すべてのフィールドを上記で明示的に定義

    def filter_keyword(self, queryset, name, value):
        """複数フィールドにわたるキーワード検索"""
        return queryset.filter(filter_by_keyword(value))

    def filter_author(self, queryset, name, value):
        """作者名によるフィルタ（別名・双方向を含む部分一致）"""
        return queryset.filter(filter_by_author(value))

    def filter_author_exact(self, queryset, name, value):
        """作者名によるフィルタ（別名・双方向を含む完全一致）"""
        return queryset.filter(filter_by_author_exact(value))

    def filter_url(self, queryset, name, value):
        """SongLinkテーブルのURLによるフィルタ（clean_urlを適用し部分一致）"""
        value = clean_url(value)
        return queryset.filter(links__url__icontains=value)

    def filter_imitate(self, queryset, name, value):
        """imitateフィールドによるフィルタ（カンマ区切りリストをサポート）"""
        return queryset.filter(filter_by_imitate(value))

    def filter_imitated(self, queryset, name, value):
        """imitatedフィールドによるフィルタ（カンマ区切りリストをサポート）"""
        return queryset.filter(filter_by_imitated(value))

    def filter_guesser(self, queryset, name, value):
        """guesserによるフィルタ（タイトル・チャンネル・URLを検索）"""
        return queryset.filter(filter_by_guesser(value))

    def filter_mediatypes(self, queryset, name, value):
        """正規表現を使用したメディアタイプによるフィルタ"""
        return queryset.filter(filter_by_mediatypes(value))

    def filter_categorys(self, queryset, name, value):
        """カテゴリによるフィルタ（カンマ区切りリストをサポート。先頭に~を付けたカテゴリは除外する）"""
        return queryset.filter(filter_by_categorys(value))

    def filter_is_lack(self, queryset, name, value):
        """不完全な曲をフィルタ（Falseの場合は不完全な曲を除外）"""
        if value:
            return queryset.filter(filter_by_lack())
        return queryset.exclude(filter_by_lack())

    def filter_is_collab(self, queryset, name, value):
        """合作の曲（作者が2人以上の曲）をフィルタ（Falseの場合は合作の曲を除外）"""
        if value:
            return queryset.filter(filter_by_collab())
        return queryset.exclude(filter_by_collab())

    def filter_is_on_timeline(self, queryset, name, value):
        """年表に載っている曲をフィルタ（Falseの場合は年表に載っている曲を除外）"""
        return queryset.filter(timeline__isnull=not value)

    def filter_queryset(self, queryset):
        # 年表はすべあな界隈の年表のため、年表の指定がある場合はis_subeanaの指定に関わらずTrueにする（#1336）
        # 検索フォーム(search_form.js)と検索結果(song_cards)で案内しているため、条件を変更した場合はそちらも合わせて変更する
        if self.form.cleaned_data.get('is_on_timeline') is not None:
            self.form.cleaned_data['is_subeana'] = True
        return super().filter_queryset(queryset)

    def filter_sort(self, queryset, name, value):
        """ランダムソートを含むソート処理"""
        if not value:
            return queryset

        # 特別な'random'ソートを処理
        if value == 'random':
            return queryset.order_by('?')

        # 許可されたソートフィールド
        allowed_fields = {
            'id', '-id',
            'title', '-title',
            'author', '-author',
            'upload_time', '-upload_time',
            'view', '-view',
            'like', '-like',
            'post_time', '-post_time',
            'imitate_count', '-imitate_count',
            'imitated_count', '-imitated_count',
        }

        # バリデーションはフィールド名変換より前に行う必要がある。
        # 変換後の 'authors__name' は allowed_fields に含まれないため、
        # 変換後に検証すると正当な 'author' 指定が ValidationError になる。
        if value not in allowed_fields:
            raise ValidationError(f'許可されていないソートフィールドです: {value}')

        return order_by_sort(queryset, value)

    @property
    def qs(self):
        """
        YouTube関連のクエリが存在する場合、自動的にYouTubeメディアフィルタを
        追加するためにqsプロパティをオーバーライド
        """
        queryset = super().qs

        # 曲の検索画面(songs.js)は、以下で自動的に適用されるフィルタを案内しているため、条件を変更した場合はそちらも合わせて変更する

        # YouTube関連のフィルタ/ソート(upload_timeソートを含む)だがmediatypesが指定されていない場合、YouTubeフィルタを追加
        auto_youtube_applied = has_youtube_filter_or_sort(self.data) and 'mediatypes' not in self.data
        if auto_youtube_applied:
            queryset = queryset.filter(filter_by_mediatypes('youtube'))

        # upload_timeソートがある場合、upload_time が null の曲を除外
        if has_upload_time_sort(self.data):
            queryset = queryset.filter(YOUTUBE_DATA_CONDITIONS['upload_time'])

        # view関連のフィルタまたはソートがある場合、view >= 1 を適用
        if has_view_filter_or_sort(self.data):
            queryset = queryset.filter(YOUTUBE_DATA_CONDITIONS['view'])

        # like関連のフィルタまたはソートがある場合、like >= 1 を適用
        if has_like_filter_or_sort(self.data):
            queryset = queryset.filter(YOUTUBE_DATA_CONDITIONS['like'])

        # フィルタ使用時、またはrandom/authorソート時にdistinct()を適用
        # auto_youtube_applied の場合も links JOIN による重複が発生するため distinct が必要
        NEED_DISTINCT_KEY_LIST = ['author', 'author_exact', 'keyword', 'guesser', 'is_lack', 'url', 'mediatypes', 'imitate', 'imitated']
        NEED_DISTINCT_SORT_LIST = ['random', 'author', '-author']
        if any(key in self.data for key in NEED_DISTINCT_KEY_LIST) or (self.data.get('sort') in NEED_DISTINCT_SORT_LIST) or auto_youtube_applied:
            # 並び替えは作り直したquerysetに適用するため、idの抽出では外す
            # （外さないとサブクエリでも模倣曲の数等を数えて並び替えてしまい、件数の取得と検索の両方が遅くなる）
            ids = queryset.order_by().values('id').distinct()
            # Song.objects.filter(...) で新規 queryset を作るため、song_search.py で設定した
            # select_related・prefetch_related は引き継がれない。ここで明示的に再設定する。
            queryset = Song.objects.select_related('prush').prefetch_related('links', 'authors').filter(id__in=Subquery(ids))
            sort = self.data.get('sort')
            if sort:
                queryset = order_by_sort(queryset, sort)

        return queryset
