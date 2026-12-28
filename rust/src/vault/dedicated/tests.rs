use super::*;
use crate::{
    config::{Cli, Config},
    store::Store,
    trust::{Binding, Os, Pin},
};
use clap::Parser;

async fn fixture(app: &App, user: &User, port: u16) -> anyhow::Result<(String, String)> {
    let binding = Binding::approved(
        id(),
        ([127, 0, 0, 1], port).into(),
        Pin {
            os: Os::Linux,
            key: new_key().public_key().to_openssh()?,
        },
        "fixture".into(),
        Os::Linux.socket("fixture"),
    );
    let mut t = Target::new(user, binding, format!("test-{port}")).unwrap();
    let mut tx = app.store.db.begin().await?;
    t.prepare(&mut tx, user).await.unwrap();
    t.insert(&mut tx, user).await.unwrap();
    let key = create(app, &mut tx, &t, user).await.unwrap();
    tx.commit().await?;
    Ok((t.id, key["publicKey"].as_str().unwrap().to_owned()))
}

#[tokio::test]
async fn reopen_and_authenticate_only_the_current_binding_and_keypair() -> anyhow::Result<()> {
    let tmp = tempfile::tempdir()?;
    let dir = tmp.path().join("profile");
    let (app, user) = test_support::setup(&dir).await?;
    let (target, expected) = fixture(&app, &user, 31001).await?;
    let (other, _) = fixture(&app, &user, 31002).await?;
    test_support::close(&app).await;
    drop(app);

    let cfg = Config::load(&Cli::try_parse_from([
        "rc",
        "--data-dir",
        dir.to_str().unwrap(),
    ])?)?;
    let (store, initial) = Store::prepare(&cfg, false, false).await?;
    assert!(initial.is_none());
    let app = App::assemble(cfg, store)?;
    let mut tx = app.store.db.begin().await?;
    let t = targets::lookup(&mut tx, &user, &target).await.unwrap();
    let key = load(&app, &mut tx, &t, 1, None).await.unwrap();
    assert!(key.public_key().to_openssh()? == expected);
    assert_eq!(load(&app, &mut tx, &t, 2, None).await.err(), Some(CHANGED));

    for change in [
        "UPDATE vault_manifest SET pending=2",
        "UPDATE vault_manifest SET active=2",
        "UPDATE target_credentials SET key_version=2",
        "UPDATE target_credentials SET ciphertext=randomblob(length(ciphertext))",
    ] {
        sqlx::query("SAVEPOINT changed").execute(&mut *tx).await?;
        sqlx::query(change).execute(&mut *tx).await?;
        assert_eq!(load(&app, &mut tx, &t, 1, None).await.err(), Some(CHANGED));
        sqlx::query("ROLLBACK TO changed").execute(&mut *tx).await?;
        sqlx::query("RELEASE changed").execute(&mut *tx).await?;
    }
    // Copy the entire public and encrypted tuple without changing authorization.
    sqlx::query(
        "UPDATE target_credentials SET (public_key,nonce,ciphertext)=(
            SELECT public_key,nonce,ciphertext FROM target_credentials WHERE target_id=?)
            WHERE target_id=?",
    )
    .bind(&other)
    .bind(&target)
    .execute(&mut *tx)
    .await?;
    assert_eq!(load(&app, &mut tx, &t, 1, None).await.err(), Some(CHANGED));
    // Authentic ciphertext for this context must still match the named public key.
    let wrong = new_key().to_openssh(LineEnding::LF)?;
    let (nonce, wire) = app
        .store
        .keys
        .seal(aad(&t, 1, &expected).as_bytes(), wrong.as_bytes())?;
    sqlx::query(
        "UPDATE target_credentials SET public_key=?,nonce=?,ciphertext=? WHERE target_id=?",
    )
    .bind(&expected)
    .bind(nonce.to_vec())
    .bind(wire)
    .bind(&target)
    .execute(&mut *tx)
    .await?;
    assert_eq!(load(&app, &mut tx, &t, 1, None).await.err(), Some(CHANGED));
    tx.rollback().await?;

    let mut tx = app.store.db.begin().await?;
    let t = targets::lookup(&mut tx, &user, &target).await.unwrap();
    let candidate = id();
    let pair = new_key();
    let public = pair.public_key().to_openssh()?;
    let (nonce, wire) = app.store.keys.seal(
        aad(&t, 2, &public).as_bytes(),
        pair.to_openssh(LineEnding::LF)?.as_bytes(),
    )?;
    sqlx::query("INSERT INTO candidate_credentials(target_id,id,revision,public_key,nonce,ciphertext,key_version)
        VALUES(?,?,2,?,?,?,1)").bind(&target).bind(&candidate).bind(&public)
        .bind(nonce.to_vec()).bind(wire).execute(&mut *tx).await?;
    let read = load(&app, &mut tx, &t, 2, Some(&candidate)).await.unwrap();
    assert!(read.public_key().to_openssh()? == public);
    assert_eq!(
        load(&app, &mut tx, &t, 2, Some(&id())).await.err(),
        Some(CHANGED)
    );
    sqlx::query("UPDATE target_credentials SET revision=2")
        .execute(&mut *tx)
        .await?;
    assert_eq!(
        load(&app, &mut tx, &t, 2, Some(&candidate)).await.err(),
        Some(CHANGED)
    );
    tx.rollback().await?;
    test_support::close(&app).await;
    Ok(())
}
