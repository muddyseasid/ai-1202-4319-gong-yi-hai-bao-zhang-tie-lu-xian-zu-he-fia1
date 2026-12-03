# 公益海报张贴路线组合业务模块与运行约束

领域 AI/ML · 搜索与推荐

## 功能模块

| 序号 | 模块 | 职责 | 实现 | 测试 |
|---|---|---|---|---|
| M1 | 来源登记 | 按来源编号和修订号记录提交，隔离格式异常及同版冲突。 | `src/posterwalk/board_inventory/service.py`、`src/posterwalk/board_inventory/manifest.py` | `tests/test_intake.py` |
| M2 | 在线发布 | 事务提交当前索引、词典与授权指纹。撤回与收紧授权跨回滚保留。 | `src/posterwalk/permit_maps/service.py`、`src/posterwalk/permit_maps/reconcile.py` | `tests/test_edition.py` |
| M3 | 查询理解 | 按生效窗口解读词典，以原文字符区间提供改写证据。 | `src/posterwalk/poster_intent/service.py`、`src/posterwalk/poster_intent/rewrite.py` | `tests/test_query.py` |
| M4 | 多路检索 | 先检验可见范围，再融合文本倒排与第二条检索路径。 | `src/posterwalk/walk_postings/service.py`、`src/posterwalk/walk_postings/postings.py` | `tests/test_recall.py` |
| M5 | 业务裁决 | 把候选裁决为可接受或排除，记录业务依据和必要的数值。 | `src/posterwalk/itinerary_solver/service.py`、`src/posterwalk/itinerary_solver/solver_rules.py` | `tests/test_policy.py`、`tests/test_continuation.py` |
| M6 | 线上事件 | 把停用、授权、观测和预约事件绑定在对象修订与生效时刻上。 | `src/posterwalk/board_notices/service.py`、`src/posterwalk/board_notices/fold.py` | `tests/test_events.py` |
| M7 | 响应记录 | 记载查询序号与裁决，产生可对账的结果及操作证据。 | `src/posterwalk/posting_route/service.py`、`src/posterwalk/posting_route/present.py` | `tests/test_receipt.py` |

## 运行约束与回归验证

| 编号 | 边界情形 | 处理 | 实现 | 测试 |
|---|---|---|---|---|
| TRAP-14 | 来源键和修订号一致但内容冲突 | 这组记录隔离并保留行号 | `src/posterwalk/board_inventory/manifest.py` | `tests/test_intake.py::TestIntake::test_conflicting_source_revision` |
| TRAP-23 | 服务到期时刻重复计算 | 按半开区间剔除已过期记录 | `src/posterwalk/walk_postings/contracts.py` | `tests/test_recall.py::TestRecall::test_expiry_is_half_open` |
| TRAP-26 | 两次发布争用在线版号 | 比较当前版号后拒绝过期提交 | `src/posterwalk/permit_maps/service.py` | `tests/test_edition.py::TestEdition::test_stale_release_rejected` |
| TRAP-35 | 当前用户整批候选均被屏蔽 | 安全返回空结果和有效计数 | `src/posterwalk/walk_postings/service.py` | `tests/test_recall.py::TestRecall::test_all_masked_returns_empty` |
| TRAP-42 | 较新的观测值提前进入历史请求 | 仍以请求时间过滤特征事件 | `src/posterwalk/board_notices/fold.py` | `tests/test_events.py::TestLiveSignals::test_future_reading_cannot_reach_earlier_lookup` |
| TRAP-43 | 没有正向检索证据 | 返回证据不足，覆盖率为零 | `src/posterwalk/posting_route/present.py` | `tests/test_receipt.py::TestReceipt::test_empty_result_has_zero_coverage_and_a_named_outcome` |
| TRAP-45 | 兼容字符改变归一化长度 | 改写位置可回到原文字符区间 | `src/posterwalk/poster_intent/contracts.py` | `tests/test_query.py::TestQuery::test_original_offsets_survive_unicode_expansion` |
| TRAP-50 | 两条召回路径分数级差过大 | 采用秩融合，缩放后排序一致 | `src/posterwalk/walk_postings/postings.py` | `tests/test_recall.py::TestRecall::test_rank_fusion_is_invariant_under_channel_scaling` |
| TRAP-53 | 同批次其余请求有不同长度 | 按请求独立构造和裁决候选 | `src/posterwalk/posting_route/service.py` | `tests/test_receipt.py::TestReceipt::test_mixed_batch_matches_single_request` |
| TRAP-54 | 词典更新时旧检索条目被复用 | 联动更新各阶段版本与输入指纹 | `src/posterwalk/permit_maps/service.py` | `tests/test_receipt.py::TestReceipt::test_revision_invalidates_every_stage_and_returns_from_new_process` |
| TRAP-55 | 已贴站被再次派发且重复占用街区与预算 | 已贴站改为 `POSTED_ALREADY`，街区块计入覆盖、耗时计入已用预算 | `src/posterwalk/itinerary_solver/solver_rules.py` | `tests/test_continuation.py::TestContinuation::test_posted_stop_is_not_dispatched_but_still_covers_its_block` |
| TRAP-56 | 保留约站挤掉补往必达街区的时间 | 必达街区优先于约站，约站只在不挤占时保留 | `src/posterwalk/itinerary_solver/solver_rules.py` | `tests/test_continuation.py::TestContinuation::test_required_block_outranks_a_booking_when_time_is_short` |
| TRAP-57 | 已贴站随后封栏被当作未覆盖而重复补站 | 已贴记录越过后来的封栏仍计街区覆盖 | `src/posterwalk/walk_postings/service.py` | `tests/test_continuation.py::TestContinuation::test_posted_record_survives_a_later_block` |
| TRAP-58 | 原路线未贴站中途封栏仍进入续走路线 | 续走只召回当前可见的合规栏 | `src/posterwalk/walk_postings/service.py` | `tests/test_continuation.py::TestContinuation::test_unposted_stop_blocked_mid_route_is_avoided` |
| TRAP-59 | 剩余预算不足仍派发下一站 | 预算耗尽时路线留空并列出未补必达街区 | `src/posterwalk/itinerary_solver/solver_rules.py` | `tests/test_continuation.py::TestContinuation::test_remaining_leg_left_blank_when_budget_is_spent` |
| TRAP-60 | 词典更新后续走仍用旧倒排结果 | 续走沿用当前版号检索，新召回的合规栏可进路线 | `src/posterwalk/walk_postings/service.py` | `tests/test_continuation.py::TestContinuation::test_dictionary_update_recalls_a_board_into_the_continuation` |

变动的完整示例在 `sample_data/board-inventory.json`。依次执行登记、发布、正常查询、续走查询、线上事件、退化查询、增量发布及回滚，由 `demo` 在独立台账重放。
