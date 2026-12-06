import argparse
import logging
import socket
import ssl
from pathlib import Path
from contextlib import ExitStack, contextmanager
from uuid import UUID

import uvicorn

from .instance import instance_locks
from .config import Config
from .config_file import configuration_environment
from .web import create_app
from .ssh_transport import private_web_listener, SameUserHTTPProtocol


@contextmanager
def tcp_listeners(hosts: tuple[str, ...], port: int, backlog: int):
    """Bind every requested address before starting a single app lifespan."""
    with ExitStack() as stack:
        listeners = []
        for host in hosts:
            listener = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                listener.bind((host, port))
                listener.listen(backlog)
            except OSError as exc:
                raise OSError(f"Cannot listen on {host}:{port}: {exc.strerror}") from exc
            listener.setblocking(False)
            listeners.append(listener)
        yield listeners


def main(argv=None):
    parser = argparse.ArgumentParser(prog="codex-rc")
    parser.add_argument(
        "--mode", choices=("local", "central", "combined"), help="Select the deployment explicitly."
    )
    parser.add_argument("-c", "--config", type=Path, help="Read startup settings from a TOML file.")
    parser.add_argument("--central-config", type=Path, help="Central TOML profile for combined deployment.")
    parser.add_argument(
        "--local-owner-user-id",
        type=UUID,
        help="Grant this Central user access to Local on a combined listener.",
    )
    parser.add_argument("--check", action="store_true", help="Validate settings and TLS without starting.")
    args = parser.parse_args(argv)
    try:
        if args.mode == "combined":
            from .combined import (
                load_profiles,
                create_combined_app,
                check_local_owner,
                check_local_reservation,
                CombinedProfile,
            )

            if args.config is None:
                raise ValueError("Combined deployment requires --config.")
            if args.central_config is None:
                if args.local_owner_user_id:
                    raise ValueError("Specify the Local owner in the combined profile.")
                profile = CombinedProfile.read(args.config)
            else:
                profile = CombinedProfile(args.config, args.central_config, args.local_owner_user_id)
            local, central = load_profiles(profile.local, profile.central)
            owner_id = str(profile.owner) if profile.owner else None
            if args.check:
                check_local_owner(central, owner_id)
                check_local_reservation(local, central, owner_id)
                check_tls(local, "combined")
            else:
                logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
                with instance_locks(local.session_db, central.database):
                    serve_https(
                        local,
                        lambda: create_combined_app(
                            local, central, local_owner_id=owner_id, operational_metrics=True
                        ),
                    )
        else:
            if args.central_config is not None:
                raise ValueError("--central-config requires --mode combined.")
            if args.local_owner_user_id is not None:
                raise ValueError("--local-owner-user-id requires --mode combined.")
            with configuration_environment(args.config, args.mode) as mode:
                serve(mode, check=args.check)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


def serve(mode, *, check=False):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if mode == "central":
        from .central.config import CentralConfig
        from .central.web import create_central_app

        config = CentralConfig.from_env()
    else:
        config = Config.from_env()
    if check:
        check_tls(config, mode)
        return
    databases = [config.database if mode == "central" else config.session_db]
    if mode == "central" and config.local_target and config.local_target.legacy_db:
        databases.append(config.local_target.legacy_db)
    with instance_locks(*databases):
        if mode == "central":
            serve_https(
                config, lambda: create_central_app(config, require_bootstrap=True, operational_metrics=True)
            )
        elif config.auth_mode == "ssh":
            if config.ssh_web_socket is None:
                raise ValueError("SSH-only mode requires a private Unix Web socket.")
            with private_web_listener(config.ssh_web_socket) as listener:
                app = create_app(config, ssh_listener=listener, operational_metrics=True)
                uvicorn.Server(uvicorn.Config(app, http=SameUserHTTPProtocol, **server_options(config))).run(
                    sockets=[listener.sock]
                )
        else:
            serve_https(config, lambda: create_app(config, operational_metrics=True))


def check_tls(config, mode):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(config.tls_cert, config.tls_key)
    print(f"Codex RC {mode} configuration is valid.")


def server_options(config):
    return dict(
        ssl_certfile=str(config.tls_cert),
        ssl_keyfile=str(config.tls_key),
        access_log=False,
        proxy_headers=False,
        ws_max_size=128 * 1024,
        limit_concurrency=128,
        backlog=128,
        timeout_graceful_shutdown=5,
        log_level="info",
    )


def serve_https(config, app_factory):
    options = server_options(config)
    hosts = (config.host, config.lan_host) if config.lan_host else (config.host,)
    # A legacy release may own the port without holding an instance lock.
    with tcp_listeners(hosts, config.port, options["backlog"]) as listeners:
        app = app_factory()
        for listener in listeners:
            logging.info("Codex RC HTTPS listening on %s:%d", *listener.getsockname())
        uvicorn.Server(uvicorn.Config(app, **options)).run(sockets=listeners)


if __name__ == "__main__":
    main()
