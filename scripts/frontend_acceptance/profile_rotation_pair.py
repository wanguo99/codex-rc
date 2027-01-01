"""Check the two-stage Python password/session issue failure in a private registry.

Only the final replacement issuance for the synthetic changed member is failed.
The real password change, device revocation and later logins are unaffected.
Rust issues the replacement within one transaction, so only its normal path is
checked, without claiming to reproduce a Python-only post-change conflict.
"""

from unittest.mock import patch

from account_pair import main
import runtime_pair


def check_rotation():
    create_app = runtime_pair.create_app
    delayed = set()
    rejected = []

    def with_unavailable_issue(config):
        application = create_app(config)
        repository = application.state.repository
        change = repository.change_password
        issue = repository.issue

        def changed(identity, expected_hash, encoded):
            change(identity, expected_hash, encoded)
            if identity.username == "rotating-member":
                delayed.add(identity.user_id)

        def unavailable(user_id, *args, **kwargs):
            if user_id in delayed:
                delayed.remove(user_id)
                rejected.append(user_id)
                raise ValueError("Temporary issuance failure")
            return issue(user_id, *args, **kwargs)

        repository.change_password = changed
        repository.issue = unavailable
        return application

    with patch.object(runtime_pair, "create_app", side_effect=with_unavailable_issue) as prepared:
        main("profile_rotation_pair.mjs")
    if prepared.called:
        assert prepared.call_count == 1
        assert not delayed and len(rejected) == 2 and rejected[0] == rejected[1]


if __name__ == "__main__":
    check_rotation()
