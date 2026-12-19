import asyncio
from dataclasses import replace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from central_fixture import CentralFixture
from codex_rc.central.web import create_central_app


class ServiceGraphTests(CentralFixture, IsolatedAsyncioTestCase):
    def test_shared_dependencies_and_independent_budgets(self):
        state = create_central_app(self.central).state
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
        with patch("codex_rc.central.services.OperationExecutor", return_value=None):
            with self.assertRaisesRegex(ValueError, "operation_executor"):
                create_central_app(self.central)

    async def test_connection_shutdown_failure_still_closes_journal(self):
        app = create_central_app(self.central)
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
        app = create_central_app(self.central, operational_metrics=True)
        before = asyncio.all_tasks()
        with (
            patch("codex_rc.central.web.observe_runtime", new=lambda *_: 1),
            self.assertRaises(TypeError),
        ):
            async with app.router.lifespan_context(app):
                self.fail("startup should fail")
        self.assertFalse(asyncio.all_tasks() - before)
