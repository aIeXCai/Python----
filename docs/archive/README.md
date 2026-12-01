# PRD 与开发文档归档

2026-12-01 核对主线提交与现有验收记录。归档包含 18 项、33 份文档。后续需求记录在 [PRD 目录](../prd/)，实施和验收记录在 [DEV 目录](../dev/)。

| 已完成事项 | 归档文档 | 完成依据 |
| --- | --- | --- |
| AI 学习助手 | [PRD](prd/2026-04-27-ai-chat-assistant-prd.md) · [DEV](dev/2026-04-27-ai-chat-assistant-dev.md) | 主线实现提交 `1835dba`，DEV 标记 Step 1–8 完成。 |
| AI 课在线 IDE | [PRD](prd/2026-05-09-ai-course-online-ide-prd.md) | 主线实现提交 `4cc4a1b`。编辑、运行、标准输入和提交流程均已接入，执行架构后来迁移至异步 Runner。 |
| 阶段 1 生产配置与同源 API | [PRD](prd/2026-09-01-production-alicloud-deployment-prd.md) · [DEV](dev/2026-09-01-production-alicloud-deployment-dev.md) | 阶段完成报告和主线提交 `313bac7`。 |
| 阶段 2 MySQL 接入与迁移演练 | [PRD](prd/2026-09-01-mysql-migration-prd.md) · [DEV](dev/2026-09-01-mysql-migration-dev.md) | 阶段完成报告记录两轮迁移演练和核账结果，主线提交 `313bac7`。 |
| 阶段 3 账号与学生数据安全 | [PRD](prd/2026-09-01-account-student-data-security-prd.md) · [DEV](dev/2026-09-01-account-student-data-security-dev.md) | 阶段完成报告记录 SQLite、MySQL 迁移和验证结果，主线提交 `313bac7`。 |
| 阶段 4 信息科技小测可信度 | [PRD](prd/2026-09-02-info-quiz-integrity-prd.md) · [DEV](dev/2026-09-02-info-quiz-integrity-dev.md) | 阶段完成报告记录全量验证和教学使用后的修订，主线提交 `313bac7`。 |
| 信息科技小测班级可见范围 | [PRD](prd/2026-09-02-quiz-class-visibility-prd.md) · [DEV](dev/2026-09-02-quiz-class-visibility-dev.md) | PRD 记录已实施，主线含教师配置、学生访问限制和回归用例。 |
| 信息科技小测全状态编辑与安全删除 | [PRD](prd/2026-09-02-quiz-edit-delete-prd.md) · [DEV](dev/2026-09-02-quiz-edit-delete-dev.md) | PRD 记录已实施，主线含编辑、归档删除及历史成绩保留用例。 |
| AI 题目发布管理 | [PRD](prd/2026-09-04-ai-problem-publishing-prd.md) · [DEV](dev/2026-09-04-ai-problem-publishing-dev.md) | 主线提交 `ca2664a`，15 项后端定向测试通过，2026-12-01 用户确认已验收通过。 |
| 阶段 6 数据规范与业务权限 | [PRD](prd/2026-09-04-data-normalization-business-permissions-prd.md) · [DEV](dev/2026-09-04-data-normalization-business-permissions-dev.md) | 主线提交 `313bac7`，SQLite、MySQL 与前端自动化验证通过，2026-12-01 用户确认已验收。 |
| AI 混合题库与自由组卷 | [PRD](prd/2026-09-11-ai-mixed-question-bank-quiz-prd.md) · [DEV](dev/2026-09-11-ai-mixed-question-bank-quiz-dev.md) | 主线提交 `efa2829`、`6a09fd5`。2026-12-01 用户确认现行课堂方案已验收。 |
| 跨平台本机 Runner | [PRD](prd/2026-09-15-cross-platform-local-runner-prd.md) · [DEV](dev/2026-09-15-cross-platform-local-runner-dev.md) | Step 0–7 已完成，主线提交 `5358ea1`。2026-12-01 按用户决定归档过渡方案，Windows 实机验收暂无完成记录。 |
| AI 自由练习 | [PRD](prd/2026-09-20-ai-free-practice-prd.md) · [DEV](dev/2026-09-20-ai-free-practice-dev.md) | DEV 记录各步完成及测试结果，主线实现提交 `3be0a36`。 |
| AI 小测编程题重做 | [PRD](prd/2026-09-30-ai-quiz-programming-redo-prd.md) · [DEV](dev/2026-09-30-ai-quiz-programming-redo-dev.md) | DEV 留有回归和构建记录，主线实现提交 `5332214`。 |
| 七年级 2.1 在编辑区调试第一段代码 | [PRD](prd/2026-09-30-grade7-unit2-chapter1-code-debugging-prd.md) | 课件、演示代码、编程练习与 10 道选择题已合入主线（`5332214`）。2026-12-01 按教学资源已齐归档。 |
| 学生登录错误精确提示 | [PRD](prd/2026-09-30-student-login-error-feedback-prd.md) · [DEV](dev/2026-09-30-student-login-error-feedback-dev.md) | 主线含登录 401 分流、中文错误提示和回归用例，见 `5332214` 与 `31b8033`。 |
| 打字登山练习 | [PRD](prd/2026-11-20-typing-mountain-practice-prd.md) · [DEV](dev/2026-11-20-typing-mountain-practice-dev.md) | 七、八年级现版已合入主线（PR #5 及后续提交）。2026-12-01 按用户决定归档。 |
| 信息科技小测海克斯抽卡初版 | [PRD](prd/2026-11-23-info-quiz-hextech-buff-prd.md) | 基础抽卡功能已合入主线（`20202d6`）。现行需求见牌库和规则 2.0；2026-12-01 用户确认归档，教师端统计页暂缓。 |
