"""Run the packaged Central service under the Windows desktop controller."""

from dataclasses import dataclass
from pathlib import Path

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes

from .__main__ import server_options
from .central.web import create_central_app
from .config_file import configuration_environment
from .portable import prepared_service, selected_profile


@dataclass(frozen=True)
class DesktopSettings:
    data_dir: Path
    port: int = 6202
    public_registration: bool = False

    def __post_init__(self):
        if not self.data_dir.is_absolute():
            raise ValueError("请选择状态目录的绝对路径。")
        if type(self.port) is not int or not 1024 <= self.port <= 65535:
            raise ValueError("HTTPS 端口须为 1024 到 65535 之间的整数。")
        if type(self.public_registration) is not bool:
            raise ValueError("自助注册设置无效。")

    @property
    def url(self):
        return f"https://127.0.0.1:{self.port}"


class DesktopServer(uvicorn.Server):
    def __init__(self, config, stop, ready):
        super().__init__(config)
        self.stop = stop
        self.ready = ready

    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started and not self.stop.is_set():
            self.ready()

    async def on_tick(self, counter):
        return self.stop.is_set() or await super().on_tick(counter)


def run_service(settings, stop, emit):
    overrides = {
        "CODEX_RC_PORT": str(settings.port),
        "CODEX_RC_LAN_HOST": "",
        "CODEX_RC_ORIGINS": f"{settings.url},https://localhost:{settings.port}",
        "CODEX_RC_PUBLIC_REGISTRATION": "1" if settings.public_registration else "0",
    }
    profile = selected_profile(None, settings.data_dir)
    with configuration_environment(profile, "central", data_dir=settings.data_dir, overrides=overrides):
        with prepared_service(
            interactive=True,
            initial_password=lambda password: emit("password", password),
        ) as (config, listeners):
            cert = x509.load_pem_x509_certificate(config.tls_cert.read_bytes())
            emit("certificate", cert.fingerprint(hashes.SHA256()).hex())
            app = create_central_app(config, require_bootstrap=True)
            server = DesktopServer(
                uvicorn.Config(app, **server_options(config), log_config=None),
                stop,
                lambda: emit("ready", settings.url),
            )
            server.run(sockets=listeners)
            if not server.started:
                raise RuntimeError("应用未能完成启动。")
