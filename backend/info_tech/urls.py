from django.urls import path
from .views import (
    ClassListView, UnitListView, UnitDeleteView, UnitUpdateView,
    QuestionListView, QuestionCreateView,
    QuestionUpdateView, QuestionDeleteView,
    QuestionImportView,
    OperationQuestionListView, OperationQuestionCreateView,
    OperationQuestionUpdateView, OperationQuestionDeleteView,
    OperationQuestionImportView, OperationHtmlTemplateInspectView,
    OperationScenarioListView, OperationScenarioCreateView,
    OperationScenarioUpdateView, OperationScenarioDeleteView,
    QuizSessionListView, QuizSessionCreateView,
    QuizSessionUpdateView, QuizSessionDeleteView,
    QuizSessionToggleView, QuizSessionStatusView, QuizAttemptResetView,
    QuizStatsOverviewView, QuizStatsSessionView,
    QuizStatsSessionDetailView, QuizStatsGradeView,
    QuizStatsSubmissionsView, QuizSubmissionReviewView,
    QuizHtmlSubmissionFileView,
    HexCatalogView,
)
from .views_upload import QuestionImageUploadView
from .answer_analysis import (
    AnswerAnalysisSessionListView, AnswerAnalysisFiltersView, AnswerAnalysisView,
)

urlpatterns = [
    path('admin/info/classes/', ClassListView.as_view(), name='info-classes-list'),

    # Unit
    path('admin/info/units/', UnitListView.as_view(), name='info-units-list'),
    path('admin/info/units/<int:pk>/', UnitUpdateView.as_view(), name='info-units-update'),
    path('admin/info/units/<int:pk>/delete/', UnitDeleteView.as_view(), name='info-units-delete'),

    # Question CRUD
    path('admin/info/questions/', QuestionListView.as_view(), name='info-questions-list'),
    path('admin/info/questions/create/', QuestionCreateView.as_view(), name='info-questions-create'),
    path('admin/info/questions/<int:pk>/', QuestionUpdateView.as_view(), name='info-questions-update'),
    path('admin/info/questions/<int:pk>/delete/', QuestionDeleteView.as_view(), name='info-questions-delete'),

    # Bulk import
    path('admin/info/questions/import/', QuestionImportView.as_view(), name='info-questions-import'),

    # Operation question CRUD
    path('admin/info/operation-questions/', OperationQuestionListView.as_view(), name='info-operation-questions-list'),
    path('admin/info/operation-questions/create/', OperationQuestionCreateView.as_view(), name='info-operation-questions-create'),
    path('admin/info/operation-questions/<int:pk>/', OperationQuestionUpdateView.as_view(), name='info-operation-questions-update'),
    path('admin/info/operation-questions/<int:pk>/delete/', OperationQuestionDeleteView.as_view(), name='info-operation-questions-delete'),
    path('admin/info/operation-questions/import/', OperationQuestionImportView.as_view(), name='info-operation-questions-import'),
    # HTML 编程题：上传模板后先识别空位，再逐空填答案
    path('admin/info/operation-questions/html/inspect/', OperationHtmlTemplateInspectView.as_view(), name='info-operation-questions-html-inspect'),

    # Operation scenario（场景 / 大题包）
    path('admin/info/operation-scenarios/', OperationScenarioListView.as_view(), name='info-operation-scenarios-list'),
    path('admin/info/operation-scenarios/create/', OperationScenarioCreateView.as_view(), name='info-operation-scenarios-create'),
    path('admin/info/operation-scenarios/<int:pk>/', OperationScenarioUpdateView.as_view(), name='info-operation-scenarios-update'),
    path('admin/info/operation-scenarios/<int:pk>/delete/', OperationScenarioDeleteView.as_view(), name='info-operation-scenarios-delete'),

    # 题干配图上传（AI 课题库编辑也复用这个地址）
    path('admin/info/images/', QuestionImageUploadView.as_view(), name='info-question-image-upload'),

    # QuizSession CRUD
    path('admin/info/sessions/', QuizSessionListView.as_view(), name='info-sessions-list'),
    path('admin/info/sessions/create/', QuizSessionCreateView.as_view(), name='info-sessions-create'),
    path('admin/info/sessions/<int:pk>/', QuizSessionUpdateView.as_view(), name='info-sessions-update'),
    path('admin/info/sessions/<int:pk>/delete/', QuizSessionDeleteView.as_view(), name='info-sessions-delete'),
    path('admin/info/sessions/<int:pk>/toggle/', QuizSessionToggleView.as_view(), name='info-sessions-toggle'),
    path('admin/info/sessions/<int:pk>/status/', QuizSessionStatusView.as_view(), name='info-sessions-status'),
    path('admin/info/sessions/<int:pk>/students/<int:student_id>/reset/', QuizAttemptResetView.as_view(), name='info-attempt-reset'),

    # Hex
    path('admin/info/hex/cards/', HexCatalogView.as_view(), name='info-hex-cards'),

    # Stats
    path('admin/info/stats/overview/', QuizStatsOverviewView.as_view(), name='info-stats-overview'),
    path('admin/info/stats/submissions/', QuizStatsSubmissionsView.as_view(), name='info-stats-submissions'),
    path('admin/info/stats/sessions/', QuizStatsSessionView.as_view(), name='info-stats-sessions'),
    path('admin/info/stats/sessions/<int:pk>/', QuizStatsSessionDetailView.as_view(), name='info-stats-session-detail'),
    path('admin/info/submissions/<int:pk>/review/', QuizSubmissionReviewView.as_view(), name='info-submission-review'),
    # 教师下载某次作答上传的 HTML 原件
    path('admin/info/submissions/<int:pk>/html-files/<str:item_id>/', QuizHtmlSubmissionFileView.as_view(), name='info-submission-html-file'),
    path('admin/info/stats/grade/<str:grade>/', QuizStatsGradeView.as_view(), name='info-stats-grade'),

    # 教师端答题分析（与 AI 课共用响应结构）
    path(
        'admin/info/answer-analysis/sessions/',
        AnswerAnalysisSessionListView.as_view(), name='info-answer-analysis-sessions',
    ),
    path(
        'admin/info/answer-analysis/sessions/<int:session_id>/filters/',
        AnswerAnalysisFiltersView.as_view(), name='info-answer-analysis-filters',
    ),
    path(
        'admin/info/answer-analysis/sessions/<int:session_id>/',
        AnswerAnalysisView.as_view(), name='info-answer-analysis-detail',
    ),
]
