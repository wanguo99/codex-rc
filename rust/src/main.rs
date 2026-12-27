//! Headless Codex RC for isolated, cross-platform testing.
mod accounts;
mod audit;
mod auth;
mod catalog;
mod config;
mod connections;
mod crypto;
mod directories;
mod events;
mod interaction;
mod listener;
mod operations;
mod platform;
mod preferences;
mod reads;
mod rpc;
mod sessions;
mod ssh;
mod store;
mod stubs;
mod targets;
mod tls;
mod tokens;
mod trust;
mod vault;
mod web;

use anyhow::{Context, Result};
use axum_server::{Control, Handle};
use clap::Parser;
use config::{Cli, Config};
use std::{net::SocketAddr, time::Duration};
use tokio::task::JoinSet;
use web::App;

async fn shutdown() -> std::io::Result<()> {
    #[cfg(unix)]
    {
        use tokio::signal::unix::{SignalKind, signal};
        let mut term = signal(SignalKind::terminate())?;
        tokio::select! { r=tokio::signal::ctrl_c()=>r,_=term.recv()=>Ok(()) }
    }
    #[cfg(not(unix))]
    tokio::signal::ctrl_c().await
}

#[tokio::main(worker_threads = 4)]
async fn main() -> Result<()> {
    let args = Cli::parse();
    if args.list_stubs {
        println!("{}", stubs::inventory());
        return Ok(());
    }
    if args.package_info {
        println!(
            "{}",
            serde_json::json!({"version":env!("CARGO_PKG_VERSION"),"schemaVersion":store::SCHEMA,
            "os":std::env::consts::OS,"arch":std::env::consts::ARCH,"apiVersion":2,"coreSessionsOnly":true})
        );
        return Ok(());
    }
    platform::require_user()?;
    if let Some(config::Command::ExportAudit(export)) = args.command {
        anyhow::ensure!(
            !args.check && args.config.is_none() && args.data_dir.is_none(),
            "Specify only --database and audit page options for export-audit"
        );
        return export.run().await;
    }
    let cfg = Config::load(&args)?;
    if let Some(command) = args.admin_command() {
        anyhow::ensure!(
            !args.check,
            "Offline administrator commands do not support --check"
        );
        return store::admin::run(&cfg, command).await;
    }
    if let Some(config::Command::RevokeTarget { approval_id }) = args.command {
        anyhow::ensure!(
            !args.check && (args.config.is_some() || args.data_dir.is_some()),
            "Specify --data-dir or -c for offline revocation"
        );
        store::Store::revoke_target(&cfg, approval_id).await?;
        println!("Binding revoked.");
        return Ok(());
    }
    trust::validate(&cfg)?;
    if cfg.generate_tls {
        anyhow::ensure!(
            cfg.lan.is_none(),
            "LAN requires an explicit TLS certificate and key"
        );
    } else {
        // Invalid custom material must fail before binding or creating state.
        tls::load(&cfg)?;
    }
    let check = args.check || args.command.is_some();
    let listeners = if check {
        Vec::new()
    } else {
        listener::bind_all(cfg.lan, cfg.port).with_context(|| {
            format!(
                "Cannot bind HTTPS port {}. Check address or port conflict.",
                cfg.port
            )
        })?
    };
    let store = store::Store::open(&cfg, check).await?;
    let (tls, fingerprint) = tls::load(&cfg)?;
    println!("HTTPS certificate SHA-256: {fingerprint}");
    if check {
        println!(
            "Codex RC configuration, TLS and private schema {} are valid.",
            store::SCHEMA
        );
        if args.command.is_some() {
            let n: i64 =
                sqlx::query_scalar("SELECT count(*) FROM targets WHERE status!='disabled'")
                    .fetch_one(&store.db)
                    .await?;
            println!(
                "Server OS: {}. Configured targets: {n}. SSH connections were not opened.",
                std::env::consts::OS
            );
        }
        return Ok(());
    }
    let app = App::assemble(cfg, store)?;
    let stop = app.stop.clone();
    connections::restart(&app)
        .await
        .map_err(|_| anyhow::anyhow!("Cannot read recovery policy"))?;
    let control = Control::new();
    let mut servers = JoinSet::new();
    let router = web::routes(app.clone());
    let acceptor =
        axum_server::tls_rustls::RustlsAcceptor::new(tls).acceptor(listener::Capacity::new());
    for listener in listeners {
        let addr = listener.local_addr()?;
        let handle = Handle::with_control(control.clone());
        let server = axum_server::from_tcp(listener)?
            .acceptor(acceptor.clone())
            .handle(handle);
        let service = router
            .clone()
            .layer(axum::Extension(auth::BootstrapListener::for_address(
                addr.ip(),
                app.cfg.lan,
                &app.cfg.origins,
            )))
            .into_make_service_with_connect_info::<SocketAddr>();
        servers.spawn(async move { server.serve(service).await });
        println!("Codex RC is available at https://{addr}/login");
    }
    let status = tokio::select! {
        r=shutdown()=>r,
        result=servers.join_next()=>result.context("No active listeners")??,
    };
    stop.cancel();
    control.graceful_shutdown(Some(Duration::from_secs(5)));
    app.writer.close().await;
    while let Some(r) = servers.join_next().await {
        r??;
    }
    status?;
    Ok(())
}
