from subekashi.constants.constants import ALLOW_MEDIAS, ALL_MEDIAS
from config.local_settings import ERROR_DISCORD_URL
from subekashi.lib.discord import send_discord
from urllib.parse import urlparse, urlunparse, urlencode, parse_qs
import re
import requests

_YOUTUBE_RE = re.compile(
    r'https?://(?:www\.|m\.)?(?:youtube\.com/(?:.*[?&]v=|shorts/|live/)|youtu\.be/)([a-zA-Z0-9_-]{11})'
)

# ニコニコ動画の動画のURL。動画IDは「sm」「nm」「so」か数字のみ（「ss」のショート動画・「lv」の生放送などは対象外）
# 動画IDの形を足すときは、この正規表現と、test_lib_url.py・test_lib_embed.pyのテストを一緒に直す
# 「nicovideo.jp/watch/sm1」「www.nicovideo.jp/watch/sm1」のように「https://」の無いURLも対象にする（検索のキーワードとして渡される）
# 動画IDの後ろは「/」「?」「#」か末尾であればよく、「/watch/sm1/foo」のような余分なパスは無視する（以前の埋め込みの判定と同じ）
# 大文字小文字は区別しない（ホストは区別しないのが正しい。動画IDはget_nicovideo_idで小文字に揃える）
_NICOVIDEO_RE = re.compile(
    r'(?:https?://)?(?:(?:www\.|sp\.)?nicovideo\.jp/watch/|nico\.ms/)((?:sm|nm|so)?[0-9]+)(?:[/?#]|$)',
    re.IGNORECASE,
)

# av番号は、BV番号に変換できる2^51未満（15桁以下）のみ対象にする
_BILIBILI_VIDEO_PATH_RE = re.compile(r'/video/(?:(BV1[0-9A-Za-z]{9})|av([1-9][0-9]{0,14}))/?')
_BILIBILI_BV_ALPHABET = "FcwAPNKTMug3GV5Lj7EJnHpWsx4tb8haYeviqBz6rkCy12mUSDQX9RdoZf"
_BILIBILI_BV_ORDER = (8, 7, 0, 5, 1, 3, 2, 4, 6)

_SOUNDCLOUD_HOSTS = ('soundcloud.com', 'www.soundcloud.com', 'm.soundcloud.com')
_SOUNDCLOUD_SHORT_HOST = 'on.soundcloud.com'
_SOUNDCLOUD_RESOLVE_TIMEOUT = 3
_SOUNDCLOUD_RESOLVE_LIMIT = 5

_ALLOW_MEDIA_RES = [(re.compile(m["regex"]), m) for m in ALLOW_MEDIAS]
_ALL_MEDIA_RES = [(re.compile(m["regex"]), m) for m in ALL_MEDIAS]


# YouTubeの動画URLかどうか
def is_youtube_url(url):
    return _YOUTUBE_RE.search(url) is not None


def get_youtube_id(url):
    match = _YOUTUBE_RE.search(url)
    return match.group(1) if match else url


# YouTubeの動画URLを短縮する
def format_youtube_url(url):
    match = _YOUTUBE_RE.search(url)
    if not match:
        return url
    return f"https://youtu.be/{match.group(1)}"


# ニコニコ動画の動画のURLから動画IDを取り出す。動画のURLでなければNoneを返す
# 動画IDは小文字が正しい形のため、大文字で書かれていても小文字に揃える
# clean_urlは前後の空白を取り除かず、取り除いてから呼ばない経路（/api/songlink/など）もあるため、前後の空白は無視する
def get_nicovideo_id(url):
    match = _NICOVIDEO_RE.match(url.strip())
    return match.group(1).lower() if match else None


# ニコニコ動画の動画のURLを「https://nico.ms/<動画ID>」に短縮する（#1374）
# スマホ版（sp.）・「?ref=」などのクエリも消す。ユーザー・マイリスト・生放送など、動画以外のURLは変えない
def format_nicovideo_url(url):
    video_id = get_nicovideo_id(url)
    if not video_id:
        return url
    return f"https://nico.ms/{video_id}"


# XのURLのクエリを削除
def format_x_url(url):
    parsed_url = urlparse(url)

    # X/TwitterのURLのみ処理
    if parsed_url.netloc not in ('twitter.com', 'x.com'):
        return url

    return urlunparse(parsed_url._replace(scheme='https', netloc='x.com', query='', fragment=''))


# ビリビリ動画のav番号をBV番号に変換する
def convert_av_to_bv(aid):
    code = ((1 << 51) | aid) ^ 23442827791579
    chars = [""] * 9
    for i in _BILIBILI_BV_ORDER:
        code, rest = divmod(code, 58)
        chars[i] = _BILIBILI_BV_ALPHABET[rest]
    return "BV1" + "".join(chars)


# ビリビリ動画の動画のURLを「https://bilibili.com/video/BV<id>」に揃える（#1246）
# av番号はBV番号に変換する。複数のパートがある動画は、パートごとに別の曲のことがあるため、2パート目以降の「?p=<n>」のみ残す
def format_bilibili_url(url):
    parsed_url = urlparse(url)

    if parsed_url.netloc not in ('bilibili.com', 'www.bilibili.com', 'm.bilibili.com'):
        return url

    match = _BILIBILI_VIDEO_PATH_RE.fullmatch(parsed_url.path)
    if not match:
        return url

    bvid = match.group(1) or convert_av_to_bv(int(match.group(2)))
    page = parse_qs(parsed_url.query).get('p', [''])[0].lstrip('0')
    query = f"p={page}" if page.isdecimal() and page != '1' else ''
    return urlunparse(('https', 'bilibili.com', f'/video/{bvid}', '', query, ''))


# SoundCloudの曲のURLを「https://soundcloud.com/<ユーザー>/<曲>」に揃える（#1329）
# 「?in=」（開いたセット）・「?si=」・「?utm_*」などは曲の特定に要らないため消す。非公開の曲を指す「secret_token」のみ残す
# 短縮URL（on.soundcloud.com）は、転送先を取得しないと曲が分からないため、https・クエリの違いのみ揃える
def format_soundcloud_url(url):
    parsed_url = urlparse(url)
    path = parsed_url.path.rstrip('/')

    if parsed_url.netloc == _SOUNDCLOUD_SHORT_HOST:
        return urlunparse(('https', _SOUNDCLOUD_SHORT_HOST, path, '', '', ''))

    if parsed_url.netloc not in _SOUNDCLOUD_HOSTS:
        return url

    secret_token = parse_qs(parsed_url.query).get('secret_token', [''])[0]
    query = urlencode({'secret_token': secret_token}) if secret_token else ''
    return urlunparse(('https', 'soundcloud.com', path, '', query, ''))


# SoundCloudの短縮URL（on.soundcloud.com）の転送先を取得し、format_soundcloud_urlで揃えたURLを返す（#1329）
# 短縮URLでない場合や、転送先を取得できなかった場合・転送先が曲などのSoundCloudのURLでない場合は、元のURLを返す
# 通信するのはon.soundcloud.comのみで、リダイレクトは追わずLocationだけを読む
def resolve_soundcloud_short_url(url):
    parsed_url = urlparse(url)
    if parsed_url.netloc != _SOUNDCLOUD_SHORT_HOST or not parsed_url.path.strip('/'):
        return url

    try:
        response = requests.get(
            f"https://{_SOUNDCLOUD_SHORT_HOST}{parsed_url.path}",
            allow_redirects=False,
            timeout=_SOUNDCLOUD_RESOLVE_TIMEOUT,
        )
    except requests.RequestException:
        return url

    resolved_url = format_soundcloud_url(response.headers.get('Location', ''))
    resolved = urlparse(resolved_url)
    if resolved.netloc != 'soundcloud.com' or not resolved.path.strip('/'):
        return url
    return resolved_url


# urlsの短縮URLを、resolve_soundcloud_short_urlで転送先に解決したリストを返す（#1329）
# skip_urlsにあるURLは解決しない。同じ短縮URLは1回だけ解決する
# 1回の保存で多数の短縮URLを渡されても長く待たされないよう、異なる短縮URLは_SOUNDCLOUD_RESOLVE_LIMIT件までしか解決しない（超えた分は元のURLのまま返す）
def resolve_soundcloud_short_urls(urls, skip_urls=()):
    resolved_urls = {}
    result = []
    for url in urls:
        if url in skip_urls or urlparse(url).netloc != _SOUNDCLOUD_SHORT_HOST:
            result.append(url)
            continue
        if url not in resolved_urls:
            resolved_urls[url] = resolve_soundcloud_short_url(url) if len(resolved_urls) < _SOUNDCLOUD_RESOLVE_LIMIT else url
        result.append(resolved_urls[url])
    return result


# URLを短縮しフォーマットする
def clean_url(urls):
    urls = urls.replace(" ,", ",").replace(", ", ",")
    urls = urls.replace("//www.", "//")
    urls = urls.replace("https://www.google.com/url?q=", "")
    url_list = urls.split(",")
    url_list = list(map(format_youtube_url, url_list))
    url_list = list(map(format_nicovideo_url, url_list))
    url_list = list(map(format_x_url, url_list))
    url_list = list(map(format_bilibili_url, url_list))
    url_list = list(map(format_soundcloud_url, url_list))
    url_list = [u.rstrip('/') for u in url_list]
    return ",".join(url_list)


# urlが許可されているドメインならその情報を返す
# 許可されていないならFalseを返す
def get_allow_media(url):
    domain = urlparse(url).netloc

    for pattern, media in _ALLOW_MEDIA_RES:
        if pattern.search(domain):
            return media

    return False


# 全urlのドメインの情報を返す
# Falseを返すことはない
def get_all_media(url):
    domain = urlparse(url).netloc
    last_index = len(_ALL_MEDIA_RES) - 1

    for i, (pattern, media) in enumerate(_ALL_MEDIA_RES):
        if not pattern.search(domain):
            continue

        # 最後のエントリは想定外URLのフォールバック
        if i == last_index:
            send_discord(ERROR_DISCORD_URL, f"想定外のURLが添付されました：{url}")

        return media

    send_discord(ERROR_DISCORD_URL, "get_all_mediaにエラーが発生しました")
    return False