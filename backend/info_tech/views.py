from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from django.db import transaction
from django.db.models import Q, Count, Avg, Max, Min, F, OuterRef, Subquery
from django.utils import timezone
from django.contrib.auth import get_user_model

from .models import Unit, Question, OperationQuestion, OperationScenario, QuizSession, QuizSubmission
from .serializers import (
    UnitSerializer, QuestionSerializer,
    QuestionCreateSerializer, QuestionImportSerializer,
    OperationQuestionSerializer, OperationQuestionCreateSerializer,
    OperationQuestionImportSerializer,
    OperationScenarioSerializer, OperationScenarioCreateSerializer,
    QuizSessionSerializer, QuizSessionCreateSerializer,
    QuizSessionToggleSerializer, QuizSessionStatusSerializer,
    QuizAttemptResetSerializer,
)
from users.permissions import IsTeacher
from users.scopes import (
    TeacherScopeError, require_teacher_grade, scope_by_grade, scope_students,
)
from .quiz_services import QuizServiceError, close_session, reset_attempt, settle_expired_attempts
from .quiz_snapshot import SnapshotBuildError, build_quiz_snapshot
from .operation_grading import answer_ratio
from .result_review import build_question_reviews
from .html_admin import inspect_template, save_html_question
from .html_uploads import attachment_response, teacher_download


# ─── 教师权限mixin ────────────────────────────────────────────────────────────
def _scope_error(exc):
    return Response({'error': exc.message, 'code': exc.code}, status=403)


def _requested_grade(user, value=None):
    return require_teacher_grade(user, value)


class ClassListView(APIView):
    """GET /api/admin/info/classes/?grade=七年级 — 返回该年级已有学生班级。"""
    permission_classes = [IsTeacher]

    def get(self, request):
        try:
            grade = _requested_grade(request.user, request.query_params.get('grade'))
        except TeacherScopeError as exc:
            return _scope_error(exc)
        if not grade:
            return Response({'error': '请指定年级'}, status=400)
        User = get_user_model()
        values = User.objects.filter(
            role='student', grade=grade,
        ).exclude(class_num__isnull=True).exclude(class_num='').values_list(
            'class_num', flat=True,
        ).distinct()

        def natural_key(value):
            text = str(value)
            return (0, int(text)) if text.isdigit() else (1, text)

        classes = sorted({str(value) for value in values}, key=natural_key)
        return Response({'grade': grade, 'classes': classes})


# ─── Unit API ────────────────────────────────────────────────────────────────
class UnitListView(APIView):
    """GET /api/admin/info/units/?grade=七年级  列出大单元（嵌套sections）
       POST /api/admin/info/units/                新增大单元或小节"""
    permission_classes = [IsTeacher]

    def get(self, request):
        grade = request.query_params.get('grade')
        units = scope_by_grade(
            Unit.objects.filter(parent__isnull=True), request.user,
        ).order_by('grade', 'order')
        if grade:
            try:
                grade = _requested_grade(request.user, grade)
            except TeacherScopeError as exc:
                return _scope_error(exc)
            units = units.filter(grade=grade)
        serializer = UnitSerializer(units, many=True)
        return Response(serializer.data)

    def post(self, request):
        try:
            grade = _requested_grade(request.user, request.data.get('grade'))
        except TeacherScopeError as exc:
            return _scope_error(exc)
        if not grade:
            return Response({'error': '请指定年级'}, status=400)
        parent_id = request.data.get('parent')
        name = request.data.get('name')
        display_name = request.data.get('display_name', '')

        if not name:
            return Response({'error': 'name 不能为空'}, status=400)

        parent = None
        if parent_id:
            try:
                parent = scope_by_grade(
                    Unit.objects.filter(parent__isnull=True), request.user,
                ).get(pk=int(parent_id), grade=grade)
            except Unit.DoesNotExist:
                return Response({'error': '所属大单元不存在'}, status=400)

        if Unit.objects.filter(grade=grade, parent=parent, name=name).exists():
            return Response({'error': f'同年级下已存在同名单元 "{name}"'}, status=400)

        unit = Unit.objects.create(
            grade=grade, parent=parent, name=name,
            display_name=display_name or name,
            order=request.data.get('order', 0),
        )
        serializer = UnitSerializer(unit)
        return Response(serializer.data, status=201)


class UnitUpdateView(APIView):
    """PUT /api/admin/info/units/<id>/ 编辑单元"""
    permission_classes = [IsTeacher]

    def put(self, request, pk):
        try:
            unit = scope_by_grade(Unit.objects.all(), request.user).get(pk=pk)
        except Unit.DoesNotExist:
            return Response({'error': '单元不存在'}, status=404)

        unit.name = request.data.get('name', unit.name)
        unit.display_name = request.data.get('display_name', unit.display_name)
        try:
            unit.grade = _requested_grade(
                request.user, request.data.get('grade', unit.grade),
            )
        except TeacherScopeError as exc:
            return _scope_error(exc)
        unit.order = request.data.get('order', unit.order)
        parent_id = request.data.get('parent')
        if parent_id is not None:
            if parent_id == '' or parent_id is None:
                unit.parent = None
            else:
                try:
                    unit.parent = scope_by_grade(
                        Unit.objects.filter(parent__isnull=True), request.user,
                    ).get(pk=int(parent_id), grade=unit.grade)
                except Unit.DoesNotExist:
                    return Response({'error': '所属大单元不存在'}, status=400)
        unit.save()
        serializer = UnitSerializer(unit)
        return Response(serializer.data)


class UnitDeleteView(APIView):
    """DELETE /api/admin/info/units/<id>/delete/ 删除单元"""
    permission_classes = [IsTeacher]

    def delete(self, request, pk):
        try:
            unit = scope_by_grade(Unit.objects.all(), request.user).get(pk=pk)
        except Unit.DoesNotExist:
            return Response({'error': '单元不存在'}, status=404)
        unit.delete()
        return Response(status=204)


# ─── Question API ─────────────────────────────────────────────────────────────
class QuestionListView(APIView):
    """GET /api/admin/info/questions/ 题库列表（支持过滤）"""
    permission_classes = [IsTeacher]

    def get(self, request):
        qs = scope_by_grade(Question.objects.all(), request.user, 'unit__grade')

        # 按年级过滤
        grade = request.query_params.get('grade')
        if grade:
            try:
                grade = _requested_grade(request.user, grade)
            except TeacherScopeError as exc:
                return _scope_error(exc)
            qs = qs.filter(unit__grade=grade)

        # 按大单元过滤（通过 unit.parent.name 匹配）
        big_unit_name = request.query_params.get('big_unit_name')
        if big_unit_name:
            qs = qs.filter(unit__parent__name=big_unit_name)

        # 按小节过滤
        unit = request.query_params.get('unit')
        if unit:
            qs = qs.filter(unit__name=unit)

        # 按难度过滤
        difficulty = request.query_params.get('difficulty')
        if difficulty:
            qs = qs.filter(difficulty=difficulty)

        # 全文搜索
        q = request.query_params.get('q')
        if q:
            qs = qs.filter(Q(text__icontains=q) | Q(category__icontains=q))

        qs = qs.select_related('unit', 'unit__parent').order_by('id')
        serializer = QuestionSerializer(qs, many=True)
        return Response(serializer.data)


class QuestionCreateView(APIView):
    """POST /api/admin/info/questions/ 新增单题"""
    permission_classes = [IsTeacher]

    def post(self, request):
        serializer = QuestionCreateSerializer(
            data=request.data, context={'request': request},
        )
        if serializer.is_valid():
            question = serializer.save()
            return Response(QuestionSerializer(question).data, status=201)
        return Response(serializer.errors, status=400)


class QuestionUpdateView(APIView):
    """PUT /api/admin/info/questions/{id}/ 修改题目"""
    permission_classes = [IsTeacher]

    def put(self, request, pk):
        try:
            question = scope_by_grade(
                Question.objects.all(), request.user, 'unit__grade',
            ).get(pk=pk)
        except Question.DoesNotExist:
            return Response({'error': '题目不存在'}, status=404)

        serializer = QuestionCreateSerializer(
            question, data=request.data, context={'request': request},
        )
        if serializer.is_valid():
            question = serializer.save()
            return Response(QuestionSerializer(question).data)
        return Response(serializer.errors, status=400)


class QuestionDeleteView(APIView):
    """DELETE /api/admin/info/questions/{id}/ 删除题目"""
    permission_classes = [IsTeacher]

    def delete(self, request, pk):
        try:
            question = scope_by_grade(
                Question.objects.all(), request.user, 'unit__grade',
            ).get(pk=pk)
            question.delete()
            return Response({'detail': '删除成功'})
        except Question.DoesNotExist:
            return Response({'error': '题目不存在'}, status=404)


class QuestionImportView(APIView):
    """POST /api/admin/info/questions/import/ 批量导入 JSON"""
    permission_classes = [IsTeacher]

    def post(self, request):
        try:
            serializer = QuestionImportSerializer(
                data=request.data, context={'request': request},
            )
            if not serializer.is_valid():
                return Response(serializer.errors, status=400)

            result = serializer.save()
            unit_created = serializer.validated_data.get('unit_created', False)
            unit_obj = serializer.validated_data.get('unit')
            unit_name_str = unit_obj.name if unit_obj else ''

            msg = f"成功导入 {result['imported']} 题"
            if result['errors']:
                msg += f"，{len(result['errors'])} 题有错误"
            if unit_created:
                msg += f"（新建单元: {unit_name_str}）"

            return Response({
                'detail': msg,
                'imported': result['imported'],
                'unit_created': unit_created,
                'errors': result['errors'][:20]
            }, status=201)
        except Exception as e:
            import traceback
            traceback.print_exc()
            return Response({'error': str(e), 'type': type(e).__name__}, status=500)


# ─── OperationQuestion API ────────────────────────────────────────────────────
def _is_multipart(request):
    return (request.content_type or '').startswith('multipart/')


def _html_error(exc):
    return Response(
        {'error': exc.message, 'code': exc.code, **exc.extra}, status=exc.http_status,
    )


class OperationQuestionListView(APIView):
    """GET /api/admin/info/operation-questions/ 操作题库列表（支持过滤）"""
    permission_classes = [IsTeacher]

    def get(self, request):
        qs = scope_by_grade(OperationQuestion.objects.all(), request.user, 'unit__grade')

        grade = request.query_params.get('grade')
        if grade:
            try:
                grade = _requested_grade(request.user, grade)
            except TeacherScopeError as exc:
                return _scope_error(exc)
            qs = qs.filter(unit__grade=grade)

        big_unit_name = request.query_params.get('big_unit_name')
        if big_unit_name:
            qs = qs.filter(unit__parent__name=big_unit_name)

        unit = request.query_params.get('unit')
        if unit:
            qs = qs.filter(unit__name=unit)

        kind = request.query_params.get('kind')
        if kind:
            qs = qs.filter(kind=kind)

        difficulty = request.query_params.get('difficulty')
        if difficulty:
            qs = qs.filter(difficulty=difficulty)

        keyword = request.query_params.get('q')
        if keyword:
            qs = qs.filter(Q(text__icontains=keyword) | Q(category__icontains=keyword))

        qs = qs.select_related('unit', 'unit__parent', 'html_revision').order_by('id')
        return Response(OperationQuestionSerializer(qs, many=True).data)


class OperationQuestionCreateView(APIView):
    """POST /api/admin/info/operation-questions/create/ 新增操作题

    HTML 编程题带模板文件，走 multipart；其余题型仍是 JSON。
    """
    permission_classes = [IsTeacher]

    def post(self, request):
        if _is_multipart(request):
            try:
                question = save_html_question(request)
            except QuizServiceError as exc:
                return _html_error(exc)
            return Response(
                OperationQuestionSerializer(question, context={'request': request}).data,
                status=201,
            )
        serializer = OperationQuestionCreateSerializer(
            data=request.data, context={'request': request},
        )
        if serializer.is_valid():
            question = serializer.save()
            return Response(OperationQuestionSerializer(question).data, status=201)
        return Response(serializer.errors, status=400)


class OperationQuestionUpdateView(APIView):
    """PUT /api/admin/info/operation-questions/{id}/ 修改操作题"""
    permission_classes = [IsTeacher]

    def put(self, request, pk):
        try:
            question = scope_by_grade(
                OperationQuestion.objects.all(), request.user, 'unit__grade',
            ).get(pk=pk)
        except OperationQuestion.DoesNotExist:
            return Response({'error': '题目不存在'}, status=404)

        if _is_multipart(request):
            try:
                question = save_html_question(request, question=question)
            except QuizServiceError as exc:
                return _html_error(exc)
            return Response(
                OperationQuestionSerializer(question, context={'request': request}).data,
            )
        if question.kind == OperationQuestion.KIND_HTML_PROGRAMMING:
            # HTML 题的模板和空位规则只能走 multipart，普通 JSON 提交会丢配置
            return Response(
                {'error': 'HTML 编程题请通过模板表单保存', 'code': 'html_requires_multipart'},
                status=400,
            )
        serializer = OperationQuestionCreateSerializer(
            question, data=request.data, context={'request': request},
        )
        if serializer.is_valid():
            question = serializer.save()
            return Response(OperationQuestionSerializer(question).data)
        return Response(serializer.errors, status=400)


class OperationHtmlTemplateInspectView(APIView):
    """POST /api/admin/info/operation-questions/html/inspect/ 识别模板里的空位。

    只解析不入库：老师传上模板后，先看到识别到的编号、标签和属性，再逐空填答案。
    """
    permission_classes = [IsTeacher]

    def post(self, request):
        try:
            return Response(inspect_template(request.FILES.get('template')))
        except QuizServiceError as exc:
            return _html_error(exc)


class OperationQuestionDeleteView(APIView):
    """DELETE /api/admin/info/operation-questions/{id}/ 删除操作题"""
    permission_classes = [IsTeacher]

    def delete(self, request, pk):
        try:
            question = scope_by_grade(
                OperationQuestion.objects.all(), request.user, 'unit__grade',
            ).get(pk=pk)
        except OperationQuestion.DoesNotExist:
            return Response({'error': '题目不存在'}, status=404)
        question.delete()
        return Response({'detail': '删除成功'})


class OperationQuestionImportView(APIView):
    """POST /api/admin/info/operation-questions/import/ 批量导入操作题 JSON"""
    permission_classes = [IsTeacher]

    def post(self, request):
        serializer = OperationQuestionImportSerializer(
            data=request.data, context={'request': request},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        result = serializer.save()
        unit_obj = serializer.validated_data.get('unit')
        message = f"成功导入 {result['imported']} 道操作题"
        if result['skipped']:
            message += f"，跳过 {result['skipped']} 道选择题"
        if result['errors']:
            message += f"，{len(result['errors'])} 题有错误"
        return Response({
            'detail': message,
            'imported': result['imported'],
            'skipped': result['skipped'],
            'unit_id': unit_obj.id if unit_obj else None,
            'unit_created': serializer.validated_data.get('unit_created', False),
            'errors': result['errors'][:20],
        }, status=201)


# ─── OperationScenario API（场景 / 大题包）────────────────────────────────────
class OperationScenarioListView(APIView):
    """GET /api/admin/info/operation-scenarios/ 场景列表（含场景内全部小题）"""
    permission_classes = [IsTeacher]

    def get(self, request):
        qs = scope_by_grade(OperationScenario.objects.all(), request.user, 'unit__grade')

        grade = request.query_params.get('grade')
        if grade:
            try:
                grade = _requested_grade(request.user, grade)
            except TeacherScopeError as exc:
                return _scope_error(exc)
            qs = qs.filter(unit__grade=grade)

        unit = request.query_params.get('unit')
        if unit:
            qs = qs.filter(unit__name=unit)

        keyword = request.query_params.get('q')
        if keyword:
            qs = qs.filter(Q(name__icontains=keyword) | Q(intro__icontains=keyword))

        qs = (qs.select_related('unit')
                .prefetch_related('questions')
                .order_by('unit__grade', 'order', 'id'))
        return Response(OperationScenarioSerializer(qs, many=True).data)


class OperationScenarioCreateView(APIView):
    """POST /api/admin/info/operation-scenarios/create/ 新建场景（可一次带多道小题）"""
    permission_classes = [IsTeacher]

    def post(self, request):
        serializer = OperationScenarioCreateSerializer(
            data=request.data, context={'request': request},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)
        scenario = serializer.save()
        return Response(OperationScenarioSerializer(scenario).data, status=201)


class OperationScenarioUpdateView(APIView):
    """PUT /api/admin/info/operation-scenarios/{id}/ 修改场景与场景内小题"""
    permission_classes = [IsTeacher]

    def put(self, request, pk):
        try:
            scenario = scope_by_grade(
                OperationScenario.objects.all(), request.user, 'unit__grade',
            ).get(pk=pk)
        except OperationScenario.DoesNotExist:
            return Response({'error': '场景不存在'}, status=404)

        serializer = OperationScenarioCreateSerializer(
            scenario, data=request.data, context={'request': request},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)
        scenario = serializer.save()
        return Response(OperationScenarioSerializer(scenario).data)


class OperationScenarioDeleteView(APIView):
    """DELETE /api/admin/info/operation-scenarios/{id}/ 删除场景

    默认保留小题（解绑成散题），带 ?with_questions=1 时连题一起删。
    """
    permission_classes = [IsTeacher]

    def delete(self, request, pk):
        try:
            scenario = scope_by_grade(
                OperationScenario.objects.all(), request.user, 'unit__grade',
            ).get(pk=pk)
        except OperationScenario.DoesNotExist:
            return Response({'error': '场景不存在'}, status=404)

        with_questions = request.query_params.get('with_questions') in ('1', 'true', 'True')
        if with_questions:
            scenario.questions.all().delete()
        scenario.delete()
        return Response({'detail': '删除成功', 'with_questions': with_questions})


# ─── QuizSession API ──────────────────────────────────────────────────────────


def _teacher_sessions(user):
    sessions = QuizSession.objects.filter(archived_at__isnull=True)
    if user.is_superuser:
        return sessions
    try:
        grade = require_teacher_grade(user)
    except TeacherScopeError:
        return sessions.none()
    return sessions.filter(
        Q(units__grade=grade) | Q(units__isnull=True, created_by=user),
    ).distinct()


def _teacher_session(user, pk):
    try:
        return _teacher_sessions(user).get(pk=pk)
    except QuizSession.DoesNotExist:
        return None


def _service_error(exc):
    return Response({'error': exc.message, 'code': exc.code, **exc.extra}, status=exc.http_status)


def _open_session(session, teacher, visible_grades=None, visible_classes=None):
    if session.status == QuizSession.STATUS_OPEN:
        return session
    if session.status not in (QuizSession.STATUS_DRAFT, QuizSession.STATUS_CLOSED):
        raise QuizServiceError('invalid_quiz_transition', '小测当前不能开放', 409)
    is_first_publish = session.status == QuizSession.STATUS_DRAFT
    grades = (
        visible_grades if is_first_publish and visible_grades is not None
        else session.visible_grades
    )
    if not teacher.is_superuser:
        try:
            managed = require_teacher_grade(teacher)
        except TeacherScopeError as exc:
            raise QuizServiceError(exc.code, exc.message, 403) from exc
        grades = [managed] if not grades else grades
        if any(grade != managed for grade in grades):
            raise QuizServiceError('teacher_grade_forbidden', '不能发布到管理范围外的年级', 403)
    session.visible_grades = grades or []
    if is_first_publish and visible_classes is not None:
        session.visible_classes = visible_classes
    try:
        build_quiz_snapshot(session)
    except SnapshotBuildError as exc:
        raise QuizServiceError('quiz_pool_insufficient', str(exc), 409) from exc
    from django.utils import timezone
    from .answer_analysis import sync_analysis_catalog
    session.status = QuizSession.STATUS_OPEN
    session.opened_at = timezone.now()
    session.closed_at = None
    # 目录生成与开放状态一起落库：任一失败都回滚，不留半发布场次
    with transaction.atomic():
        sync_analysis_catalog(session)
        session.save(update_fields=[
            'status', 'opened_at', 'closed_at', 'visible_grades', 'visible_classes', 'updated_at',
        ])
    return session

class QuizSessionListView(APIView):
    """GET /api/admin/info/sessions/ 小测列表"""
    permission_classes = [IsTeacher]

    def get(self, request):
        sessions = _teacher_sessions(request.user).prefetch_related(
            'units', 'operation_questions',
        ).order_by('-created_at')
        serializer = QuizSessionSerializer(sessions, many=True)
        return Response(serializer.data)


class QuizSessionCreateView(APIView):
    """POST /api/admin/info/sessions/create/ 创建小测"""
    permission_classes = [IsTeacher]

    def post(self, request):
        try:
            require_teacher_grade(request.user)
        except TeacherScopeError as exc:
            return _scope_error(exc)
        serializer = QuizSessionCreateSerializer(data=request.data, context={'request': request})
        if serializer.is_valid():
            session = serializer.save()
            if request.data.get('is_visible') is True:
                try:
                    session = _open_session(session, request.user, session.visible_grades)
                except QuizServiceError as exc:
                    session.delete()
                    return _service_error(exc)
            return Response(QuizSessionSerializer(session).data, status=201)
        return Response(serializer.errors, status=400)


class QuizSessionUpdateView(APIView):
    """PUT /api/admin/info/sessions/{id}/ 修改小测"""
    permission_classes = [IsTeacher]

    def put(self, request, pk):
        session = _teacher_session(request.user, pk)
        if not session:
            return Response({'error': '小测不存在'}, status=404)

        serializer = QuizSessionCreateSerializer(session, data=request.data, context={'request': request})
        if serializer.is_valid():
            original_status = session.status
            try:
                with transaction.atomic():
                    session = serializer.save()
                    if original_status != QuizSession.STATUS_DRAFT:
                        build_quiz_snapshot(session)
                        # 局部 import 避免与 views 循环依赖；只追加新题，已记录项不动
                        from .answer_analysis import sync_analysis_catalog
                        sync_analysis_catalog(session)
                    if request.data.get('is_visible') is True:
                        session = _open_session(session, request.user, session.visible_grades)
            except SnapshotBuildError as exc:
                return Response(
                    {'error': str(exc), 'code': 'quiz_pool_insufficient'}, status=409,
                )
            except QuizServiceError as exc:
                return _service_error(exc)
            return Response(QuizSessionSerializer(session).data)
        return Response(serializer.errors, status=400)


class QuizSessionDeleteView(APIView):
    """DELETE /api/admin/info/sessions/{id}/delete/ 删除小测"""
    permission_classes = [IsTeacher]

    def delete(self, request, pk):
        session = _teacher_session(request.user, pk)
        if not session:
            return Response({'error': '小测不存在'}, status=404)
        if not session.quizsubmission_set.exists():
            session.delete()
            return Response({'detail': '删除成功', 'deletion_mode': 'permanent'})

        with transaction.atomic():
            if session.status == QuizSession.STATUS_OPEN:
                session = close_session(request.user, session)
            session.archived_at = timezone.now()
            session.save(update_fields=['archived_at', 'updated_at'])
        return Response({
            'detail': '小测已删除，历史成绩已安全保留',
            'deletion_mode': 'archived',
        })


class QuizSessionToggleView(APIView):
    """PATCH /api/admin/info/sessions/{id}/toggle/ 切换可见性"""
    permission_classes = [IsTeacher]

    def patch(self, request, pk):
        session = _teacher_session(request.user, pk)
        if not session:
            return Response({'error': '小测不存在'}, status=404)

        serializer = QuizSessionToggleSerializer(data=request.data)
        if serializer.is_valid():
            try:
                if serializer.validated_data['is_visible']:
                    session = _open_session(
                        session, request.user,
                        serializer.validated_data.get('visible_grades'),
                        serializer.validated_data.get('visible_classes'),
                    )
                else:
                    session = close_session(request.user, session)
                return Response(QuizSessionSerializer(session).data)
            except QuizServiceError as exc:
                return _service_error(exc)
        return Response(serializer.errors, status=400)


class QuizSessionStatusView(APIView):
    permission_classes = [IsTeacher]

    def patch(self, request, pk):
        session = _teacher_session(request.user, pk)
        if not session:
            return Response({'error': '小测不存在'}, status=404)
        serializer = QuizSessionStatusSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)
        try:
            if serializer.validated_data['status'] == QuizSession.STATUS_OPEN:
                session = _open_session(
                    session, request.user,
                    serializer.validated_data.get('visible_grades'),
                    serializer.validated_data.get('visible_classes'),
                )
            else:
                session = close_session(request.user, session)
            return Response(QuizSessionSerializer(session).data)
        except QuizServiceError as exc:
            return _service_error(exc)


class QuizAttemptResetView(APIView):
    permission_classes = [IsTeacher]

    def post(self, request, pk, student_id):
        session = _teacher_session(request.user, pk)
        if not session:
            return Response({'error': '小测不存在'}, status=404)
        serializer = QuizAttemptResetSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)
        User = get_user_model()
        student = scope_students(
            User.objects.filter(role='student'), request.user,
        ).filter(pk=student_id).first()
        if student is None:
            return Response({'error': '学生不存在'}, status=404)
        try:
            attempt = reset_attempt(
                request.user, session, student, serializer.validated_data['reason'],
            )
            return Response({
                'attempt_id': attempt.pk,
                'student_id': student.pk,
                'reset_at': attempt.reset_at,
                'can_start_again': True,
            })
        except QuizServiceError as exc:
            return _service_error(exc)


# ─── 成绩统计 API ─────────────────────────────────────────────────────────────


def _teacher_results(user):
    """教师可见的有效作答：每人每场小测保留 **历史最高分** 的那一次。

    只统计已结算（已提交 / 已超时）的作答；分数并列时取最近一次，保证结果稳定。
    """
    session_ids = _teacher_sessions(user).values_list('id', flat=True)
    settle_expired_attempts(session_ids=session_ids)
    best_settled_id = QuizSubmission.objects.filter(
        user_id=OuterRef('user_id'),
        session_id=OuterRef('session_id'),
        status__in=(QuizSubmission.STATUS_SUBMITTED, QuizSubmission.STATUS_TIMED_OUT),
    ).order_by(
        F('score').desc(nulls_last=True), '-attempt_no', '-id'
    ).values('id')[:1]
    results = QuizSubmission.objects.filter(
        session__in=_teacher_sessions(user),
        status__in=(QuizSubmission.STATUS_SUBMITTED, QuizSubmission.STATUS_TIMED_OUT),
    ).annotate(best_settled_id=Subquery(best_settled_id)).filter(id=F('best_settled_id'))
    return scope_by_grade(results, user)


def _grade_forbidden(user, grade):
    try:
        require_teacher_grade(user, grade)
        return False
    except TeacherScopeError:
        return True


# 及格线按卷面得分率 60% 折算，与百分制口径对齐
PASS_LINE = 0.6


def _volume_stats(subs):
    """卷面分口径统计（M5）。

    `score` 是百分制（历史字段，海克斯加减分都作用在它上面），
    `points / max_points` 才是学生看到的卷面分。两种口径不能混算：

    - `legacy_count`  = 没有快照的老作答（`snapshot_version=0`），逐题解析不可用；
      历史回填后它们有卷面分，但 score 可能带海克斯加成，标注出来便于教师判断。
    - `graded_count`  = 有卷面分的作答（含回填过的老作答），均分/及格率只算这些。
    - `ungraded_count`= 既没快照也没卷面分的，完全不参与卷面统计。
    """
    total = subs.count()
    legacy = subs.filter(snapshot_version=0).count()
    graded = subs.filter(points__isnull=False, max_points__gt=0)
    graded_count = graded.count()
    if not graded_count:
        return {
            'total': total,
            'legacy_count': legacy,
            'graded_count': 0,
            'ungraded_count': total,
            'avg_points': None,
            'max_points': None,
            'avg_ratio': None,
            'pass_line': PASS_LINE,
            'pass_rate': None,
        }
    agg = graded.aggregate(avg_points=Avg('points'), max_points=Max('max_points'))
    avg_ratio = graded.aggregate(v=Avg(F('points') / F('max_points')))['v']
    passed = graded.filter(points__gte=F('max_points') * PASS_LINE).count()
    return {
        'total': total,
        'legacy_count': legacy,
        'graded_count': graded_count,
        'ungraded_count': total - graded_count,
        'avg_points': round(agg['avg_points'], 2) if agg['avg_points'] is not None else None,
        'max_points': agg['max_points'],
        'avg_ratio': round(avg_ratio, 3) if avg_ratio is not None else None,
        'pass_line': PASS_LINE,
        'pass_rate': round(passed / graded_count * 100, 1),
    }

class QuizStatsOverviewView(APIView):
    """GET /api/admin/info/stats/overview/ 全局概览，支持 grade/class_num 筛选"""
    permission_classes = [IsTeacher]

    def get(self, request):
        grade = request.query_params.get('grade')
        class_num = request.query_params.get('class_num')
        if _grade_forbidden(request.user, grade):
            return Response({'error': '不能查看管理范围外的年级'}, status=403)

        subs = _teacher_results(request.user)
        if grade:
            subs = subs.filter(grade=grade)
        if class_num:
            subs = subs.filter(class_num_snapshot=class_num)

        total_sessions = _teacher_sessions(request.user).count()
        total_submissions = subs.count()
        avg_score = subs.aggregate(avg=Avg('score'))['avg'] or 0
        scores = list(subs.values_list('score', flat=True))
        p90 = sorted(scores)[int(len(scores) * 0.9)] if len(scores) >= 10 else max(scores, default=0)
        p50 = sorted(scores)[int(len(scores) * 0.5)] if len(scores) >= 2 else max(scores, default=0)

        # 分数段分布
        bins = {'0-60': 0, '60-80': 0, '80-100': 0}
        for s in scores:
            if s < 60:
                bins['0-60'] += 1
            elif s < 80:
                bins['60-80'] += 1
            else:
                bins['80-100'] += 1

        # 按年级统计（如果有筛选则基于筛选后的数据）
        grade_stats = subs.values('grade').annotate(
            count=Count('id'),
            avg_score=Avg('score')
        ).order_by('-count')

        return Response({
            'total_sessions': total_sessions,
            'total_submissions': total_submissions,
            'avg_score': round(avg_score, 1),
            'p50_score': round(p50, 1),
            'p90_score': round(p90, 1),
            'score_distribution': bins,
            'by_grade': list(grade_stats),
            # 卷面分口径（M5）：均分/及格率只看有卷面分的作答，老格式单独计数
            **{k: v for k, v in _volume_stats(subs).items() if k != 'total'},
        })


class QuizStatsSessionView(APIView):
    """GET /api/admin/info/stats/sessions/ 按小测统计"""
    permission_classes = [IsTeacher]

    def get(self, request):
        grade = request.query_params.get('grade')
        class_num = request.query_params.get('class_num')
        if _grade_forbidden(request.user, grade):
            return Response({'error': '不能查看管理范围外的年级'}, status=403)

        sessions = _teacher_sessions(request.user).order_by('-created_at')
        result = []
        for s in sessions:
            subs = _teacher_results(request.user).filter(session=s)
            if grade:
                subs = subs.filter(grade=grade)
            if class_num:
                subs = subs.filter(class_num_snapshot=class_num)
            total = subs.count()
            volume = _volume_stats(subs)
            result.append({
                'session_id': s.id,
                'title': s.title,
                'grade': grade or None,
                'total_submissions': total,
                'avg_score': round(subs.aggregate(avg=Avg('score'))['avg'], 1) if total > 0 else None,
                'max_score': subs.aggregate(max=Max('score'))['max'],
                'min_score': subs.aggregate(min=Min('score'))['min'],
                # 卷面分口径：avg_points 是卷面均分，pass_rate 是卷面得分率≥60% 的占比
                'avg_points': volume['avg_points'],
                'max_points': volume['max_points'],
                'avg_ratio': volume['avg_ratio'],
                'pass_rate': volume['pass_rate'],
                'legacy_count': volume['legacy_count'],
                'graded_count': volume['graded_count'],
            })

        return Response(result)


class QuizStatsSessionDetailView(APIView):
    """GET /api/admin/info/stats/sessions/<id>/ 某小测详细统计"""
    permission_classes = [IsTeacher]

    def get(self, request, pk):
        session = _teacher_session(request.user, pk)
        if not session:
            return Response({'error': '小测不存在'}, status=404)

        grade = request.query_params.get('grade')
        class_num = request.query_params.get('class_num')
        if _grade_forbidden(request.user, grade):
            return Response({'error': '不能查看管理范围外的年级'}, status=403)

        subs = _teacher_results(request.user).filter(session=session)
        # 与成绩矩阵看齐：切了年级/班级，人数与逐题正确率都要跟着缩
        if grade:
            subs = subs.filter(grade=grade)
        if class_num:
            subs = subs.filter(class_num_snapshot=class_num)
        all_current = scope_by_grade(
            session.quizsubmission_set.filter(current_marker=True), request.user,
        )
        status_counts = {
            'in_progress': all_current.filter(status=QuizSubmission.STATUS_IN_PROGRESS).count(),
            'submitted': all_current.filter(status=QuizSubmission.STATUS_SUBMITTED).count(),
            'timed_out': all_current.filter(status=QuizSubmission.STATUS_TIMED_OUT).count(),
            'reset': scope_by_grade(
                session.quizsubmission_set.filter(status=QuizSubmission.STATUS_RESET),
                request.user,
            ).count(),
        }
        total = subs.count()
        if total == 0:
            return Response({
                'session_id': session.id, 'title': session.title,
                'total_submissions': 0,
                'avg_score': None, 'max_score': None, 'min_score': None,
                'avg_points': None, 'max_points': None,
                'avg_ratio': None, 'pass_rate': None, 'pass_line': PASS_LINE,
                'legacy_count': 0, 'graded_count': 0, 'ungraded_count': 0,
                'by_grade': [], 'question_stats': [], 'status_counts': status_counts,
            })

        # 按年级
        by_grade = subs.values('grade').annotate(
            count=Count('id'),
            avg_score=Avg('score'),
            avg_points=Avg('points'),
        ).order_by('grade')

        # 按快照统计，未答题也进入分母；题库后续修改不改变历史结果。
        # 操作题没有 correct_option，得分率必须走 answer_ratio（按小项），
        # 否则会一律算成 0% 正确率。
        # 老快照（schema v1）没存分值，按 source_question_id 回题库补，
        # 否则每题会显示「平均得分 0 / 0 分」却又是 100% 全对。
        snapshots = [
            sub for sub in subs
            if sub.snapshot_version == 1 and sub.snapshot_json
        ]
        missing_score_ids = {
            item.get('source_question_id')
            for sub in snapshots
            for item in sub.snapshot_json.get('questions', [])
            if not (item.get('points') or item.get('score')) and item.get('source_question_id')
        }
        bank_scores = (
            {pk: float(score or 0) for pk, score in
             Question.objects.filter(pk__in=missing_score_ids).values_list('pk', 'score')}
            if missing_score_ids else {}
        )
        # 题库也没有（题被删了）时，退回本场卷面满分在题数上均分
        session_points = float(session.choice_points or 0) + float(session.operation_points or 0)

        question_data = {}
        for sub in snapshots:
            answers = sub.answers
            items = sub.snapshot_json.get('questions', [])
            even_points = session_points / len(items) if items and session_points else 0
            for item in items:
                key = item.get('source_question_id') or item.get('item_id')
                points = float(item.get('points', item.get('score', 0)) or 0)
                if not points:
                    points = bank_scores.get(item.get('source_question_id'), 0) or even_points
                entry = question_data.setdefault(key, {
                    'question_id': key,
                    'position': item.get('position'),
                    'text': item.get('text', '')[:60],
                    'kind': item.get('kind', 'choice'),
                    'scenario': item.get('scenario'),
                    'points': round(points, 1),
                    'difficulty': item.get('difficulty', ''),
                    'category': item.get('category', ''),
                    'attempted': 0,
                    'correct': 0,
                    'earned': 0.0,
                })
                ratio = answer_ratio(item, answers.get(item.get('item_id')))
                entry['attempted'] += 1
                entry['earned'] += ratio * entry['points']
                if ratio >= 1:
                    entry['correct'] += 1

        question_stats = []
        for entry in question_data.values():
            attempted = entry['attempted']
            entry['correct_rate'] = round(entry['correct'] / attempted * 100, 1) if attempted else 0
            entry['avg_earned'] = round(entry['earned'] / attempted, 2) if attempted else 0
            entry['earned'] = round(entry['earned'], 2)
            entry['avg_ratio'] = round(entry['earned'] / (entry['points'] * attempted), 3) if entry['points'] and attempted else 0
            question_stats.append(entry)

        # 先按题号排（同场景在快照里相邻），正确率只在同题内看
        question_stats.sort(key=lambda x: (x.get('position') or 0, x['question_id']))

        return Response({
            'session_id': session.id,
            'title': session.title,
            'total_submissions': total,
            'avg_score': round(subs.aggregate(avg=Avg('score'))['avg'], 1),
            'max_score': subs.aggregate(max=Max('score'))['max'],
            'min_score': subs.aggregate(min=Min('score'))['min'],
            'avg_points': round(subs.aggregate(avg=Avg('points'))['avg'] or 0, 2),
            'max_points': subs.aggregate(max=Max('max_points'))['max'],
            # 卷面分口径（M5）：及格率按卷面得分率算，老格式单独计数不混入分母
            **{k: v for k, v in _volume_stats(subs).items() if k != 'total'},
            'by_grade': list(by_grade),
            'question_stats': question_stats,
            'status_counts': status_counts,
        })


class QuizStatsGradeView(APIView):
    """GET /api/admin/info/stats/grade/<grade>/ 按年级详细统计"""
    permission_classes = [IsTeacher]

    def get(self, request, grade):
        if _grade_forbidden(request.user, grade):
            return Response({'error': '不能查看管理范围外的年级'}, status=403)
        subs = _teacher_results(request.user).filter(grade=grade)
        if not subs.exists():
            return Response({'error': '该年级暂无数据'}, status=404)

        by_session = subs.values('session__title').annotate(
            count=Count('id'),
            avg_score=Avg('score')
        )

        return Response({
            'grade': grade,
            'total_submissions': subs.count(),
            'avg_score': round(subs.aggregate(avg=Avg('score'))['avg'], 1),
            'by_session': list(by_session),
            **{k: v for k, v in _volume_stats(subs).items() if k != 'total'},
        })


class QuizStatsSubmissionsView(APIView):
    """GET /api/admin/info/stats/submissions/ 学生个体成绩（满分矩阵）
    查询参数: grade, class_num, session_id
    """
    permission_classes = [IsTeacher]

    def get(self, request):
        grade = request.query_params.get('grade')
        class_num = request.query_params.get('class_num')
        session_id = request.query_params.get('session_id')
        if _grade_forbidden(request.user, grade):
            return Response({'error': '不能查看管理范围外的年级'}, status=403)

        subs = _teacher_results(request.user).select_related('user', 'session').order_by(
            'grade', 'class_num_snapshot', 'student_number_snapshot',
        )

        if grade:
            subs = subs.filter(grade=grade)
        if class_num:
            subs = subs.filter(class_num_snapshot=class_num)
        if session_id:
            subs = subs.filter(session_id=int(session_id))

        if not subs.exists():
            return Response({'students': [], 'sessions': []})

        # 收集所有涉及的 session
        session_ids = sorted(set(subs.values_list('session_id', flat=True)))
        sessions = _teacher_sessions(request.user).filter(id__in=session_ids).order_by('created_at')
        session_titles = {s.id: s.title for s in sessions}

        # 按学生聚合
        from collections import defaultdict
        student_map = defaultdict(lambda: {'scores': {}, 'attempt_ids': {}, 'points': {}, 'max_points': {}})
        for sub in subs:
            key = (sub.user_id, sub.user.display_name, sub.grade, sub.class_num_snapshot, sub.student_number_snapshot)
            student_map[key]['display_name'] = sub.user.display_name
            student_map[key]['grade'] = sub.grade
            student_map[key]['class_num'] = sub.class_num_snapshot
            student_map[key]['student_number'] = sub.student_number_snapshot
            student_map[key]['scores'][sub.session_id] = sub.score
            # 供教师端「看答卷」定位到具体那一次提交
            student_map[key]['attempt_ids'][sub.session_id] = sub.id
            # 卷面分（按分块总分结算的原始分）
            student_map[key]['points'][sub.session_id] = sub.points
            student_map[key]['max_points'][sub.session_id] = sub.max_points

        rows = []
        for (uid, dname, grade, cls, snum), data in sorted(student_map.items()):
            row = {
                'user_id': uid,
                'display_name': dname,
                'grade': grade,
                'class_num': cls,
                'student_number': snum,
                'scores': [data['scores'].get(sid) for sid in session_ids],
                'attempt_ids': [data['attempt_ids'].get(sid) for sid in session_ids],
                'points': [data['points'].get(sid) for sid in session_ids],
                'max_points': [data['max_points'].get(sid) for sid in session_ids],
            }
            # 计算该学生平均
            scores = [s for s in row['scores'] if s is not None]
            row['avg_score'] = round(sum(scores) / len(scores), 1) if scores else None
            rows.append(row)

        return Response({
            'sessions': [{'id': sid, 'title': session_titles[sid]} for sid in session_ids],
            'students': rows,
        })


class QuizSubmissionReviewView(APIView):
    """GET /api/admin/info/submissions/<id>/review/ 教师查看某次作答的逐题解析。

    与学生端成绩页同一套 `build_question_reviews`，保证师生看到的口径一致；
    唯一的区别是教师端可以看任意一次（含非最高分）提交。
    """
    permission_classes = [IsTeacher]

    def get(self, request, pk):
        attempts = scope_by_grade(
            QuizSubmission.objects.filter(
                session__in=_teacher_sessions(request.user),
            ).select_related('session', 'user'),
            request.user,
        )
        attempt = attempts.filter(pk=pk).first()
        if attempt is None:
            return Response({'error': '作答不存在或不在管理范围内'}, status=404)
        if attempt.snapshot_version != 1 or not attempt.snapshot_json:
            return Response({
                'error': '这是一条旧格式作答，逐题解析无法可靠还原',
                'code': 'legacy_attempt',
            }, status=409)

        # 教师端保留全对题的解析，方便讲评时直接投影
        reviews = build_question_reviews(
            attempt.snapshot_json, attempt.answers, explanation_for_correct=True,
        )
        student = attempt.user
        return Response({
            'attempt_id': attempt.pk,
            'session_id': attempt.session_id,
            'session_title': attempt.session.title,
            'status': attempt.status,
            'attempt_no': attempt.attempt_no,
            'student': {
                'id': student.pk,
                'display_name': student.display_name or student.username,
                'username': student.username,
                'grade': attempt.grade or student.grade,
                'class_num': attempt.class_num_snapshot or student.class_num,
                'student_number': attempt.student_number_snapshot or student.student_number,
            },
            'score': attempt.score,
            'points': attempt.points,
            'max_points': attempt.max_points,
            'correct_count': attempt.correct_count,
            'total_count': attempt.total_count,
            'started_at': attempt.started_at,
            'submitted_at': attempt.submitted_at,
            'question_reviews': reviews,
        })


class QuizHtmlSubmissionFileView(APIView):
    """GET /api/admin/info/submissions/<attempt_id>/html-files/<item_id>/ 下载原件。

    权限范围与「看答卷」一致：只要能看这次作答，就能取当时交的那份文件。
    """
    permission_classes = [IsTeacher]

    def get(self, request, pk, item_id):
        attempts = scope_by_grade(
            QuizSubmission.objects.filter(
                session__in=_teacher_sessions(request.user),
            ).select_related('session', 'user'),
            request.user,
        )
        attempt = attempts.filter(pk=pk).first()
        if attempt is None:
            return Response({'error': '作答不存在或不在管理范围内'}, status=404)
        if not attempt.snapshot_json:
            return Response({'error': '这条作答没有快照，无法定位文件'}, status=409)
        try:
            name, data = teacher_download(attempt, item_id)
        except QuizServiceError as exc:
            return _html_error(exc)
        return attachment_response(name, data, 'text/html; charset=utf-8')


class HexCatalogView(APIView):
    """GET /api/admin/info/hex/cards/ 海克斯卡池定义。

    含尚未实现的卡：老师可以提前禁用，学生抽卡时只会抽到已实现的。
    """
    permission_classes = [IsTeacher]

    def get(self, request):
        from .hex_cards import (
            DEFAULT_GOLD_RATE, DEFAULT_PURPLE_RATE, HEX_REDRAW_COST,
            PRISMATIC_RATE, RARITY_LABELS, RARITY_ORDER, catalog_payload,
        )
        return Response({
            'cards': catalog_payload(),
            'rarities': [
                {'key': rarity, 'label': RARITY_LABELS[rarity]}
                for rarity in RARITY_ORDER
            ],
            'defaults': {
                'prismatic_rate': PRISMATIC_RATE,
                'gold_rate': DEFAULT_GOLD_RATE,
                'purple_rate': DEFAULT_PURPLE_RATE,
                'redraw_cost': HEX_REDRAW_COST,
            },
        })
