//! The listener grace period belongs to active requests. Keep their transports
//! and journal alive until the last response, then stop producers before sinks.
use crate::{
    auth, connections, listener,
    web::{self, App},
};
use anyhow::{Context, Result, anyhow};
use axum_server::{
    Control, Handle,
    tls_rustls::{RustlsAcceptor, RustlsConfig},
};
use futures_util::FutureExt;
use std::{
    net::{SocketAddr, TcpListener},
    panic::AssertUnwindSafe,
    time::Duration,
};
use tokio::{
    task::JoinSet,
    time::{Instant, timeout_at},
};
use tokio_util::task::TaskTracker;

const GRACE: Duration = Duration::from_secs(5);
const CLEANUP: Duration = Duration::from_secs(1);

#[derive(Default)]
pub(crate) struct Tasks {
    // HTTP can go away while a COMMIT or an admitted operation is in flight.
    observers: TaskTracker,
    pub(crate) requests: TaskTracker,
    pub(crate) settlements: TaskTracker,
    pub(crate) plans: TaskTracker,
    pub(crate) connections: TaskTracker,
}

pub(crate) async fn run(app: App, listeners: Vec<TcpListener>, tls: RustlsConfig) -> Result<()> {
    let control = Control::new();
    let mut servers = JoinSet::new();
    let serving = serve(&app, listeners, tls, &control, &mut servers);
    let status = AssertUnwindSafe(serving)
        .catch_unwind()
        .await
        .unwrap_or_else(|_| Err(anyhow!("Service interrupted")));
    if status.is_ok()
        && AssertUnwindSafe(app.update.announce())
            .catch_unwind()
            .await
            .is_err()
    {
        eprintln!("Update notification failed, proceeding with shutdown");
    }
    let cleanup = close(&app, &control, &mut servers).await;
    status.and(cleanup)
}

type Servers = JoinSet<std::io::Result<()>>;

async fn serve(
    app: &App,
    listeners: Vec<TcpListener>,
    tls: RustlsConfig,
    control: &Control,
    servers: &mut Servers,
) -> Result<()> {
    crate::operations::Journal::start(app);
    crate::notifications::start(app);
    crate::operations::management::start_cleanup(app);
    connections::restart(app)
        .await
        .map_err(|_| anyhow!("Cannot read recovery policy"))?;
    app.tasks
        .observers
        .spawn(crate::monitor::observe(app.clone()));
    app.tasks
        .observers
        .spawn(crate::updates::notices::Notices::maintain(app.clone()));
    let router = web::routes(app.clone());
    let acceptor = RustlsAcceptor::new(tls).acceptor(listener::Capacity::new());
    let shutdown = crate::shutdown().context("Cannot register shutdown signals")?;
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
    tokio::select! {
        _ = shutdown => Ok(()),
        result = servers.join_next() => {
            let listener = result.context("No active listeners")?;
            listener??;
            Err(anyhow!("HTTPS listener stopped unexpectedly"))
        }
    }
}

async fn drain(tracker: &TaskTracker) {
    tracker.close();
    tracker.wait().await;
}

async fn close(app: &App, control: &Control, servers: &mut Servers) -> Result<()> {
    control.graceful_shutdown(Some(GRACE));
    app.draining.cancel();
    let until = Instant::now() + GRACE;
    let listeners = async {
        let mut ok = true;
        while let Some(result) = servers.join_next().await {
            ok &= matches!(result, Ok(Ok(())));
        }
        ok
    };
    let drained = timeout_at(until, async {
        let (ok, ()) = tokio::join!(listeners, drain(&app.workbenches));
        drain(&app.tasks.requests).await;
        ok
    })
    .await;
    if drained.is_err() {
        control.shutdown();
        servers.abort_all();
        eprintln!("HTTPS shutdown grace period elapsed");
    }

    // After the grace period a pending native write is ambiguous. Closing
    // only RC's side of the connection releases its waiter for settlement.
    app.stop.cancel();
    let observations = timeout_at(Instant::now() + CLEANUP, drain(&app.tasks.observers)).await;
    let closed = app.hub.close();
    let workers = timeout_at(Instant::now() + CLEANUP, async {
        tokio::join!(drain(&app.tasks.connections), drain(&app.tasks.requests));
        drain(&app.tasks.settlements).await;
    })
    .await;
    let plans = timeout_at(
        Instant::now() + Duration::from_secs(3),
        drain(&app.tasks.plans),
    )
    .await;
    let persisted = app.cleanup.flush(&app.store.personal).await;
    let receipts = app.journal.drain(app).await;
    app.writer.close().await;
    let pools = timeout_at(Instant::now() + CLEANUP, async {
        tokio::join!(app.store.personal.close(), app.store.db.close());
    })
    .await;
    anyhow::ensure!(closed, "Unable to finish connection cleanup");
    anyhow::ensure!(!matches!(drained, Ok(false)), "HTTPS shutdown failed");
    persisted.map_err(|_| anyhow!("Unable to journal preference cleanup"))?;
    observations.context("Metrics publisher did not finish")?;
    workers.context("Service workers did not finish")?;
    plans.context("Plan history writer did not finish")?;
    receipts.map_err(|_| anyhow!("Unable to settle pending operations"))?;
    pools.context("Database shutdown timed out")?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        config::{Cli, Config},
        store::Store,
    };
    use clap::Parser;

    #[cfg(unix)]
    #[tokio::test]
    async fn shutdown_catches_a_signal_before_the_first_poll() -> Result<()> {
        // Use a fresh process for each signal. Tokio registrations are process-wide
        // and a previous test's handler could otherwise mask a late subscription.
        const CHILD: &str = "RC_TEST_SHUTDOWN_BEFORE_POLL";
        if let Ok(name) = std::env::var(CHILD) {
            let signal = match name.as_str() {
                "INT" => libc::SIGINT,
                "TERM" => libc::SIGTERM,
                _ => unreachable!(),
            };
            let waiting = crate::shutdown()?;
            // SAFETY: raise targets only the calling test child with a valid signal.
            assert_eq!(unsafe { libc::raise(signal) }, 0);
            tokio::time::timeout(Duration::from_secs(3), waiting).await?;
            println!("received {name}");
            return Ok(());
        }
        for name in ["INT", "TERM"] {
            let output = std::process::Command::new(std::env::current_exe()?)
                .args([
                    "--exact",
                    "runtime::tests::shutdown_catches_a_signal_before_the_first_poll",
                    "--nocapture",
                ])
                .env(CHILD, name)
                .output()?;
            assert!(
                output.status.success()
                    && String::from_utf8_lossy(&output.stdout)
                        .contains(&format!("received {name}")),
                "{name} before first poll: {}",
                output.status
            );
        }
        Ok(())
    }

    async fn fixture() -> Result<(tempfile::TempDir, App)> {
        let tmp = tempfile::tempdir()?;
        let dir = tmp.path().join("state");
        let cfg = Config::load(&Cli::try_parse_from([
            "rc",
            "--data-dir",
            dir.to_str().unwrap(),
        ])?)?;
        let (store, _) = Store::prepare(&cfg, false, true).await?;
        Ok((tmp, App::assemble(cfg, store)?))
    }

    async fn assert_closed(app: &App) {
        assert!(app.draining.is_cancelled() && app.stop.is_cancelled());
        for tasks in [
            &app.workbenches,
            &app.tasks.observers,
            &app.tasks.requests,
            &app.tasks.connections,
            &app.tasks.settlements,
            &app.tasks.plans,
        ] {
            assert!(tasks.is_closed() && tasks.is_empty());
        }
        assert!(app.store.personal.is_closed() && app.store.db.is_closed());
        assert!(
            app.writer
                .run(|_| Box::pin(async { Ok(()) }))
                .await
                .is_err()
        );
    }

    #[tokio::test]
    async fn failed_startup_stops_workers_and_releases_bound_addresses() -> Result<()> {
        let (_tmp, app) = fixture().await?;
        let (tls, _) = crate::tls::load(&app.cfg)?;
        sqlx::query("ALTER TABLE target_recovery RENAME TO unavailable")
            .execute(&app.store.db)
            .await?;
        let _ports = listener::TEST_PORTS.lock().await;
        let listeners = listener::bind_all(None, 0)?;
        let address = listeners[0].local_addr()?;
        let waiter = app
            .tasks
            .connections
            .spawn(app.stop.clone().cancelled_owned());
        let error = run(app.clone(), listeners, tls).await.unwrap_err();
        assert!(error.to_string().contains("recovery policy"));
        waiter.await?;
        assert_closed(&app).await;
        assert!(!app.cfg.dir.join("operational-central.json").exists());
        let _new = listener::bind_all(None, address.port())?;
        Ok(())
    }

    #[tokio::test]
    async fn failed_connection_cleanup_still_settles_the_last_receipt_and_closes_storage()
    -> Result<()> {
        use sqlx::Connection;
        let (_tmp, app) = fixture().await?;
        let options = app
            .store
            .db
            .connect_options()
            .as_ref()
            .clone()
            .read_only(true);
        sqlx::query(
            "INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
             SELECT 'isolated',id,'isolated','ssh','unconfigured',1 FROM workspaces LIMIT 1",
        )
        .execute(&app.store.db)
        .await?;
        let running = app.clone();
        let last = app.tasks.connections.spawn(async move {
            // Only a final drain after the last producer exits can settle this.
            running.stop.cancelled().await;
            sqlx::query(
                "INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,
                    thread_id,action,fingerprint,state,created_at,updated_at,origin_epoch,executor_id)
                 SELECT t.id,w.id,w.owner_id,'last','thread','interaction','synthetic',
                    'submitting',1,1,'epoch','executor'
                 FROM targets t JOIN workspaces w ON w.id=t.workspace_id WHERE t.id='isolated'",
            )
            .execute(&running.store.db)
            .await
        });
        app.tasks
            .observers
            .spawn(crate::monitor::observe(app.clone()));
        let path = app.cfg.dir.join("operational-central.json");
        tokio::time::timeout(Duration::from_secs(2), async {
            while !path.exists() {
                tokio::task::yield_now().await;
            }
        })
        .await?;
        app.hub.poison_owner_registry();
        let err = close(&app, &Control::new(), &mut Servers::new())
            .await
            .unwrap_err();
        assert_eq!(err.to_string(), "Unable to finish connection cleanup");
        assert_eq!(last.await??.rows_affected(), 1);
        assert_closed(&app).await;
        let mut db = sqlx::SqliteConnection::connect_with(&options).await?;
        let rows: Vec<String> =
            sqlx::query_scalar("SELECT state FROM central_operations WHERE operation_id='last'")
                .fetch_all(&mut db)
                .await?;
        assert_eq!(rows, ["unknown"]);
        db.close().await?;
        Ok(())
    }

    #[tokio::test]
    async fn listener_failure_does_not_skip_in_flight_work_or_journal_cleanup() -> Result<()> {
        let (_tmp, app) = fixture().await?;
        let mut servers = Servers::new();
        servers.spawn(async { Err(std::io::Error::other("synthetic listener")) });
        let observer = app.clone();
        app.tasks.observers.spawn(async move {
            observer.draining.cancelled().await;
            assert!(!observer.store.db.is_closed());
        });
        let ongoing = app.clone();
        let response = app.tasks.requests.spawn(async move {
            ongoing.draining.cancelled().await;
            assert!(!ongoing.stop.is_cancelled());
            assert!(!ongoing.store.db.is_closed());
            ongoing
                .writer
                .run(|_| Box::pin(async { Ok(()) }))
                .await
                .unwrap();
        });
        let settling = app.clone();
        let (send, mut settlement) = tokio::sync::oneshot::channel();
        let last = app.tasks.connections.spawn(async move {
            settling.stop.cancelled().await;
            let writer = settling.writer.clone();
            settling.tasks.settlements.spawn(async move {
                let result = writer.run(|_| Box::pin(async { Ok(()) })).await;
                send.send(result).unwrap();
            });
        });
        let err = close(&app, &Control::new(), &mut servers)
            .await
            .unwrap_err();
        assert!(err.to_string().contains("HTTPS shutdown failed"));
        response.await?;
        last.await?;
        settlement.try_recv()?.unwrap();
        assert_closed(&app).await;
        Ok(())
    }
}
