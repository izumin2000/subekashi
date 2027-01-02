import re
import unicodedata
from django import forms
from django.db.models import Q
from subekashi.models import AuthorAlias, Song


CONTACT_CATEGORY_CHOICES = [
    ("不具合の報告", "不具合の報告"),
    ("提案", "提案"),
    ("質問", "質問"),
    ("記事投稿", "記事投稿"),
    ("曲の限定公開化依頼", "曲の限定公開化依頼"),
    ("名義の掲載拒否", "名義の掲載拒否"),
    ("その他", "その他"),
]

# 本人からの依頼の種類。やり取りが必要なため連絡先を必須にし、依頼の内容はDiscordに通知しない
CONTACT_REQUEST_CATEGORIES = ["曲の限定公開化依頼", "名義の掲載拒否"]

# 連絡先を必須にする種類。記事投稿は掲載にあたってやり取りが必要だが、内容は依頼と違いDiscordにも通知する（#1354）
CONTACT_REPLY_REQUIRED_CATEGORIES = ["記事投稿", *CONTACT_REQUEST_CATEGORIES]

# セキュリティの都合上、連絡先にメールアドレスは受け付けない。XのID等（@から始まる）は一致しない。
# 判定を変える場合は、static/subekashi/js/contact.jsのEMAIL_ADDRESS_PATTERNも合わせる
EMAIL_ADDRESS_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[\w-]+(\.[\w-]+)+")


class ContactForm(forms.Form):
    category = forms.ChoiceField(
        choices=CONTACT_CATEGORY_CHOICES,
        error_messages={
            'required': '入力必須項目を入力してください。',
            'invalid_choice': '入力必須項目を入力してください。',
        },
    )
    detail = forms.CharField(
        widget=forms.Textarea,
        max_length=10000,
        error_messages={'required': '入力必須項目を入力してください。'},
    )
    reply_to = forms.CharField(
        max_length=200,
        required=False,
        error_messages={'max_length': '連絡先は200文字以内で入力してください。'},
    )

    def clean_reply_to(self):
        reply_to = self.cleaned_data['reply_to']

        # 全角の「＠」「．」で書かれたメールアドレスも弾く
        if EMAIL_ADDRESS_PATTERN.search(unicodedata.normalize('NFKC', reply_to)):
            raise forms.ValidationError('連絡先にメールアドレスは入力できません。')

        return reply_to

    def clean(self):
        cleaned_data = super().clean()

        # メールアドレスで弾いた場合はcleaned_dataにreply_toが無いため、エラーは重ならない
        if cleaned_data.get('category') in CONTACT_REPLY_REQUIRED_CATEGORIES and cleaned_data.get('reply_to') == '':
            self.add_error('reply_to', '連絡先を入力してください。')

        return cleaned_data


class EditorReportForm(forms.Form):
    reason = forms.CharField(
        widget=forms.Textarea,
        max_length=1000,
        error_messages={
            'required': '報告理由を入力してください。',
            'max_length': '報告理由は1000文字以内で入力してください。',
        },
    )


class SongDeleteForm(forms.Form):
    reason = forms.CharField(
        widget=forms.Textarea,
        error_messages={'required': '削除理由を入力してください。'},
    )


class SongRestoreForm(forms.Form):
    reason = forms.CharField(
        widget=forms.Textarea,
        error_messages={'required': '取り消し理由を入力してください。'},
    )


class AuthorAliasForm(forms.Form):
    name = forms.CharField(
        max_length=500,
        error_messages={'required': '別名を入力してください。'},
    )
    alias_type = forms.ChoiceField(
        choices=AuthorAlias.CHOICES,
        error_messages={
            'required': '種別を選択してください。',
            'invalid_choice': '種別を選択してください。',
        },
    )

    def __init__(self, *args, author=None, editing_alias=None, **kwargs):
        self.author = author
        self.editing_alias = editing_alias
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data['name']

        if self.author is not None and name == self.author.name:
            raise forms.ValidationError('作者自身の名前は別名として登録できません。')

        return name

    def clean(self):
        # alias_typeがname以降に定義されているため、cleaned_data['alias_type']が
        # 使えるclean()側で重複チェックを行う（#1044）
        cleaned_data = super().clean()
        name = cleaned_data.get('name')
        alias_type = cleaned_data.get('alias_type')
        if name is None or alias_type is None:
            return cleaned_data

        conflict_qs = AuthorAlias.objects.filter(name=name)
        if self.editing_alias is not None:
            conflict_qs = conflict_qs.exclude(pk=self.editing_alias.pk)

        if alias_type == "group" and self.author is not None:
            # 同じグループ名を別のauthorが登録することは許可するが、同じauthorによる
            # 重複登録や、group以外の種別（past/another等）・Authorとの名前衝突は
            # 従来通りブロックする
            conflict_qs = conflict_qs.exclude(Q(alias_type="group") & ~Q(author=self.author))

        if conflict_qs.exists():
            self.add_error('name', 'その別名は既に登録されています。')

        return cleaned_data


class AuthorUnifyNameForm(forms.Form):
    """名義の統一先の選択フォーム（#1008、#1137）

    選択肢はauthor自身の現在の名前 + alias_type="past"の別名のみ。
    選んだ名前と同名の別のAuthorが存在する場合、AuthorUnifyNameSetView側で
    そのAuthorを統一先とする。
    """
    # 候補にはAuthor.name（max_length=255）だけでなくAuthorAlias.name（past、
    # max_length=500のまま）も含まれるため、500に合わせる（#593コードレビュー対応）
    name = forms.CharField(
        max_length=500,
        error_messages={'required': '名義を選択してください。'},
    )

    def __init__(self, *args, author=None, **kwargs):
        self.author = author
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data['name']

        candidates = {self.author.name} | set(
            self.author.aliases.filter(alias_type="past").values_list("name", flat=True)
        )
        if name not in candidates:
            raise forms.ValidationError('選択できない名義です。')

        return name


class SongEditForm(forms.Form):
    title = forms.CharField(
        max_length=500,
        error_messages={'required': 'タイトルが未入力です。'},
    )
    # authors・urlはカンマ区切りで複数値を受け付けるため、フォーム全体へのmax_length指定は
    # 個々の値の長さを正しく制限できない（分割後の各値の長さはview側で個別に検証している。
    # authors→validate_author_name_lengths()、url→validate_song_url()、#1085）
    authors = forms.CharField(
        error_messages={'required': '作者は空白にできません。'},
    )
    url = forms.CharField(required=False)
    # urlのうち、重複を許可して登録するURL（#1285）
    allow_dup_url = forms.CharField(required=False)
    imitate = forms.CharField(required=False)
    lyrics = forms.CharField(required=False, max_length=10000, widget=forms.Textarea)
    is_original = forms.BooleanField(required=False)
    is_deleted = forms.BooleanField(required=False)
    is_joke = forms.BooleanField(required=False)
    is_inst = forms.BooleanField(required=False)
    is_subeana = forms.BooleanField(required=False)
    is_draft = forms.BooleanField(required=False)
    is_questionable = forms.BooleanField(required=False)
    # 未指定の場合は編集前のカテゴリのままにする（#423）
    category = forms.ChoiceField(
        choices=Song.CHOICES,
        required=False,
        error_messages={'invalid_choice': 'カテゴリが不正です。'},
    )
