from django.db import transaction
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from .hex_services import (
    HexError, _rng, designate_skip, draw_for_student, hex_state, opt_in_for_student,
)
from .hex_cards import SWAP_CARDS
from .hex_actions import toggle_time_stop, use_interactive_hex
from .hex_swaps import shuffle_current_question
from .html_uploads import (
    attachment_response, save_html_upload, student_material,
)
from .models import Question, QuizSession, QuizSubmission
from .permissions import IsStudent
from .quiz_services import (
    QuizServiceError,
    SETTLED_STATUSES,
    _effective_deadline,
    _remaining_seconds,
    attempt_student_payload,
    get_current_attempt,
    student_answers,
    save_answers,
    start_or_resume_attempt,
    submit_attempt,
)
from .quiz_snapshot import result_payload, student_snapshot_questions
from .serializers import (
    QuizAttemptAnswersSerializer, QuizHexActionSerializer, QuizHexShuffleSerializer,
    QuizHexTimeStopSerializer,
)


def quiz_error_response(exc):
    return Response(
        {'error': exc.message, 'code': exc.code, **exc.extra},
        status=exc.http_status,
    )


def _student_can_access_session(user, session):
    grades = session.visible_grades or []
    classes = {str(value) for value in (session.visible_classes or [])}
    return (not grades or user.grade in grades) and (
        not classes or str(user.class_num or '') in classes
    )


class QuizListView(APIView):
    """Current student's visible quizzes and one effective attempt per quiz."""
    permission_classes = [IsStudent]

    def get(self, request):
        sessions = QuizSession.objects.filter(
            status=QuizSession.STATUS_OPEN,
            archived_at__isnull=True,
        ).prefetch_related('units').order_by('-created_at')
        result = []
        for session in sessions:
            attempt = QuizSubmission.objects.filter(
                user=request.user, session=session, current_marker=True,
            ).first()
            can_start_new = _student_can_access_session(request.user, session)
            if not can_start_new and not (
                attempt and attempt.status == QuizSubmission.STATUS_IN_PROGRESS
            ):
                continue
            latest_settled = QuizSubmission.objects.filter(
                user=request.user, session=session, status__in=SETTLED_STATUSES,
            ).order_by('-attempt_no', '-id').first()
            if attempt and attempt.status == QuizSubmission.STATUS_IN_PROGRESS:
                try:
                    attempt = get_current_attempt(request.user, session.pk)
                except QuizServiceError:
                    pass

            if not attempt:
                action = 'start' if session.status == QuizSession.STATUS_OPEN else 'none'
                attempt_status = 'not_started'
            elif attempt.status == QuizSubmission.STATUS_IN_PROGRESS:
                action = 'continue'
                attempt_status = attempt.status
            elif attempt.status in SETTLED_STATUSES or attempt.snapshot_version == 0:
                action = 'restart'
                attempt_status = attempt.status
            else:
                action = 'none'
                attempt_status = attempt.status

            result.append({
                'id': session.id,
                'title': session.title,
                'unit_names': [unit.display_name for unit in session.units.all()],
                # 纯操作题小测的 num_questions 是 0，学生端要看到「4 题」而不是「0 题」
                'num_questions': (session.num_questions or 0) + session.operation_questions.count(),
                'time_limit': session.time_limit,
                'status': session.status,
                'is_visible': session.status == QuizSession.STATUS_OPEN,
                'attempt_status': attempt_status,
                'action': action,
                'score': latest_settled.score if latest_settled else None,
                'best_score': latest_settled.score if latest_settled else None,
                'submitted': bool(latest_settled),
                'latest_submission_id': (
                    attempt.pk if attempt else latest_settled.pk if latest_settled else None
                ),
            })
        return Response(result)


class QuizDetailView(APIView):
    """Public metadata only; a GET never creates or redraws a paper."""
    permission_classes = [IsStudent]

    def get(self, request, pk):
        try:
            session = QuizSession.objects.get(pk=pk, archived_at__isnull=True)
        except QuizSession.DoesNotExist:
            return Response({'error': '小测不存在', 'code': 'quiz_not_found'}, status=404)
        has_attempt = QuizSubmission.objects.filter(
            user=request.user, session=session, current_marker=True,
        ).exists()
        if session.status != QuizSession.STATUS_OPEN and not has_attempt:
            return Response({'error': '小测不存在', 'code': 'quiz_not_found'}, status=404)
        if not _student_can_access_session(request.user, session) and not has_attempt:
            return Response({'error': '无权限访问该小测', 'code': 'quiz_grade_forbidden'}, status=403)
        return Response({
            'session_id': session.pk,
            'title': session.title,
            'num_questions': (session.num_questions or 0) + session.operation_questions.count(),
            'time_limit': session.time_limit,
            'status': session.status,
        })


class QuizAttemptView(APIView):
    permission_classes = [IsStudent]

    def post(self, request, pk):
        try:
            attempt, created = start_or_resume_attempt(request.user, pk)
            return Response(attempt_student_payload(attempt, created=created), status=201 if created else 200)
        except QuizServiceError as exc:
            return quiz_error_response(exc)

    def get(self, request, pk):
        try:
            attempt = get_current_attempt(request.user, pk)
            if attempt.status in SETTLED_STATUSES:
                raise QuizServiceError(
                    'attempt_completed', '本次小测已经完成', 409,
                    attempt_id=attempt.pk, result_available=True,
                )
            return Response(attempt_student_payload(attempt))
        except QuizServiceError as exc:
            return quiz_error_response(exc)


class QuizAttemptAnswersView(APIView):
    permission_classes = [IsStudent]

    def put(self, request, pk):
        serializer = QuizAttemptAnswersSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'error': '答案格式不正确', 'code': 'invalid_answers', 'details': serializer.errors},
                status=400,
            )
        data = serializer.validated_data
        try:
            attempt = save_answers(
                request.user, pk, data['attempt_id'], data['revision'], data['answers'],
                backup_answers=data.get('backup_answers'),
            )
            now = timezone.now()
            return Response({
                'attempt_id': attempt.pk,
                'status': attempt.status,
                'revision': attempt.answer_revision,
                'saved_answers': student_answers(attempt),
                'server_time': now,
                'deadline_at': attempt.deadline_at,
                'remaining_seconds': _remaining_seconds(attempt, now),
            })
        except QuizServiceError as exc:
            return quiz_error_response(exc)


class QuizAttemptSubmitView(APIView):
    permission_classes = [IsStudent]

    def post(self, request, pk):
        serializer = QuizAttemptAnswersSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'error': '答案格式不正确', 'code': 'invalid_answers', 'details': serializer.errors},
                status=400,
            )
        data = serializer.validated_data
        try:
            attempt = submit_attempt(
                request.user, pk, data['attempt_id'], data['revision'], data['answers'],
                backup_answers=data.get('backup_answers'),
            )
            return Response({
                'attempt_id': attempt.pk,
                'submission_id': attempt.pk,
                'status': attempt.status,
                'score': attempt.score,
                'points': attempt.points,
                'max_points': attempt.max_points,
                'correct_count': attempt.correct_count,
                'total_count': attempt.total_count,
                'submitted_at': attempt.submitted_at,
                'hex_card': attempt.hex_card,
                'result_url': f'/api/info/quizzes/{pk}/result/',
            })
        except QuizServiceError as exc:
            return quiz_error_response(exc)


def hex_error_response(exc):
    return Response(
        {'error': exc.message, 'code': exc.code, **exc.extra},
        status=exc.http_status,
    )


class HexOptInView(APIView):
    """首次作答前：选择是否注入海克斯能量（每场只决定一次）。"""

    permission_classes = [IsStudent]

    def post(self, request, pk):
        inject = request.data.get('inject')
        if not isinstance(inject, bool):
            return Response(
                {'error': 'invalid_inject', 'detail': 'inject 必须是 true 或 false'},
                status=400,
            )
        try:
            attempt, created = opt_in_for_student(request.user, pk, inject=inject)
        except HexError as exc:
            return hex_error_response(exc)
        except QuizServiceError as exc:
            return quiz_error_response(exc)
        return Response({
            'hex': hex_state(attempt),
            'created': created,
            'deadline_at': attempt.deadline_at,
            'server_time': timezone.now(),
            'remaining_seconds': _remaining_seconds(attempt),
        }, status=201 if created else 200)


class HexDrawView(APIView):
    """学生抽一张海克斯。已抽过直接返回同一张（幂等），refresh=true 走积分刷新预留路径。"""

    permission_classes = [IsStudent]

    def post(self, request, pk):
        refresh = bool(request.data.get('refresh'))
        try:
            attempt, created = draw_for_student(request.user, pk, refresh=refresh)
        except HexError as exc:
            return hex_error_response(exc)
        payload = {
            'hex': hex_state(attempt),
            'created': created,
            'deadline_at': attempt.deadline_at,
            'server_time': timezone.now(),
            'remaining_seconds': _remaining_seconds(attempt),
        }
        if attempt.hex_card == 'question_sea' or refresh:
            # 「题海无边」抽到即加题，前端要立刻拿到加长后的试卷；
            # 换卡时反向同理——换掉题海无边会把追加的题撤掉，前端也得跟着回滚。
            payload.update(
                questions=student_snapshot_questions(attempt.snapshot_json),
                saved_answers=student_answers(attempt),
            )
        return Response(payload, status=201 if created else 200)


class HexStateView(APIView):
    """当前作答的海克斯状态，用于刷新页面后恢复卡面。"""

    permission_classes = [IsStudent]

    def get(self, request, pk):
        try:
            attempt = get_current_attempt(request.user, pk)
        except QuizServiceError as exc:
            return quiz_error_response(exc)
        return Response({
            **hex_state(attempt),
            'deadline_at': attempt.deadline_at,
            'server_time': timezone.now(),
            'remaining_seconds': _remaining_seconds(attempt),
        })


class HexSkipView(APIView):
    """「跳过一题」：指定一道题按答对计分，clear 表示取消。"""

    permission_classes = [IsStudent]

    def post(self, request, pk):
        try:
            with transaction.atomic():
                QuizSession.objects.select_for_update().filter(pk=pk).first()
                attempt = get_current_attempt(request.user, pk)
                attempt = designate_skip(
                    attempt,
                    position=request.data.get('position'),
                    clear=bool(request.data.get('clear')),
                )
        except HexError as exc:
            return hex_error_response(exc)
        except QuizServiceError as exc:
            return quiz_error_response(exc)
        return Response({
            'hex': hex_state(attempt),
            'skip_positions': (attempt.hex_effects or {}).get('skip_positions') or [],
        })


class HexShuffleView(APIView):
    """「错题洗牌」：把当前正在看的那道题换成一道没出过的备用题。

    由前端每 10 秒自动调用；冷却中、次数用尽、没有备用题都返回 200 +
    replaced=False，不报错，避免自动效果打断学生答题。
    """

    permission_classes = [IsStudent]

    def post(self, request, pk):
        serializer = QuizHexShuffleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            with transaction.atomic():
                QuizSession.objects.select_for_update().filter(pk=pk).first()
                attempt = (
                    QuizSubmission.objects.select_for_update()
                    .select_related('session')
                    .filter(
                        pk=data['attempt_id'], session_id=pk,
                        user=request.user, current_marker=True,
                    )
                    .first()
                )
                if not attempt:
                    raise HexError('attempt_not_found', '本次作答不存在', 404)
                if attempt.status != QuizSubmission.STATUS_IN_PROGRESS:
                    raise HexError('attempt_completed', '本次小测已经完成', 409)
                if attempt.session.status != QuizSession.STATUS_OPEN:
                    raise HexError('quiz_not_open', '小测当前未开放', 409)
                if attempt.deadline_at and timezone.now() >= attempt.deadline_at:
                    raise HexError('attempt_deadline_reached', '作答时间已结束', 410)
                result = shuffle_current_question(attempt, data['position'], _rng())
                if result.get('replaced'):
                    attempt.save(update_fields=[
                        'snapshot_json', 'answers_json', 'hex_effects',
                        'answer_revision', 'updated_at',
                    ])
        except HexError as exc:
            return hex_error_response(exc)
        payload = {
            'shuffle': result,
            'hex': hex_state(attempt),
            'revision': attempt.answer_revision,
        }
        if result.get('replaced'):
            payload.update(
                questions=student_snapshot_questions(attempt.snapshot_json),
                saved_answers=student_answers(attempt),
            )
        return Response(payload)


class HexTimeStopView(APIView):
    """「时间静止」：学生主动暂停 / 继续倒计时。

    暂停只记时间点，不动 deadline；继续时按实际暂停时长补时并扣额度。
    重复暂停、重复继续都幂等返回当前状态，连点不会多扣额度。
    """

    permission_classes = [IsStudent]

    def post(self, request, pk):
        serializer = QuizHexTimeStopSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            attempt = toggle_time_stop(
                request.user, pk, data['attempt_id'], data['revision'], data['action'],
            )
        except HexError as exc:
            return hex_error_response(exc)
        return Response({
            'hex': hex_state(attempt),
            'revision': attempt.answer_revision,
            'deadline_at': _effective_deadline(attempt),
            'server_time': timezone.now(),
            'remaining_seconds': _remaining_seconds(attempt),
        })


class HexActionView(APIView):
    permission_classes = [IsStudent]

    def post(self, request, pk):
        serializer = QuizHexActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            attempt = use_interactive_hex(
                request.user, pk, data['attempt_id'], data['revision'], data['item_ids'],
            )
        except HexError as exc:
            return hex_error_response(exc)
        except QuizServiceError as exc:
            return quiz_error_response(exc)
        payload = {'hex': hex_state(attempt), 'revision': attempt.answer_revision}
        if attempt.hex_card in SWAP_CARDS:
            payload.update(
                questions=student_snapshot_questions(attempt.snapshot_json),
                saved_answers=student_answers(attempt),
            )
        return Response(payload)


class LegacyQuizSubmitView(APIView):
    permission_classes = [IsStudent]

    def post(self, request, pk):
        return Response({
            'error': '小测接口已升级，请刷新页面后重新进入',
            'code': 'quiz_api_upgraded',
        }, status=410)


class QuizHtmlFileUploadView(APIView):
    """POST /api/info/quizzes/<pk>/attempt/html-files/<item_id>/ 上传 HTML 文件。

    只负责保存与判分，不改变作答状态：整卷仍走原来的交卷按钮。
    """
    permission_classes = [IsStudent]

    def post(self, request, pk, item_id):
        try:
            attempt_id = int(request.data.get('attempt_id') or 0)
            expected_version = int(request.data.get('expected_file_version') or 0)
        except (TypeError, ValueError):
            return Response(
                {'error': '请求参数格式不正确', 'code': 'invalid_request'}, status=400,
            )
        try:
            payload = save_html_upload(
                request.user, pk, item_id,
                attempt_id=attempt_id,
                expected_version=expected_version,
                uploaded_file=request.FILES.get('file'),
            )
        except QuizServiceError as exc:
            return quiz_error_response(exc)
        return Response(payload)


class QuizHtmlMaterialView(APIView):
    """GET .../html-files/<item_id>/materials/<asset>/ 取模板或备用素材包。

    材料按快照固化的版本 ID 取：题库事后换模板，已开考的学生仍拿到当时那份。
    """
    permission_classes = [IsStudent]

    def get(self, request, pk, item_id, asset):
        try:
            name, data, content_type = student_material(
                request.user, pk, item_id, asset,
                attempt_id=request.query_params.get('attempt_id'),
            )
        except QuizServiceError as exc:
            return quiz_error_response(exc)
        return attachment_response(name, data, content_type)


def _legacy_result_payload(attempt):
    base = {
        'submission_id': attempt.pk,
        'attempt_id': attempt.pk,
        'quiz_title': attempt.session.title,
        'status': attempt.status,
        'score': attempt.score,
        'correct_count': attempt.correct_count,
        'total_count': attempt.total_count,
        'submitted_at': attempt.submitted_at,
        'question_results': [],
        'legacy_record': True,
        'analysis_available': False,
        'can_retry': attempt.session.status == QuizSession.STATUS_OPEN,
    }
    raw = attempt.answers
    answers = raw.get('answers', raw) if isinstance(raw, dict) else {}
    shuffled = raw.get('shuffled', {}) if isinstance(raw, dict) else {}
    orders = raw.get('shuffled_orders', {}) if isinstance(raw, dict) else {}
    details = []
    try:
        for qid, user_answer in answers.items():
            question = Question.objects.get(pk=int(qid))
            if attempt.submitted_at and question.updated_at > attempt.submitted_at:
                return base
            order = orders.get(str(qid))
            display_user = shuffled.get(str(qid)) or user_answer
            source_options = {
                'A': question.option_a, 'B': question.option_b,
                'C': question.option_c, 'D': question.option_d,
            }
            if order and len(order) == 4:
                options_text = {
                    chr(65 + index): source_options[source]
                    for index, source in enumerate(order)
                }
                correct_display = chr(65 + order.index(question.answer.upper()))
            else:
                options_text = source_options
                correct_display = question.answer.upper()
            if str(user_answer).upper() == question.answer.upper():
                continue
            details.append({
                'question_id': question.pk,
                'text': question.text,
                'user_answer': display_user or None,
                'correct_answer': correct_display,
                'is_correct': False,
                'explanation': question.explanation,
                'options': {
                    letter: {
                        'text': text,
                        'is_user_answer': display_user == letter,
                        'is_correct_answer': correct_display == letter,
                    }
                    for letter, text in options_text.items()
                },
            })
    except (Question.DoesNotExist, TypeError, ValueError, KeyError):
        return base
    base['question_results'] = details
    base['analysis_available'] = True
    return base


class QuizResultView(APIView):
    permission_classes = [IsStudent]

    def get(self, request, pk):
        try:
            attempt = get_current_attempt(request.user, pk)
        except QuizServiceError as exc:
            return quiz_error_response(exc)
        if attempt.status not in SETTLED_STATUSES and attempt.snapshot_version != 0:
            return Response(
                {'error': '本次小测尚未提交', 'code': 'attempt_in_progress'}, status=409,
            )
        from points.services import info_quiz_points_for_attempt

        payload = result_payload(attempt) if attempt.snapshot_version == 1 else _legacy_result_payload(attempt)
        payload['quiz_points'] = str(info_quiz_points_for_attempt(attempt))
        return Response(payload)
