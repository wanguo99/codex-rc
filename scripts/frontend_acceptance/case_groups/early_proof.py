SITES = {
    "refresh-visibility": {100: ("original.evaluate", "scanCleanup(p)")},
    "proof-late-sync": {
        145: ("flush()", "observe(event,calls)", "sync"),
        181: ("outgoing.value", "prune(event,c,scopes)", "sync"),
        191: ("refreshPending", "queue(event,scopes[0])", "sync"),
        201: ("responsive()", "defer(event,c,due(),true)", "sync"),
        210: ("probing.value", "restored(event,c,due(),true)", "sync"),
        222: ("probing.value", "defer(event,c,due(),false)", "sync"),
        225: ("responsive()", "restored(event,c,due(),false)", "sync"),
        235: ("connected()", "connected(event,c,true)", "sync"),
        241: ("connected()", "connected(event,c,false)", "sync"),
        256: ("receiveTranscript", "mode(event,c,frame,false)", "sync"),
        259: ("receiveTranscript", "mode(event,c,frame,false)", "sync"),
        264: ("receiveTranscript", "mode(event,c,frame,true)", "sync"),
        303: ("poll()", "quiet(event,intervals)", "sync"),
        306: ("poll()", "quiet(event,intervals)", "sync"),
        310: ("poll()", "poll(event,due(),false)", "sync"),
        314: ("poll()", "poll(event,due(),true)", "sync"),
        321: ("])", "newTask(event,fire,flush,poll,due)"),
        328: ("events.size", "ready(event,events,intervals,timers)", "sync"),
        331: ("events.size", "stopped(event,events,intervals,timers)", "sync"),
    },
}

CASES = {
    *(f"W22-{n:03}" for n in [*range(92, 97), *range(105, 110), 111, *range(113, 117), *range(121, 129)]),
}
