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

    def __str__(self):
        return self.detail[:30]

    @classmethod
    def get_answered(cls):
        return cls.objects.filter(answer__isnull=False).order_by("-id")

    @classmethod
    def create_contact(cls, detail, editor=None):
        return Contact.objects.create(
            detail=detail,
            post_time=timezone.localdate(),
            editor=editor,
        )
