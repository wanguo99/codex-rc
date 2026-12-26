import asyncio
from dataclasses import replace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from web_account_fixture import WebAccountFixture
from codex_rc.server.web import create_app


class ServiceGraphTests(WebAccountFixture, IsolatedAsyncioTestCase):
    def test_shared_dependencies_and_independent_budgets(self):
        state = create_app(self.config).state
        self.assertIs(state.operation_executor.connections, state.connections)
        self.assertIs(state.operation_executor.journal, state.operation_journal)
        self.assertIs(state.operation_journal.repo, state.repository)
        self.assertIsNot(state.read_budget, state.snapshot_budget)
        self.assertEqual(state.operational_counts()["inFlightReads"], 0)
        self.assertIs(state.services.operation_executor, state.operation_executor)
        with self.assertRaisesRegex(ValueError, "independent budgets"):
            replace(state.services, snapshot_budget=state.read_budget)
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            replace(state.services, operation_executor=AsyncMock())

    def test_missing_executor_fails_before_serving(self):
        with patch("codex_rc.server.services.OperationExecutor", return_value=None):
            with self.assertRaisesRegex(ValueError, "operation_executor"):
                create_app(self.config)

    async def test_connection_shutdown_failure_still_closes_journal(self):
        app = create_app(self.config)
        recovery = app.state.operation_journal.recovery
        with (
            patch.object(app.state.connections, "close", AsyncMock(side_effect=RuntimeError("close failed"))),
            patch.object(recovery.writer, "close", wraps=recovery.writer.close) as close,
            self.assertRaisesRegex(RuntimeError, "close failed"),
        ):
            async with app.router.lifespan_context(app):
                await asyncio.sleep(0)
        close.assert_awaited_once()

    async def test_metrics_start_failure_does_not_leak_maintenance(self):
        app = create_app(self.config, operational_metrics=True)
        maintenance = app.state.connections.thread_cleanup
        before = asyncio.all_tasks()
        with (
            patch.object(maintenance, "recover", wraps=maintenance.recover) as scan,
            patch("codex_rc.server.web.observe_runtime", new=lambda *_: 1),
            self.assertRaises(TypeError),
        ):
            async with app.router.lifespan_context(app):
                self.fail("startup should fail")
        scan.assert_not_awaited()
        self.assertFalse(asyncio.all_tasks() - before)
