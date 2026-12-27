"""Owner-only operations on an immutable, separately approved SSH destination."""

from fastapi import HTTPException, Request, Body
from uuid import UUID
from ..schemas import AcceptedResponse
from ..domain import Conflict
from .runtime import TargetConnections, ConnectionLimit
from .schemas import (
    GenerateKey,
    RegisterPublicKey,
    RenameTarget,
    TargetView,
    RotateBody,
    CandidateConnect,
    CandidateView,
    ConnectBody,
    DisconnectBody,
    RecoveryBody,
    ReconnectBody,
    ConnectionStatus,
    CredentialView,
    CredentialState,
    PasswordConnect,
    PrivateKeyConnect,
    SavedPasswordConnect,
)
from .vault import CredentialVault, VaultUnavailable, read_vault_key, vault_available


def install_connection_routes(app, connections: TargetConnections, require, directory):
    registry = connections.registry
    repo = registry.repo

    def vault():
        return CredentialVault(registry, read_vault_key(directory))

    @app.get("/api/v2/targets/{target_id}/credentials", response_model=CredentialState)
    async def credential(target_id: str, request: Request):
        identity = require(request)
        with repo.db() as db:
            registry.require_active(db, identity)
            registry.owned_ssh(db, identity, target_id)
            row = db.execute(
                "SELECT public_key,revision,kind FROM target_credentials WHERE target_id=?", (target_id,)
            ).fetchone()
            return {
                "active": CredentialVault.view(row) if row else None,
                "candidate": CredentialVault.pending_info(db, target_id),
                "savedPassword": CredentialVault.password_info(db, target_id),
                "canRememberPassword": vault_available(directory, registry.repo),
            }

    @app.delete("/api/v2/targets/{target_id}/saved-password", response_model=AcceptedResponse)
    async def forget_password(target_id: str, revision: UUID, request: Request):
        identity = require(request)
        with repo.db(write=True) as db:
            registry.require_active(db, identity)
            registry.owned_ssh(db, identity, target_id)
            if not db.execute(
                "DELETE FROM target_passwords WHERE target_id=? AND revision=?", (target_id, str(revision))
            ).rowcount:
                raise HTTPException(409, "已保存密码已变化，请刷新。")
        repo.audit(identity, "password.forget", "success", target_id)
        return {"accepted": True}

    @app.post("/api/v2/targets/{target_id}/credentials", response_model=CredentialView, status_code=201)
    async def generate_key(
        target_id: str,
        request: Request,
        body: GenerateKey | RegisterPublicKey = Body(default_factory=GenerateKey),
    ):
        identity = require(request)
        registry.resolve(identity, target_id)
        try:
            store = vault()
            if isinstance(body, RegisterPublicKey):
                try:
                    public = store.canonical_public(body.publicKey)
                except ValueError:
                    raise HTTPException(422, "请提供单个 Ed25519 公钥。") from None
                info = store.import_public(identity, target_id, 0, public)
            else:
                info = store.generate(identity, target_id, 0)
        except VaultUnavailable:
            raise HTTPException(503, "专用密钥库不可用，请检查 Codex RC 的 vault-key。") from None
        except ValueError:
            raise HTTPException(409, "此环境已有凭证，请刷新。") from None
        repo.audit(
            identity,
            "credential.register" if isinstance(body, RegisterPublicKey) else "credential.generate",
            "success",
            target_id,
        )
        return info

    @app.post("/api/v2/targets/{target_id}/credentials/rotate", response_model=CandidateView)
    async def prepare_rotation(target_id: str, body: RotateBody, request: Request):
        identity = require(request)
        registry.resolve(identity, target_id)
        try:
            info = vault().prepare_rotation(identity, target_id, body.expectedRevision)
        except VaultUnavailable:
            raise HTTPException(503, "专用密钥库不可用。") from None
        except ValueError:
            raise HTTPException(409, "凭证已变化，请刷新。") from None
        repo.audit(identity, "credential.prepare", "success", target_id)
        return info

    @app.delete(
        "/api/v2/targets/{target_id}/credentials/candidates/{candidate_id}", response_model=AcceptedResponse
    )
    async def cancel_rotation(target_id: str, candidate_id: str, request: Request):
        identity = require(request)
        with repo.db(write=True) as db:
            registry.require_active(db, identity)
            registry.owned_ssh(db, identity, target_id)
            if not db.execute(
                "DELETE FROM candidate_credentials WHERE target_id=? AND id=?", (target_id, candidate_id)
            ).rowcount:
                raise HTTPException(409, "候选密钥已变化，请刷新。")
        entry = connections.active.get(target_id)
        if entry and entry.candidate_id == candidate_id:
            await connections.stop(target_id)
        repo.audit(identity, "credential.cancel", "success", target_id)
        return {"accepted": True}

    @app.get("/api/v2/targets/{target_id}/status", response_model=ConnectionStatus)
    async def status(target_id: str, request: Request):
        return connections.status(require(request), target_id)

    @app.post("/api/v2/targets/{target_id}/connect", response_model=ConnectionStatus, status_code=202)
    async def connect(target_id: str, body: ConnectBody, request: Request):
        identity = require(request)
        registry.resolve(identity, target_id)
        operation = str(body.operationId)
        snapshot = connections.status(identity, target_id)
        if snapshot["operationId"] == operation:
            return snapshot
        revision = None
        password_save = None
        password_revision = None
        candidate_id = str(body.candidateId) if isinstance(body, CandidateConnect) else None
        if isinstance(body, (PasswordConnect, PrivateKeyConnect)):
            try:
                credential = await connections.supplied_credential(identity, body)
            except ConnectionLimit as exc:
                raise HTTPException(429, str(exc)) from None
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            if isinstance(body, PasswordConnect) and body.remember:
                try:
                    store = vault()
                    with repo.db() as db:
                        password_save = store.prepare_password(db, identity, target_id, credential.secret)
                except VaultUnavailable:
                    raise HTTPException(503, "加密凭据库不可用，无法记住 SSH 密码。") from None
        elif isinstance(body, SavedPasswordConnect):
            password_revision = str(body.revision)
            try:
                credential = vault().load_password(identity, target_id, password_revision)
            except VaultUnavailable:
                raise HTTPException(409, "已保存 SSH 密码不可用或已变化，请重新输入。") from None
        else:
            revision = body.revision
            try:
                credential = vault().load_for_connection(identity, target_id, revision, candidate_id)
            except VaultUnavailable:
                raise HTTPException(409, "专用密钥不可用或已变化，请刷新。") from None
        try:
            connections.start(
                identity,
                target_id,
                operation,
                credential,
                revision,
                candidate_id,
                password_save=password_save,
                password_revision=password_revision,
            )
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except ConnectionLimit as exc:
            raise HTTPException(429, str(exc)) from None
        return connections.status(identity, target_id)

    @app.post("/api/v2/targets/{target_id}/reconnect", response_model=ConnectionStatus, status_code=202)
    async def reconnect(target_id: str, body: ReconnectBody, request: Request):
        identity = require(request)
        operation = str(body.operationId)
        snapshot = connections.status(identity, target_id)
        if snapshot["operationId"] == operation or (
            snapshot["state"] in {"online", "connecting"} and snapshot["progress"] != "waiting"
        ):
            return snapshot
        try:
            connections.start_saved(identity, target_id, directory, operation, "explicit")
        except ConnectionLimit as exc:
            raise HTTPException(429, str(exc)) from None
        return connections.status(identity, target_id)

    @app.post("/api/v2/targets/{target_id}/recovery", response_model=ConnectionStatus)
    async def recovery_policy(target_id: str, body: RecoveryBody, request: Request):
        from .device_recovery import configure

        return await configure(connections, require(request), target_id, body)

    @app.post("/api/v2/targets/{target_id}/disconnect", response_model=ConnectionStatus)
    async def disconnect(
        target_id: str, request: Request, body: DisconnectBody = Body(default_factory=DisconnectBody)
    ):
        return await connections.disconnect(require(request), target_id, body.connectionEpoch)

    @app.patch("/api/v2/targets/{target_id}", response_model=TargetView)
    async def rename(target_id: str, body: RenameTarget, request: Request):
        identity = require(request)
        try:
            label = registry.label(body.label)
        except ValueError:
            raise HTTPException(422, "环境名称无效。") from None
        with repo.db(write=True) as db:
            registry.require_active(db, identity)
            registry.owned(db, identity, target_id)
            if not db.execute(
                "UPDATE targets SET label=?,config_revision=config_revision+1 WHERE id=? AND config_revision=?",
                (label, target_id, body.expectedRevision),
            ).rowcount:
                raise HTTPException(409, "环境名称已变化，请刷新后重试。")
        repo.audit(identity, "target.rename", "success", target_id)
        if current := connections.active.get(target_id):
            # Subsequent native notifications must use the new configuration
            # even if no browser has read this target since it was renamed.
            connections.thread_store.scope(current)
        return connections.target_views(identity, target_id)[0]

    @app.delete("/api/v2/targets/{target_id}", response_model=AcceptedResponse)
    async def remove(target_id: str, request: Request):
        identity = require(request)
        with repo.db(write=True) as db:
            registry.require_active(db, identity)
            binding = registry.owned(db, identity, target_id)
            db.execute("UPDATE approved_bindings SET enabled=0 WHERE id=?", (binding["id"],))
            db.execute("UPDATE targets SET status='disabled' WHERE id=?", (target_id,))
            db.execute("DELETE FROM target_credentials WHERE target_id=?", (target_id,))
            db.execute("DELETE FROM target_grants WHERE target_id=?", (target_id,))
            repo.audit_event(db, identity, "target.remove", "success", target_id)
        await connections.stop(target_id)
        return {"accepted": True}
