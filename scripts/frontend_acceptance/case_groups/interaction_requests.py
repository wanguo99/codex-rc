"""Check each interaction_requests case only on its own inputs and postconditions."""

SITES = {
    "decisions-validity": {
        112: ("result.same", "validate(p,approval,question,asyncOne)"),
    },
    "decisions-cards": {
        178: ("保留待处理标记", "presentation(p,mode,async,how)"),
    },
    "decisions-approval": {
        284: ("option.chosen", "contextIssue(p,reason)"),
        286: ("emitted(p)", "submitted(p,kinds[0],patch)"),
    },
    "decisions-store": {
        125: ("model(t)", "badges(p)"),
    },
    "decisions-entry": {
        67: ("示例问题", "entered(ctx,auto,'row',how,target)"),
        82: ("for (const how", "beforeHeader(ctx)"),
        86: ("active(button", "header(ctx,how,stack(p))"),
        94: ("other(p)", "filtered(p,search,sessionRow)"),
        108: ("示例问题", "entered(ctx,auto,'offList',how,target)"),
        132: ("示例问题", "entered(ctx,auto,'row','tap',target)"),
        135: ("tap()", "beforeHeader(ctx)"),
        139: ("示例问题", "header(ctx,'tap',target)"),
        151: ("已输入", "entered(ctx,auto,'offList','tap',target)"),
        152: ("windowWrites", "restored(p,auto,field(target),windowWrites)"),
        161: ("component(t)", "outsidePage(workbench)"),
    },
    "review/review-workspace-click": {
        315: ("项目 B", "selectedElsewhere(ctx,text,picked,full,mobile)"),
        320: ("attention.isEnabled()", "retainedElsewhere(ctx,attention,mobile)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(1, 27), *range(660, 682), 952, 953]}
