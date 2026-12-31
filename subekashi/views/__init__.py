from subekashi.views.ad import ad
from subekashi.views.api.ad import AdAPI
from subekashi.views.ad_complete import AdCompleteView
from subekashi.views.ai import AiView
from subekashi.views.ai_result import AiResultView
from subekashi.views.api.ai import AiAPI, AiWordSwapView
from subekashi.views.api.word import WordCandidatesView
from subekashi.views.author import AuthorView
from subekashi.views.author_stats import AuthorStatsView
from subekashi.views.author_alias import (
    AuthorAliasesView,
    AuthorAliasNewView,
    AuthorAliasEditView,
    AuthorAliasDeleteView,
    AuthorUnifyNameConfirmView,
    AuthorUnifyNameSetView,
)
from subekashi.views.channel import ChannelView
from subekashi.views.contact import ContactView
from subekashi.views.editor import EditorView
from subekashi.views.editor_report import EditorReportView, HistoryReportView
from subekashi.views.histories import HistoriesView
from subekashi.views.api.editor import EditorIsOpenView
from subekashi.views.api.news import NewsAPIView
from subekashi.views.api.open_data import AuthorAPI, PrushAPI, HistoryAPI, ContactAPI, WordAPI, StatsAPI, ArticleAPI
from subekashi.views.errors import *
from subekashi.views.file import *
from subekashi.views.ogp import ogp_image
from subekashi.views.songs import SongsView
from subekashi.views.stats import StatsView
from subekashi.views.setting import SettingView, SaveSettingsView
from subekashi.views.song import SongView
from subekashi.views.song_delete import SongDeleteView
from subekashi.views.song_edit import SongEditView
from subekashi.views.song_history import SongHistoryView
from subekashi.views.song_new import SongNewView
from subekashi.views.song_restore import SongRestoreView
from subekashi.views.api.song import SongAPI
from subekashi.views.api.song_edit_init import SongEditInitView
from subekashi.views.api.songlink import SongLinkAPI
from subekashi.views.top import TopView
from subekashi.views.components.song_cards import song_cards
from subekashi.views.components.song_guessers import song_guessers
from subekashi.views.components.top_songs import top_songs
from subekashi.views.components.toast import toast
