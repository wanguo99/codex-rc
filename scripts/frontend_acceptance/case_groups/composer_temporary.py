"""Check the local-only component without providing an account prompt port."""

SITES = {
    "composer-prompts": {
        269: ("component(t)", "observe(p)"),
        296: ("window.props.templates", "saved(p,panel)"),
    }
}
CASES = {"W15-136"}
