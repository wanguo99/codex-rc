# 022 · 联调工具全量复核

2027-01-01。022 的增量代码和问题表在同一环境运行。首次使用仓库内私有 TMPDIR。归档、重试和迁移工具中有明确要求私有输出不得位于版本库的保护。3 条断言先触及目录保护，15 条抛出路径异常。第二次只将 TMPDIR 设置到仓库外新建的私有目录，并启用逐项输出。原判断、输入及测试未删改。

|轮次|测试方法|结果|秒|私有日志 SHA-256|
|---|---:|---|---:|---|
|仓库内|1,201|3 项失败、15 项错误，含子测试|79.292|edd792eb9dcf58a3ee7aeae450ebd49ff5cd402645067c1abf7e1be2f24fef7c|
|仓库外|1,201|全部通过|77.314|62a37c5d672005c5052f92062ffeff32d829811df8e3869edcf72cfd705a2774|

[运行方式](../../../integration/README.md)。本轮是联调工具回归，不能代替产品、审计或长稳验收。编号对应[定位及复验](../../progress/integration-018-followup.tsv)。每条均在第二轮看到完整方法通过，保留跨 001 和 007 的两个子输入。

|子项|测试方法与子输入|首轮类别|首个路径错误|
|---|---|---|---|
|IT119.06|test_archive_triage.ArchiveTriage.test_rust_same_fe10_expectations_distinct_controls_and_retry_export (number='001')|ERROR|Separate outputs and keep replay selectors private|
|IT119.07|test_archive_triage.ArchiveTriage.test_rust_same_fe10_expectations_distinct_controls_and_retry_export (number='007')|ERROR|Separate outputs and keep replay selectors private|
|IT119.08|test_candidate_migration.Receipts.test_rechecks_only_use_an_unchanged_first_report_and_one_failing_profile|ERROR|Use a private first attempt|
|IT119.09|test_completion_groups.Receipt.test_log_order_completeness_and_repeat_only_on_failure|ERROR|Use private logs|
|IT119.10|test_goal_conditions.GoalConditions.test_output_is_fresh_or_read_only|ERROR|Use dedicated output folder|
|IT119.11|test_joint.Joint.test_first_failure_preserved_without_stopping_independent_checks|ERROR|Use private scratch|
|IT119.12|test_observations.JointBatches.test_007_partial_index_uses_its_own_archive_and_no_001_verdict|ERROR|Trials stay private|
|IT119.13|test_reconcile_state.Receipts.test_both_candidates_use_the_selected_original_and_preserve_a_failed_restart (number='001')|ERROR|Use new private scratch outside of the matrix, venv and repository|
|IT119.14|test_reconcile_state.Receipts.test_both_candidates_use_the_selected_original_and_preserve_a_failed_restart (number='007')|ERROR|Use new private scratch outside of the matrix, venv and repository|
|IT119.15|test_selection_observation.Selection.test_host_reports_every_engine_and_keeps_initial_failures|ERROR|Use a new private directory|
|IT119.16|test_transition_review.TransitionEvidence.test_reopen_recalculates_logs_and_exit_codes|ERROR|Private logs only|
|IT119.17|test_web_triage.WebTriage.test_partial_pair_exports_reconcile_and_leave_unknown_text_private (number='001')|ERROR|Keep pilot reports private|
|IT119.18|test_web_triage.WebTriage.test_partial_pair_exports_reconcile_and_leave_unknown_text_private (number='007')|ERROR|Keep pilot reports private|
|IT119.19|test_web_triage.WebTriage.test_private_run_binding_and_modified_inputs (number='001')|ERROR|Use private runs outside the repo|
|IT119.20|test_web_triage.WebTriage.test_private_run_binding_and_modified_inputs (number='007')|ERROR|Use private runs outside the repo|
|IT119.21|test_archive_triage.ArchiveTriage.test_private_selectors_and_incomplete_data_never_enter_checkout|FAIL|Separate outputs and keep replay selectors private|
|IT119.22|test_candidate_rust_archive.CandidateRust.test_export_requires_complete_retry_union_and_scoped_contrast|FAIL|Use fresh separate output and private retry locations|
|IT119.23|test_web_triage.WebTriage.test_baseline_disallows_pilot_and_b_inputs (extra={'partial': True})|FAIL|Keep pilot reports private|
