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
mod notifications;
mod operations;
mod platform;
mod preferences;
mod raster;
mod reads;
mod rpc;
mod runtime;
mod sessions;
mod ssh;
mod store;
mod stubs;
mod targets;
mod tls;
mod tokens;
mod trust;
mod update_notice;
mod updates;
mod vault;
mod web;

use anyhow::{Context, Result};
use clap::Parser;
use config::{Cli, Config};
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
            "os":std::env::consts::OS,"arch":std::env::consts::ARCH,"apiVersion":2,"coreSessionsOnly":true,
            "rustCommit":option_env!("CODEX_RC_RUST_COMMIT"),
            "webCommit":option_env!("CODEX_RC_WEB_COMMIT"),
            "buildProfile":option_env!("CODEX_RC_BUILD_PROFILE")})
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
    let mut cfg = Config::load(&args)?;
    if let Some(config::Command::InitVault) = args.command {
        anyhow::ensure!(!args.check, "init-vault does not support --check");
        store::Store::init_vault(&cfg).await?;
        println!("Codex RC credential vault initialized.");
        return Ok(());
    }
    if let Some(config::Command::ApproveTarget(form)) = args.command {
        anyhow::ensure!(!args.check, "approve-target does not support --check");
        println!("{}", form.run(&cfg).await?);
        return Ok(());
    }
    if let Some(config::Command::ActivateSocketOwners {
        inventory,
        known_hosts,
    }) = args.command
    {
        anyhow::ensure!(
            !args.check,
            "activate-socket-owners does not support --check"
        );
        targets::activate(&cfg, &inventory, &known_hosts).await?;
        println!("Socket ownership policy activated.");
        return Ok(());
    }
    if let Some(config::Command::CheckSocketOwners {
        inventory,
        known_hosts,
    }) = args.command
    {
        anyhow::ensure!(!args.check, "Specify only the socket ownership command");
        return targets::check_socket_owners(&cfg, inventory.as_deref(), known_hosts.as_deref())
            .await;
    }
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
    trust::validate(&mut cfg)?;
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
    cfg.learned = trust::Learned::load(&cfg)?;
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
    runtime::run(app, listeners, tls).await
}
