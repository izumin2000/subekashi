import unicodedata
from django import template

register = template.Library()


@register.filter
def visible_title(title):
    # 結合文字で始まるタイトル（例：結合文字1つだけの曲）は、土台となる文字がなく幅が0で表示されるため、
    # リンクにすると押せない。結合文字を単独で表示するときの土台の点線の丸（◌）を前に付ける（#1371）
    if title and unicodedata.category(title[0]).startswith("M"):
        return "\u25cc" + title
    return title
