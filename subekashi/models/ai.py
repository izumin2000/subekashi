from django.db import models


# 全て蛇の目の所為です。が作成した歌詞の情報
class Ai(models.Model):
    # 単語入れ替え（janome）で作成されたAiレコードのgenetype。
    # レガシーのGPTインポート（"model"）は廃止済みのため、現在使われるのはこれのみ
    GENETYPE_JANOME = "janome"
    # トップ・/ai/に掲載する点数。公開APIでは付けられず、管理サイトで付ける（#1412）
    SCORE_FEATURED = 5

    lyrics = models.CharField(default = "", max_length = 100)
    score = models.IntegerField(default = 0)
    genetype = models.CharField(default = "", max_length = 100)

    class Meta:
        # 【MySQL移行対応】(#593)
        # 下記のUniqueConstraint(condition=...)は「部分インデックス」であり、
        # SQLite・PostgreSQLではサポートされるが、MySQLではDjangoが未サポートのため
        # 実際のDB制約としては作成されない（`python manage.py check`でmodels.W036の
        # system check warningが出るのみで、例外にはならず静かにスキップされる。
        # この警告自体は無害で、実害はマイグレーションで別途対応済み）。
        # MySQL上では、subekashi/migrations/0001_squashed_0058_apikey.py
        # で生成列（Generated Column）＋通常のユニークインデックスによる代替実装を
        # 追加しており、manage.py aiのTOCTOU対策もSQLite・
        # PostgreSQL・MySQLいずれでも機能する。詳細は
        # subekashi/models/author.pyの同種コメントも参照
        constraints = [
            # genetype="janome"のみを対象にする（レガシーgenetype="model"等には
            # 既に(lyrics, genetype)の重複が存在するため、全genetype共通の制約には出来ない）
            models.UniqueConstraint(
                fields=["lyrics"],
                # Metaのネストしたクラス本体からはクラス変数GENETYPE_JANOMEを
                # 直接参照できない（Pythonの仕様上、入れ子クラスは外側のクラス
                # スコープを継承しない）ため、リテラル文字列を直接指定する
                condition=models.Q(genetype="janome"),
                name="unique_janome_lyrics",
            ),
        ]

    def __str__(self):
        return self.lyrics

    # 読み込んだ後に掲載・削除された歌詞を上書きしないように、掲載中でない行の点数だけを書き換える。
    # 書き換える行が無ければFalseを返す
    @classmethod
    def update_unfeatured_score(cls, pk, score):
        return bool(cls.objects.filter(pk=pk).exclude(score=cls.SCORE_FEATURED).update(score=score))

    @classmethod
    def get_top_scored(cls):
        return cls.objects.filter(genetype=cls.GENETYPE_JANOME, score=cls.SCORE_FEATURED)

    @classmethod
    def get_high_scored_janome(cls):
        return cls.objects.filter(genetype=cls.GENETYPE_JANOME, score=cls.SCORE_FEATURED).order_by('?')[:300]

    @classmethod
    def get_unscored_janome(cls):
        return cls.objects.filter(genetype=cls.GENETYPE_JANOME, score=0)

    @classmethod
    def get_all_janome(cls):
        return cls.objects.filter(genetype=cls.GENETYPE_JANOME)
