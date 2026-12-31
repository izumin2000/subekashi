from django.shortcuts import render, redirect
from django.urls import reverse
from django.views import View
from config.settings import ROOT_URL
from subekashi.forms import (
    CONTACT_CATEGORY_CHOICES,
    CONTACT_REPLY_REQUIRED_CATEGORIES,
    CONTACT_REQUEST_CATEGORIES,
    ContactForm,
)
from subekashi.lib.discord import send_discord
from subekashi.lib.ip import get_ip
from subekashi.models import Contact, Editor
from config.local_settings import CONTACT_DISCORD_URL


class ContactView(View):
    def dispatch(self, request, *args, **kwargs):
        self.contact_qs = Contact.get_answered()
        return super().dispatch(request, *args, **kwargs)

    def get_base_context(self):
        return {
            "metatitle": "お問い合わせ",
            "contact_qs": self.contact_qs,
            "category_choices": CONTACT_CATEGORY_CHOICES,
            "reply_required_categories": CONTACT_REPLY_REQUIRED_CATEGORIES,
        }

    def get(self, request):
        return render(request, 'subekashi/contact.html', self.get_base_context())

    def post(self, request):
        context = self.get_base_context()
        form = ContactForm(request.POST)

        if not form.is_valid():
            context["result"] = next(iter(form.errors.values()))[0]
            return render(request, 'subekashi/contact.html', context)

        category = form.cleaned_data['category']
        detail = form.cleaned_data['detail']
        reply_to = form.cleaned_data['reply_to']

        ip = get_ip(request)
        editor = Editor.get_or_create_from_ip(ip)
        is_private = category in CONTACT_REQUEST_CATEGORIES
        contact = Contact.create_contact(detail, editor, reply_to, is_private)

        # Discordは一般公開しているため、連絡先は送らない。非公開の依頼は、詳細に加えて、
        # 送信者を辿れるIPと編集者（公開の編集者ページがある）も送らない（#1400）
        contact_url = f"{ROOT_URL}{reverse('admin:subekashi_contact_change', args=[contact.id])}"
        if is_private:
            lines = ["内容は管理サイトで確認してください", contact_url]
        else:
            lines = [
                f"詳細：{detail}",
                f"連絡先：{'あり（管理サイトで確認してください）' if reply_to else 'なし'}",
                f"IP：{ip}",
                contact_url,
                f"編集者（BANはこちら）：{ROOT_URL}{reverse('admin:subekashi_editor_change', args=[editor.id])}",
            ]
        is_ok = send_discord(CONTACT_DISCORD_URL, "\n".join([f"種類：{category}", *lines]))

        # Contactを保存した後なので、再読み込みで同じPOSTが再送されて重複しないよう、結果はリダイレクト先のトーストで伝える
        toast = "ok" if is_ok else "error"
        return redirect(f"{reverse('subekashi:contact')}?toast={toast}")
