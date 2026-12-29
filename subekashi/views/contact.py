from django.shortcuts import render, redirect
from django.urls import reverse
from django.views import View
from config.settings import ROOT_URL
from subekashi.forms import ContactForm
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
        }

    def get(self, request):
        return render(request, 'subekashi/contact.html', self.get_base_context())

    def post(self, request):
        context = self.get_base_context()
        form = ContactForm(request.POST)

        if not form.is_valid():
            context["result"] = "入力必須項目を入力してください。"
            return render(request, 'subekashi/contact.html', context)

        category = form.cleaned_data['category']
        detail = form.cleaned_data['detail']
        
        ip = get_ip(request)
        editor = Editor.get_or_create_from_ip(ip)
        contact = Contact.create_contact(detail, editor)

        content = f"\
            種類：{category}\n\
            詳細：{detail}\n\
            IP：{ip}\n\
            {ROOT_URL}{reverse('admin:subekashi_contact_change', args=[contact.id])}\n\
            編集者（BANはこちら）：{ROOT_URL}{reverse('admin:subekashi_editor_change', args=[editor.id])}\n\
        "
        is_ok = send_discord(CONTACT_DISCORD_URL, content)

        # Contactを保存した後なので、再読み込みで同じPOSTが再送されて重複しないよう、結果はリダイレクト先のトーストで伝える
        toast = "ok" if is_ok else "error"
        return redirect(f"{reverse('subekashi:contact')}?toast={toast}")
