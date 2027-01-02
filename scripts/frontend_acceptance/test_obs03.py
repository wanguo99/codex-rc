"""Content-free checks of OBS-03 ordering. No network, backend or timed load."""

import json
from unittest import IsolatedAsyncioTestCase, main
from unittest.mock import patch

import httpx

import obs03


class HistoryFollowUps(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        with patch("soak_metrics.build_context", return_value={}):
            self.obs = obs03.HistoryObservations()
        self.clock = self.enterContext(patch.object(obs03, "monotonic"))
        self.clients = [
            httpx.AsyncClient(transport=httpx.MockTransport(lambda _: self.fail("Unexpected I/O")))
            for _ in range(2)
        ]
        for client in self.clients:
            self.addAsyncCleanup(client.aclose)
        self.obs.track_requests(self.clients)

    async def request(self, when, device=0, target="alpha", thread="one"):
        self.clock.return_value = self.obs.started + when
        path = f"/api/v2/targets/{target}/threads/{thread}/transcript"
        request = httpx.Request("GET", "https://127.0.0.1" + path)
        for hook in self.clients[device].event_hooks["request"]:
            await hook(request)
        return request

    async def reply(self, when, request, status=200):
        self.clock.return_value = self.obs.started + when
        await self.obs.response(httpx.Response(status, request=request))

    def observation(self):
        return self.obs.report()["obs03"]

    async def test_earlier_request_other_target_thread_or_device(self):
        pending = await self.request(1)
        await self.reply(3, await self.request(2), 409)
        await self.reply(4, pending)
        await self.reply(6, await self.request(5, target="beta"))
        first = {"atSeconds": 3, "status": 409}
        self.assertEqual(self.observation()["laterRequests"], [first])
        await self.reply(8, await self.request(7, thread="two"))
        first["sameTarget200Seconds"] = 5
        self.assertEqual(self.observation()["laterRequests"], [first])
        await self.reply(10, await self.request(9, device=1))
        first["sameThread200Seconds"] = 7
        self.assertEqual(self.observation()["laterRequests"], [first])
        await self.reply(12, await self.request(11))
        first["sameDeviceThread200Seconds"] = 9
        await self.reply(14, await self.request(13))
        self.assertEqual(self.observation()["laterRequests"], [first])
        self.assertNotIn("alpha", json.dumps(self.observation()))

    async def test_fixture_hook_tags_requests_without_changing_http(self):
        replies = iter([409, 200])

        def reply(request):
            self.assertFalse(any("obs03" in key for key in request.headers))
            return httpx.Response(next(replies))

        client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
        self.addAsyncCleanup(client.aclose)

        async def run(_args, report, _baseline):
            from soak_fixture import synthetic_targets

            client.event_hooks["response"].append(report.response)
            await synthetic_targets()
            path = "https://127.0.0.1/api/v2/targets/alpha/threads/one/transcript"
            await client.get(path)
            await client.get(path)
            return report.report()["obs03"]

        with (
            patch("soak_metrics.build_context", return_value={}),
            patch.object(obs03.soak_fixture, "synthetic_targets", return_value=([], [client], {}, {})),
            patch.object(obs03.soak, "run", run),
        ):
            self.clock.return_value = self.obs.started
            report = await obs03.measure(None)
        self.assertEqual(report["historyStatus"], {409: 1, 200: 1})
        self.assertIn("sameDeviceThread200Seconds", report["laterRequests"][0])

    async def test_distinct_failures_survive_scan_noise_and_overflow_is_explicit(self):
        for at in range(129):
            await self.reply(at + 0.5, await self.request(at), 503)
        for _ in range(70):
            self.obs.mark("scanFailed")
        await self.reply(131, await self.request(130))
        report = self.observation()
        self.assertEqual(len(report["laterRequests"]), 128)
        self.assertEqual(report["omittedFailures"], 1)
        self.assertEqual(report["laterRequests"][0]["sameDeviceThread200Seconds"], 130.5)
        self.assertEqual(report["historyStatus"], {503: 129, 200: 1})


if __name__ == "__main__":
    main()
