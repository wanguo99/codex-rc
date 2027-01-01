//! Headless Codex RC for isolated, cross-platform testing.
mod accounts;
mod audit;
mod auth;
mod catalog;
mod config;
mod connections;
mod crypto;
mod directories;
mod doctor;
mod events;
mod http_wire;
mod interaction;
mod listener;
mod monitor;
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

// Register synchronously: the first stop can arrive between advertising
// availability and the first poll of the shutdown future.
fn shutdown() -> std::io::Result<impl Future<Output = ()>> {
    #[cfg(unix)]
    {
        use tokio::signal::unix::{SignalKind, signal};
        let mut interrupt = signal(SignalKind::interrupt())?;
        let mut term = signal(SignalKind::terminate())?;
        Ok(async move {
            tokio::select! {
                _ = interrupt.recv() => (),
                _ = term.recv() => (),
            }
        })
    }
    #[cfg(windows)]
    {
        let mut interrupt = tokio::signal::windows::ctrl_c()?;
        Ok(async move {
            interrupt.recv().await;
        })
    }
}

#[tokio::main(worker_threads = 4)]
async fn main() -> Result<std::process::ExitCode> {
    use std::process::ExitCode;
    let argv: Vec<_> = std::env::args_os().collect();
    if argv.get(1).is_some_and(|arg| arg == "reconcile-restore") {
        let request = config::Reconcile::parse_from(argv.into_iter().skip(1));
        platform::require_user()?;
        let result = store::reconciliation::apply::run(
            &request.data_dir,
            &request.restore_dir,
            request.apply,
        )
        .await?;
        println!("{result}");
        return Ok(
            if result["conflicts"].as_array().is_some_and(Vec::is_empty) {
                ExitCode::SUCCESS
            } else {
                ExitCode::FAILURE
            },
        );
    }
    run(argv).await?;
    Ok(ExitCode::SUCCESS)
}

async fn run(mut argv: Vec<std::ffi::OsString>) -> Result<()> {
    if argv.get(1).is_some_and(|arg| arg == "import-python") {
        let request = config::Import::parse_from(argv.into_iter().skip(1));
        platform::require_user()?;
        let result = store::upgrade::import_python(&request.data_dir, &request.restore_dir).await?;
        println!("{result}");
        return Ok(());
    }
    if argv.get(1).is_some_and(|arg| arg == "prepare-upgrade") {
        let request = config::Upgrade::parse_from(argv.into_iter().skip(1));
        platform::require_user()?;
        let result = store::upgrade::prepare(&request.data_dir, &request.restore_dir).await?;
        println!("{result}");
        return Ok(());
    }
    if argv
        .get(1)
        .is_some_and(|arg| arg == "--install-github-update")
    {
        argv[1] = "install-updater".into();
    }
    let args = Cli::parse_from(argv);
    if args.list_stubs {
        println!("{}", stubs::inventory());
        return Ok(());
    }
    if let Some(destination) = &args.export_public_assets {
        anyhow::ensure!(
            args.command.is_none(),
            "Asset export takes no other commands"
        );
        let dest = config::resolve(&std::env::current_dir()?, destination.clone())?;
        web::export_assets(&dest).await?;
        return Ok(());
    }
    if args.package_info {
        anyhow::ensure!(
            args.command.is_none(),
            "--package-info takes no service or maintenance options"
        );
        println!("{}", web::package_info().await?);
        return Ok(());
    }
    platform::require_user()?;
    if args.probe_service {
        anyhow::ensure!(
            args.command.is_none(),
            "--probe-service is a standalone operation"
        );
        let config = Config::load(&args)?;
        let mut status = web::probe_service(&config).await?;
        if option_env!("CODEX_RC_BUILD_PROFILE").is_some()
            && let Some(report) =
                updates::journal::report(&config.dir, &web::package_info().await?).await
        {
            eprintln!("RC_SWITCH_LOG {report}");
            status["switchLog"] = report;
        }
        println!("{status}");
        return Ok(());
    }
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    if let Some(config::Command::VerifyUpdate(request)) = args.command {
        anyhow::ensure!(
            args.data_dir.is_none() && args.config.is_none() && !args.check,
            "Specify only the installed root and optional GitHub inbox"
        );
        println!("{}", request.run().await?);
        return Ok(());
    }
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    if let Some(config::Command::PublishLocal(request)) = args.command {
        anyhow::ensure!(
            args.data_dir.is_none() && args.config.is_none() && !args.check,
            "The publisher uses only the installed root"
        );
        println!("{}", request.run().await?);
        return Ok(());
    }
    if let Some(config::Command::UpdateWorker { root }) = &args.command {
        anyhow::ensure!(
            args.data_dir.is_none() && args.config.is_none() && !args.check,
            "Specify only the installed update root"
        );
        println!("{}", updates::worker::run(root).await?);
        return Ok(());
    }
    if let Some(config::Command::InstallUpdater(form)) = args.command {
        anyhow::ensure!(
            args.data_dir.is_none() && args.config.is_none() && !args.check,
            "Specify only update installation options"
        );
        println!("{}", form.run().await?);
        return Ok(());
    }
    if let Some(
        command @ (config::Command::StageRestore(_)
        | config::Command::InspectRestore { .. }
        | config::Command::RotateVault(_)
        | config::Command::Backup { .. }
        | config::Command::VerifyBackup { .. }
        | config::Command::RotateWebSessions { .. }),
    ) = args.command
    {
        anyhow::ensure!(
            !args.check && args.config.is_none() && args.data_dir.is_none(),
            "Only explicit offline paths are allowed"
        );
        let base = std::env::current_dir()?;
        let result = match command {
            config::Command::StageRestore(form) => form.run().await?,
            config::Command::InspectRestore { restore_dir } => {
                store::restore::inspect(&restore_dir).await?
            }
            config::Command::RotateVault(form) => form.run().await?,
            config::Command::Backup { dry_run: true, .. } => {
                println!("Would create an encrypted private backup. No changes made.");
                return Ok(());
            }
            config::Command::Backup {
                database,
                dry_run: false,
            } => {
                let path = database.context("Missing --database")?;
                let dir = store::snapshot::create(&config::resolve(&base, path)?).await?;
                serde_json::json!({"backup":dir.file_name().and_then(|s|s.to_str()), "restoreVerified":true})
            }
            config::Command::VerifyBackup {
                backup_dir,
                recovery_key,
            } => {
                let dir = config::resolve(&base, backup_dir)?;
                let key = if let Some(path) = recovery_key {
                    config::resolve(&base, path)?
                } else {
                    let parent = dir
                        .parent()
                        .filter(|p| p.file_name().and_then(|s| s.to_str()) == Some("backups"))
                        .and_then(|p| p.parent())
                        .ok_or_else(|| anyhow::anyhow!("Explicit recovery key required"))?;
                    parent.join("backup-key")
                };
                store::snapshot::verify(&dir, &key).await?
            }
            config::Command::RotateWebSessions {
                database,
                from_version,
            } => {
                store::web_rotation::rotate(&config::resolve(&base, database)?, from_version)
                    .await?
            }
            _ => unreachable!(),
        };
        println!("{result}");
        return Ok(());
    }
    if let Some(config::Command::ExportAudit(export)) = args.command {
        anyhow::ensure!(
            !args.check && args.config.is_none() && args.data_dir.is_none(),
            "Specify only --database and audit page options for export-audit"
        );
        return export.run().await;
    }
    if let Some(config::Command::KeyStatus { database }) = args.command {
        anyhow::ensure!(
            !args.check && args.config.is_none() && args.data_dir.is_none(),
            "Specify only --database for key-status"
        );
        let path = config::resolve(&std::env::current_dir()?, database)?;
        println!("{}", store::key_status::read(&path).await?);
        return Ok(());
    }
    if let Some(config::Command::BackupKeys(form)) = args.command {
        anyhow::ensure!(
            !args.check && args.config.is_none(),
            "Specify only backup-key options"
        );
        return form.run(args.data_dir.as_deref()).await;
    }
    if matches!(args.command, Some(config::Command::Doctor)) {
        return doctor::run(&args).await;
    }
    if let Some(config::Command::Monitor(options)) = &args.command {
        anyhow::ensure!(!args.check, "monitor does not support --check");
        match Config::load(&args) {
            Ok(cfg) if monitor::report::run(&cfg, options.clone()).await? => return Ok(()),
            Ok(_) => (),
            Err(_) => println!(
                "{}",
                serde_json::json!({"alerts":["configuration_unavailable"]})
            ),
        }
        std::process::exit(1);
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
    anyhow::ensure!(args.command.is_none(), "Unhandled offline command");
    let check = args.check;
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
        return Ok(());
    }
    let app = App::assemble(cfg, store)?;
    runtime::run(app, listeners, tls).await?;
    println!("Application shutdown complete.");
    Ok(())
}
