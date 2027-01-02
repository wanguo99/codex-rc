SITES = {
    "system-update-state": {
        142: ("pending.timers", "initial(pending)"),
        154: ("300000", "renew(pending,revoked,allowed,await act())"),
        170: ("again.open", "duplicate(waiting,again)"),
        198: ("ok.timers", "retry(error,ok)"),
        212: ("end.error", "configuration(holding,conflict,end)"),
        239: ("pending.message", "block(issue,pending,await act('check'))"),
        243: ("ok.installing", "unknown(issue,pending,ok)"),
        263: ("waiting.timers", "install(waiting,submission)"),
        270: ("1200", "quick(started,await act())"),
        307: ("poll.receipt", "lost(problem,previous,interrupted,poll)"),
        313: ("result.open", "finished(state,interrupted,result)"),
        359: ("newer.timers", "adopt(first,newer,other)"),
    }
}

CASES = {
    *(
        f"W24-{n:03}"
        for n in [
            653,
            654,
            658,
            660,
            661,
            664,
            665,
            *range(667, 670),
            673,
            *range(677, 680),
            682,
            684,
            686,
            689,
            690,
            692,
            693,
        ]
    ),
}
