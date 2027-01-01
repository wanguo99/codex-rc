use super::*;
use std::path::Path;

pub(super) async fn setup(dir: &Path) -> anyhow::Result<(App, User)> {
    use crate::{
        config::{Cli, Config},
        store::Store,
    };
    use clap::Parser;
    let cfg = Config::load(&Cli::try_parse_from([
        "rc",
        "--data-dir",
        dir.to_str().unwrap(),
    ])?)?;
    let (store, initial) = Store::prepare(&cfg, false, true).await?;
    let (owner, _) = initial.unwrap();
    let app = App::assemble(cfg, store)?;
    sqlx::query("UPDATE users SET must_change_password=0 WHERE id=?")
        .bind(&owner)
        .execute(&app.store.db)
        .await?;
    let user = login(&app, &owner).await?;
    Ok((app, user))
}

pub(super) async fn login(app: &App, owner: &str) -> anyhow::Result<User> {
    use axum::http::{HeaderMap, header::COOKIE};
    let token = crate::crypto::token();
    let device = id();
    let time = now();
    let mut tx = app.store.db.begin().await?;
    sqlx::query("INSERT INTO devices(id,user_id,created_at) VALUES(?,?,?)")
        .bind(&device)
        .bind(owner)
        .bind(time)
        .execute(&mut *tx)
        .await?;
    sqlx::query("INSERT INTO web_sessions VALUES(?,?,?,?,?)")
        .bind(app.store.keys.digest("session", &token))
        .bind(owner)
        .bind(&device)
        .bind(time)
        .bind(time + 300.)
        .execute(&mut *tx)
        .await?;
    tx.commit().await?;
    let mut headers = HeaderMap::new();
    headers.insert(
        COOKIE,
        format!("__Host-rc-login-{}={token}", app.cfg.port).parse()?,
    );
    let user = crate::auth::identity(app, &headers).await.unwrap().unwrap();
    user.recheck(app).await.unwrap();
    Ok(user)
}

pub(super) async fn close(app: &App) {
    app.writer.close().await;
    app.store.db.close().await;
    app.store.personal.close().await;
}
