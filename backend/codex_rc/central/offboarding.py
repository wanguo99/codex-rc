"""Central account departure and offline administrator succession."""

import secrets
import sys
from time import time

from ..passwords import hash_password


def revoke_devices(db, user):
    db.execute("UPDATE devices SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (time(), user))
    db.execute("DELETE FROM web_sessions WHERE user_id=?", (user,))


def depart(repo, user, actor):
    with repo.db(write=True) as db:
        repo.require_admin(db, actor)
        row = db.execute("SELECT * FROM users WHERE id=?", (user,)).fetchone()
        if row is None:
            raise KeyError(user)
        if row["platform_role"] == "admin":
            raise ValueError("请先由部署者完成平台管理员交接。")
        if row["departed_at"] is not None:
            return repo.user_view(row)
        now = time()
        db.execute(
            "UPDATE users SET enabled=0,departed_at=?,password_hash=? WHERE id=?", (now, "!departed", user)
        )
        revoke_devices(db, user)
        db.execute("DELETE FROM account_tickets WHERE issuer=? OR subject=?", (user, user))
        db.execute("DELETE FROM environment_requests WHERE user_id=?", (user,))
        db.execute(
            "UPDATE central_operations SET state='unknown',updated_at=? WHERE user_id=? AND state IN ('submitting','awaiting_confirmation')",
            (now, user),
        )
        db.execute("UPDATE approved_bindings SET enabled=0 WHERE user_id=? AND enabled=1", (user,))
        db.execute(
            "UPDATE targets SET status='disabled' WHERE workspace_id IN (SELECT id FROM workspaces WHERE owner_id=?) AND status!='disabled'",
            (user,),
        )
        db.execute("DELETE FROM target_passwords WHERE user_id=?", (user,))
        db.execute("DELETE FROM target_credentials WHERE user_id=?", (user,))
        db.execute("DELETE FROM target_grants WHERE user_id=?", (user,))
        db.execute("INSERT INTO revocations VALUES('departure',?,?)", (user, now))
        repo.audit_event(db, actor, "user.offboard", "success", user)
        return repo.user_view(db.execute("SELECT * FROM users WHERE id=?", (user,)).fetchone())


def set_platform_role(repo, user, role, actor, *, protected_owner=None):
    """Change only platform privileges; preserve explicitly owned environments."""
    if role not in {"admin", "user"}:
        raise ValueError("无效的用户角色。")
    with repo.db(write=True) as db:
        repo.require_admin(db, actor)
        row = db.execute("SELECT * FROM users WHERE id=?", (user,)).fetchone()
        if row is None:
            raise KeyError(user)
        if not row["enabled"] or row["departed_at"] is not None:
            raise ValueError("仅可调整已启用且未离职的账号。")
        if row["platform_role"] == role:
            return repo.user_view(row), False
        if role == "admin" and row["must_change_password"]:
            raise ValueError("该用户须先完成初始密码设置。")
        if role == "user":
            if user == protected_owner:
                raise ValueError("请先由部署者调整本机管理员绑定。")
            if not db.execute(
                """SELECT 1 FROM users WHERE id!=? AND enabled=1
                AND platform_role='admin' AND must_change_password=0 LIMIT 1""",
                (user,),
            ).fetchone():
                raise ValueError("至少保留一名已完成密码设置的启用管理员。")
        db.execute("UPDATE users SET platform_role=? WHERE id=?", (role, user))
        revoke_devices(db, user)
        db.execute("DELETE FROM account_tickets WHERE issuer=? OR subject=?", (user, user))
        db.execute("DELETE FROM account_recovery WHERE user_id=?", (user,))
        repo.audit_event(
            db, actor, "platform.promote" if role == "admin" else "platform.demote", "success", user
        )
        return repo.user_view(db.execute("SELECT * FROM users WHERE id=?", (user,)).fetchone()), True


def transfer_platform_admin(repo, former, successor):
    if former == successor:
        raise ValueError("Select two distinct Web accounts.")
    with repo.db(write=True) as db:
        src = db.execute("SELECT id,platform_role,enabled FROM users WHERE username=?", (former,)).fetchone()
        dst = db.execute(
            "SELECT id,platform_role,enabled,must_change_password FROM users WHERE username=?", (successor,)
        ).fetchone()
        if not src or not dst or not src["enabled"] or not dst["enabled"] or dst["must_change_password"]:
            raise ValueError(
                "Both accounts must be enabled and the successor must have completed password setup."
            )
        if src["platform_role"] != "admin":
            raise ValueError("The former account is not an active administrator.")
        db.execute("UPDATE users SET platform_role='admin' WHERE id=?", (dst["id"],))
        db.execute("UPDATE users SET platform_role='user' WHERE id=?", (src["id"],))
        for row in (src, dst):
            revoke_devices(db, row["id"])
            db.execute("DELETE FROM account_tickets WHERE issuer=? OR subject=?", (row["id"], row["id"]))
        repo.audit_event(db, None, "platform.demote", "success", src["id"])
        repo.audit_event(db, None, "platform.promote", "success", dst["id"])


def emergency_admin(repo, name):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("Emergency administrator creation requires an interactive terminal.")
    password = secrets.token_urlsafe(24)
    with repo.db(write=True) as db:
        if db.execute("SELECT 1 FROM users WHERE username=?", (name,)).fetchone():
            raise ValueError("Emergency recovery requires a new Web username.")
        row = repo.insert_user(db, name, hash_password(password), "admin", must_change_password=True)
        repo.audit_event(db, None, "platform.recover", "success", row["id"])
    print("Emergency administrator initial password (shown once):", password)
