
from rest_framework import viewsets, serializers, status
from rest_framework.exceptions import APIException
from subekashi.models import Ai
from ...serializer import AiSerializer

# 検証を通った後に、管理サイトで歌詞が掲載・削除された場合の応答
class AiUpdateConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "歌詞が掲載または削除されたため、評価を変更できません。"
    default_code = "conflict"


class AiAPI(viewsets.ModelViewSet):
    queryset = Ai.objects.all()
    serializer_class = AiSerializer
    
    def create(self, request, *args, **kwargs):
        raise serializers.ValidationError("メソッドCREATEは受け付けていません")
    
    def update(self, request, *args, **kwargs):
        if set(request.data.keys()) - {'score'}:
            raise serializers.ValidationError("フィールドscore以外の変更は受け付けていません")
        
        return super().update(request, *args, **kwargs)
    
    def partial_update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)
    
    def perform_update(self, serializer):
        # 項目の無いPATCHでは何も更新しない
        if not serializer.validated_data:
            return
        
        score = serializer.validated_data['score']
        if not Ai.update_unfeatured_score(serializer.instance.pk, score):
            raise AiUpdateConflict()
        serializer.instance.score = score
    
    def destroy(self, request, *args, **kwargs):
        raise serializers.ValidationError("メソッドDELETEは受け付けていません")
    
    @property
    def default_response_headers(self):
        headers = viewsets.ModelViewSet.default_response_headers.fget(self)
        headers["Access-Control-Allow-Origin"] = "*"
        return headers
