"""学生端路由 /api/info/"""
from django.urls import path
from .views_student import (
    QuizListView, QuizDetailView,
    QuizAttemptView, QuizAttemptAnswersView, QuizAttemptSubmitView,
    LegacyQuizSubmitView, QuizResultView,
    QuizHtmlFileUploadView, QuizHtmlMaterialView,
    HexDrawView, HexStateView, HexSkipView, HexActionView, HexOptInView, HexShuffleView,
    HexTimeStopView,
)

urlpatterns = [
    path('quizzes/', QuizListView.as_view(), name='info-quiz-list'),
    path('quizzes/<int:pk>/', QuizDetailView.as_view(), name='info-quiz-detail'),
    path('quizzes/<int:pk>/attempt/', QuizAttemptView.as_view(), name='info-quiz-attempt'),
    path('quizzes/<int:pk>/attempt/answers/', QuizAttemptAnswersView.as_view(), name='info-quiz-attempt-answers'),
    path('quizzes/<int:pk>/attempt/submit/', QuizAttemptSubmitView.as_view(), name='info-quiz-attempt-submit'),
    # HTML 编程题：上传单个 HTML 文件 / 取模板与备用素材包
    path(
        'quizzes/<int:pk>/attempt/html-files/<str:item_id>/',
        QuizHtmlFileUploadView.as_view(), name='info-quiz-html-file-upload',
    ),
    path(
        'quizzes/<int:pk>/attempt/html-files/<str:item_id>/materials/<str:asset>/',
        QuizHtmlMaterialView.as_view(), name='info-quiz-html-material',
    ),
    path('quizzes/<int:pk>/hex/opt-in/', HexOptInView.as_view(), name='info-quiz-hex-opt-in'),
    path('quizzes/<int:pk>/hex/draw/', HexDrawView.as_view(), name='info-quiz-hex-draw'),
    path('quizzes/<int:pk>/hex/state/', HexStateView.as_view(), name='info-quiz-hex-state'),
    path('quizzes/<int:pk>/hex/skip/', HexSkipView.as_view(), name='info-quiz-hex-skip'),
    path('quizzes/<int:pk>/hex/use/', HexActionView.as_view(), name='info-quiz-hex-use'),
    path('quizzes/<int:pk>/hex/shuffle/', HexShuffleView.as_view(), name='info-quiz-hex-shuffle'),
    path('quizzes/<int:pk>/hex/time-stop/', HexTimeStopView.as_view(), name='info-quiz-hex-time-stop'),
    path('quizzes/<int:pk>/submit/', LegacyQuizSubmitView.as_view(), name='info-quiz-submit-legacy'),
    path('quizzes/<int:pk>/result/', QuizResultView.as_view(), name='info-quiz-result'),
]
