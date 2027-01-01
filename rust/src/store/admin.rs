//! Offline Web administrators. Never run service maintenance or open a listener.
use super::*;
use crate::{auth, config::Command};
use anyhow::{anyhow, bail};
use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD};
use std::io;

fn username(input: &str) -> Result<String> {
    auth::normalize(input).map_err(|_| anyhow!("Invalid Web username."))
}

fn random_password() -> Zeroizing<String> {
    Zeroizing::new(URL_SAFE_NO_PAD.encode(crypto::random::<24>()))
}

async fn prompt(label: &str, secret: bool) -> Result<Zeroizing<String>> {
    let interrupted = crate::shutdown()?;
    if secret {
        let mut out = io::stderr().lock();
        write!(out, "{label}")?;
        out.flush()?;
    } else {
        let mut out = io::stdout().lock();
        write!(out, "{label}")?;
        out.flush()?;
    }
    // A blocking stdin call must not prevent Ctrl-C from restoring the terminal.
    // This short-lived CLI exits immediately if the read is cancelled.
    let (send, receive) = tokio::sync::oneshot::channel();
    std::thread::Builder::new().spawn(move || {
        let mut value = Zeroizing::new(String::new());
        let read = io::stdin().read_line(&mut value);
        let _ = send.send(read.map(|_| value));
    })?;
    let mut value = tokio::select! {
        result = receive => result??,
        _ = interrupted => bail!("Administrator setup interrupted."),
    };
    if secret {
        writeln!(io::stderr().lock())?;
    }
    ensure!(value.ends_with('\n'), "Incomplete terminal input.");
    value.pop();
    if value.ends_with('\r') {
        value.pop();
    }
    Ok(value)
}

async fn manual_password() -> Result<Zeroizing<String>> {
    let _guard = platform::HiddenInput::enter()?;
    let mut first = prompt("Initial password [admin]: ", true).await?;
    let mut second = prompt("Confirm initial password [admin]: ", true).await?;
    for value in [&mut first, &mut second] {
        if value.is_empty() {
            value.push_str("admin");
        }
    }
    ensure!(first == second, "Passwords do not match.");
    Ok(first)
}

async fn initialize(config: &Config) -> Result<()> {
    let random = config.initial_password_policy == "random";
    ensure!(
        io::stdin().is_terminal(),
        "Administrator initialization requires an interactive terminal."
    );
    ensure!(
        !random || io::stdout().is_terminal(),
        "Random administrator credentials require interactive terminal output."
    );
    if config.generate_tls {
        ensure!(
            config.lan.is_none(),
            "LAN requires an explicit TLS certificate and key"
        );
    } else {
        crate::tls::load(config)?;
    }
    let dir = &config.dir;
    if !dir.try_exists()? {
        platform::create_dir(dir)?;
    }
    platform::check_private(dir, true)?;
    Setup::require_new(config)?;
    let _lock = platform::lock(dir)?;
    Setup::require_new(config)?;
    let entered = prompt("RC administrator username [admin]: ", false).await?;
    let name = username(if entered.trim().is_empty() {
        "admin"
    } else {
        &entered
    })?;
    let password = if random {
        random_password()
    } else {
        manual_password().await?
    };
    let hash = if random {
        crypto::hash_password(&password)?
    } else {
        crypto::initial_password_hash(&name, &password)?
    };
    // Only validated input can start a setup. The signed receipt commits the
    // complete user and workspace before the one-time display.
    let setup = Setup::begin(config)?;
    let (keys, stamp) = setup.materials(config)?;
    let (_, password) = setup
        .databases(dir, &keys, &stamp, Some((&name, password, hash)))
        .await?
        .context("Administrator already exists.")?;
    let db = pool(&dir.join(DB_FILE), false, true).await?;
    Store::verify_installed(&db, &keys).await?;
    setup.verify_owner(&db).await?;
    db.close().await;
    let mut out = io::stdout().lock();
    if random {
        writeln!(
            out,
            "Initial administrator password (shown once): {}",
            password.as_str()
        )?;
        out.flush()?;
    }
    setup.finish(dir, &keys)?;
    writeln!(
        out,
        "Administrator initialized. Configure trusted HTTPS, then start Codex RC with the same settings."
    )?;
    Ok(())
}

async fn audit(db: &mut SqliteConnection, action: &str, subject: &str) -> Result<()> {
    sqlx::query("INSERT INTO audit(action,object_id,outcome,created_at) VALUES(?,?,'success',?)")
        .bind(action)
        .bind(subject)
        .bind(now())
        .execute(db)
        .await?;
    Ok(())
}

async fn transfer(db: &mut SqliteConnection, from: &str, to: &str) -> Result<()> {
    let former = username(from)?;
    let next = username(to)?;
    ensure!(former != next, "Select two distinct Web accounts.");
    let active =
        "Both accounts must be enabled and the successor must have completed password setup.";
    let (src, role): (String, String) = sqlx::query_as(
        "SELECT id,platform_role FROM users WHERE username=? AND enabled=1 AND departed_at IS NULL",
    )
    .bind(former)
    .fetch_optional(&mut *db)
    .await?
    .context(active)?;
    let dst: String = sqlx::query_scalar(
        "SELECT id FROM users WHERE username=? AND enabled=1 AND departed_at IS NULL AND must_change_password=0"
    ).bind(next).fetch_optional(&mut *db).await?.context(active)?;
    ensure!(
        role == "admin",
        "The former account is not an active administrator."
    );
    // Promote first so the last-admin guard holds throughout the transaction.
    for (subject, role) in [(&dst, "admin"), (&src, "user")] {
        let change = sqlx::query("UPDATE users SET platform_role=? WHERE id=?")
            .bind(role)
            .bind(subject)
            .execute(&mut *db)
            .await?;
        ensure!(change.rows_affected() == 1, "Administrator unavailable.");
    }
    for subject in [&src, &dst] {
        auth::revoke(db, subject)
            .await
            .map_err(|_| anyhow!("Cannot revoke Web devices."))?;
        sqlx::query("DELETE FROM account_tickets WHERE issuer=? OR subject=?")
            .bind(subject)
            .bind(subject)
            .execute(&mut *db)
            .await?;
    }
    audit(db, "platform.demote", &src).await?;
    audit(db, "platform.promote", &dst).await
}

async fn recover(db: &mut SqliteConnection, new_user: &str) -> Result<Zeroizing<String>> {
    let name = username(new_user)?;
    ensure!(
        sqlx::query("SELECT 1 FROM users WHERE username=?")
            .bind(&name)
            .fetch_optional(&mut *db)
            .await?
            .is_none(),
        "Emergency recovery requires a new Web username."
    );
    let password = random_password();
    let hash = crypto::hash_password(&password)?;
    let user = insert_user(db, &name, &hash, "admin").await?;
    audit(db, "platform.recover", &user).await?;
    Ok(password)
}

pub(crate) async fn run(config: &Config, command: &Command) -> Result<()> {
    if matches!(command, Command::InitAdmin) {
        return initialize(config).await;
    }
    let recovery = matches!(command, Command::RecoverPlatformAdmin { .. });
    ensure!(
        !recovery || (io::stdin().is_terminal() && io::stdout().is_terminal()),
        "Emergency administrator creation requires an interactive terminal."
    );
    let dir = &config.dir;
    platform::check_private(dir, true)?;
    ensure!(
        installed(dir)?,
        "An installed Rust state directory is required."
    );
    let _lock = platform::lock(dir)?;
    ensure!(installed(dir)?, "Incomplete Rust state directory.");
    let keys = installed_keys(dir)?;
    let path = dir.join(DB_FILE);
    let inspected = pool(&path, false, true).await?;
    // Emergency recovery can repair a missing admin, but cannot bypass
    // isolation, schema, referential integrity or key checks.
    Store::verify_database(&inspected, &keys, !recovery).await?;
    inspected.close().await;
    let db = pool(&path, false, false).await?;
    let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
    Store::check_schema(&mut tx, SCHEMA).await?;
    let password = match command {
        Command::TransferPlatformAdmin { from_user, to_user } => {
            transfer(&mut tx, from_user, to_user).await?;
            None
        }
        Command::RecoverPlatformAdmin { new_user } => Some(recover(&mut tx, new_user).await?),
        _ => bail!("Expected an offline administrator command."),
    };
    tx.commit().await?;
    db.close().await;
    let mut out = io::stdout().lock();
    if let Some(password) = password {
        writeln!(
            out,
            "Emergency administrator initial password (shown once): {}",
            password.as_str()
        )?;
    } else {
        writeln!(
            out,
            "Platform role transferred. Both accounts must sign in again."
        )?;
    }
    out.flush()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::config::Cli;
    use clap::Parser;

    #[tokio::test]
    async fn interrupted_custom_admin_is_never_replaced_or_redisplayed() -> Result<()> {
        let root = tempfile::tempdir()?;
        let dir = root.path().join("custom");
        platform::create_dir(&dir)?;
        let cfg = Config::load(&Cli::try_parse_from([
            "rc",
            "--data-dir",
            dir.to_str().unwrap(),
        ])?)?;
        let setup = Setup::begin(&cfg)?;
        let (keys, stamp) = setup.materials(&cfg)?;
        let password = random_password();
        let hash = crypto::hash_password(&password)?;
        let (id, first) = setup
            .databases(&dir, &keys, &stamp, Some(("custom", password, hash)))
            .await?
            .context("no owner")?;
        // Simulate interruption between publishing the images and terminal output.
        assert!(Setup::require_new(&cfg).is_err());
        let (store, initial) = Store::prepare(&cfg, false, true).await?;
        assert!(initial.is_none());
        let encoded: String = sqlx::query_scalar("SELECT password_hash FROM users WHERE id=? AND username='custom' AND must_change_password=1")
            .bind(id).fetch_one(&store.db).await?;
        assert!(crypto::verify_password(&encoded, &first));
        Ok(())
    }
}
