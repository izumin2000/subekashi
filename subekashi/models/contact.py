from django.utils import timezone
from django.db import models
from .editor import Editor


# すべかしへの問い合わせとその回答の情報
# editorは送信した編集者。管理サイトからBANするために紐づける（#1342）。紐づけ以前の問い合わせは、IPを保存していないためNone
class Contact(models.Model):
    detail = models.TextField(max_length = 10000)
    post_time = models.DateField()
    answer = models.TextField(blank = True, null = True, max_length = 10000)
    editor = models.ForeignKey(Editor, null = True, blank = True, on_delete = models.SET_NULL, related_name = "contacts")
    # 送信者の連絡先（#1400）。回答済みの問い合わせは公開されるが、連絡先はサイトにもAPIにも出さない
    reply_to = models.CharField(blank = True, default = "", max_length = 200)
    # 問い合わせの種類。依頼の問い合わせに回答するときに、管理サイトで警告する（#1429）。保存していなかった頃の問い合わせは空文字
    category = models.CharField(blank = True, default = "", max_length = 20)

    def __str__(self):
        return self.detail[:30]

    @classmethod
    def get_answered(cls):
        # 管理サイトで回答欄を空のまま保存すると、answerはNoneではなく空文字になる
        return cls.objects.filter(answer__isnull=False).exclude(answer="").order_by("-id")

    @classmethod
    def create_contact(cls, detail, editor=None, reply_to="", category=""):
        return Contact.objects.create(
            detail=detail,
            post_time=timezone.localdate(),
            editor=editor,
            reply_to=reply_to,
            category=category,
        )
