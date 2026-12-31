import logging

from django.db import Error, connection
from django.http import HttpResponse
from django.views.decorators.cache import never_cache

logger = logging.getLogger(__name__)


# 死活監視（.github/workflows/healthcheck.yml）が使う。アプリが応答し、DBに接続できれば200を返す（#1359）
@never_cache
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Error:
        logger.exception("ヘルスチェックでDBに接続できませんでした")
        return HttpResponse("error", content_type="text/plain", status=503)
    return HttpResponse("ok", content_type="text/plain")
