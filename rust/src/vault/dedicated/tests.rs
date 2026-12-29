use super::*;
use crate::{
    config::{Cli, Config},
    store::Store,
    trust::{Binding, Os, Pin},
};
use clap::Parser;

// The restart fixtures exercise the Linux owner-approved loopback binding.
#[cfg(target_os = "linux")]
mod restart;

async fn fixture(app: &App, user: &User, port: u16) -> anyhow::Result<(String, String)> {
    registered(app, user, port, None).await
}

async fn registered(
    app: &App,
    user: &User,
    port: u16,
    public: Option<&str>,
) -> anyhow::Result<(String, String)> {
    let binding = Binding::approved(
        id(),
        ([127, 0, 0, 1], port).into(),
        Pin {
            os: Os::Linux,
            key: new_key().public_key().to_openssh()?,
        },
        "nobody".into(),
        Os::Linux.socket("nobody"),
    );
    let mut t = Target::new(user, binding, format!("test-{port}")).unwrap();
    let mut tx = app.store.db.begin().await?;
    t.prepare(&mut tx, user).await.unwrap();
    t.insert(&mut tx, user).await.unwrap();
    let key = create(app, &mut tx, &t, user, public).await.unwrap();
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
    // A freshly encrypted pair under the same id and version is not the
    // signer that actually authenticated the transport.
    let proof = Proof {
        op: id(),
        vault_version: app.store.vault_version,
        credential: Credential::Key(std::sync::Arc::new(read)),
        storage: Storage::Dedicated {
            revision: 2,
            candidate: Some(candidate.clone()),
        },
    };
    proof.check_candidate(&mut tx, &t).await.unwrap();
    let (replacement, nonce, wire) = sealed_pair(&app, &t, 2).unwrap();
    sqlx::query("UPDATE candidate_credentials SET public_key=?,nonce=?,ciphertext=? WHERE id=?")
        .bind(replacement)
        .bind(nonce)
        .bind(wire)
        .bind(&candidate)
        .execute(&mut *tx)
        .await?;
    assert_eq!(proof.check_candidate(&mut tx, &t).await, Err(STALE));
    assert_eq!(save(&app, &mut tx, &t, &proof).await, Err(STALE));
    let original = load(&app, &mut tx, &t, 1, None).await.unwrap();
    assert!(original.public_key().to_openssh()? == expected);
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

#[tokio::test]
async fn prepared_password_cannot_be_reused_on_another_binding_or_revision() -> anyhow::Result<()> {
    let tmp = tempfile::tempdir()?;
    let (app, user) = test_support::setup(&tmp.path().join("state")).await?;
    let (first, _) = fixture(&app, &user, 31001).await?;
    let (second, _) = fixture(&app, &user, 31002).await?;
    let target = targets::get(&app, &user, &first).await.unwrap();
    let other = targets::get(&app, &user, &second).await.unwrap();
    let proof = Input::Password {
        operation_id: uuid::Uuid::new_v4(),
        password: Zeroizing::new(crate::crypto::token()),
        remember: true,
    }
    .resolve(&app, &user, &target)
    .await
    .unwrap();
    let Storage::Remember(prepared) = &proof.storage else {
        panic!("expected a prepared password")
    };
    let mut tx = app.store.db.begin().await?;
    assert_eq!(
        save(&app, &mut tx, &other, &proof).await.err(),
        Some(CANNOT_SAVE)
    );
    assert_eq!(
        sqlx::query_scalar::<_, i64>("SELECT count(*) FROM target_passwords")
            .fetch_one(&mut *tx)
            .await?,
        0
    );
    save(&app, &mut tx, &target, &proof).await.unwrap();
    let stored: Vec<u8> =
        sqlx::query_scalar("SELECT ciphertext FROM target_passwords WHERE target_id=?")
            .bind(&first)
            .fetch_one(&mut *tx)
            .await?;
    assert!(stored == prepared.ciphertext);
    let changed = targets::lookup(&mut tx, &user, &first).await.unwrap();
    assert_eq!(
        save(&app, &mut tx, &changed, &proof).await.err(),
        Some(STALE)
    );
    tx.rollback().await?;
    test_support::close(&app).await;
    Ok(())
}
