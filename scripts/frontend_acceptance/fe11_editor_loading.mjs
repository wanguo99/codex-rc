// W18-356..383. A deferred module must not expose an empty actionable card.
import assert from "node:assert/strict";
import test from "node:test";
import { withWorkspaceFixture } from "../../frontend/tests/workspace/fixture.mjs";
import { loginWorkspace } from "../../frontend/tests/workspace/login.mjs";
import { presentQuestions } from "../../frontend/tests/workspace/question-cards.mjs";

const moduleURL = "**/assets/QuestionEditor-*.js";
for (const mode of ["ready", "withdraw", "failure"]) {
  test("W18-356 deferred question controls · " + mode, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page } = ctx;
      page.setDefaultTimeout(9000);
      const gate = Promise.withResolvers();
      let loads = 0;
      await page.route(moduleURL, async (route) => {
        loads++;
        await gate.promise;
        if (mode === "failure") await route.abort();
        else await route.continue();
      });
      try {
        ctx.updateAttention(false, undefined, false);
        await loginWorkspace(ctx);
        assert.equal(loads, 0);
        const stack = page.locator(".interaction-window-stack");
        const pending = stack.getByText("正在加载问题…");
        const card = stack.locator(".request-card");
        presentQuestions(
          ctx,
          [
            {
              id: "colour",
              header: "选择",
              question: "合成颜色",
              options: [{ label: "蓝" }, { label: "绿" }],
            },
          ],
          true,
        );
        await stack.locator(".interaction-banner-main").click();
        await pending.waitFor();
        assert.equal(await card.count(), 0);
        assert.equal(loads, 1);
        if (mode === "withdraw") {
          ctx.controls.windowFixtures = { east: [], west: [] };
          ctx.updateAttention(false, undefined, false);
          ctx.publish();
          await pending.waitFor({ state: "detached" });
        }
        const done =
          mode === "failure"
            ? page.waitForEvent("requestfailed", (r) =>
                r.url().includes("QuestionEditor-"),
              )
            : page.waitForResponse(moduleURL);
        gate.resolve();
        await done;
        await pending.waitFor({ state: "detached" });
        if (mode === "ready") {
          await card.waitFor();
          assert.equal(await card.locator(".option").count(), 2);
          assert.equal(
            await card
              .getByRole("button", { name: "绿", exact: true })
              .isEnabled(),
            true,
          );
        } else {
          if (mode === "failure")
            await stack
              .getByRole("alert")
              .filter({ hasText: "问题加载失败" })
              .waitFor();
          else
            await page.evaluate(
              () =>
                new Promise((resolve) =>
                  requestAnimationFrame(() => requestAnimationFrame(resolve)),
                ),
            );
          assert.equal(await card.count(), 0);
          assert.equal(await stack.locator(".question").count(), 0);
        }
        assert.deepEqual(
          [ctx.windowWrites, ctx.interactionWrites, ctx.commandWrites],
          [[], [], []],
        );
      } finally {
        gate.resolve();
      }
    }),
  );
}
