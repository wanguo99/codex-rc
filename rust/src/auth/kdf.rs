use super::{Api, App, BUSY, Fault, INTERNAL, StatusCode, Zeroizing, crypto};
use std::sync::Arc;
use tokio::sync::{OwnedSemaphorePermit, Semaphore};

/// The request owns its slot through issuance. A running blocking worker
/// holds a second reference so dropping the HTTP future cannot free it early.
pub(crate) struct Slot(Arc<OwnedSemaphorePermit>);

impl Slot {
    pub(crate) async fn acquire(slots: &Arc<Semaphore>) -> Api<Self> {
        let permit = slots.clone().acquire_owned().await.map_err(|_| BUSY)?;
        Ok(Self(Arc::new(permit)))
    }

    pub(super) async fn run<T: Send + 'static>(
        &self,
        operation: impl FnOnce() -> Api<T> + Send + 'static,
    ) -> Api<T> {
        let permit = self.0.clone();
        tokio::task::spawn_blocking(move || {
            let _permit = permit;
            operation()
        })
        .await
        .map_err(|_| INTERNAL)?
    }

    pub(crate) async fn verify(&self, encoded: String, password: Zeroizing<String>) -> Api<bool> {
        self.run(move || Ok(crypto::verify_password(&encoded, &password)))
            .await
    }

    pub(crate) async fn encode(&self, password: Zeroizing<String>) -> Api<String> {
        self.run(move || {
            crypto::hash_password(&password).map_err(|_| {
                Fault(
                    StatusCode::UNPROCESSABLE_ENTITY,
                    "INVALID_PASSWORD",
                    "密码需为 12–256 个字符。",
                )
            })
        })
        .await
    }
}

pub(crate) async fn verify(app: &App, encoded: String, secret: String) -> Api<bool> {
    let password = Zeroizing::new(secret);
    Slot::acquire(&app.kdf)
        .await?
        .verify(encoded, password)
        .await
}

pub(crate) async fn encode(app: &App, secret: String) -> Api<String> {
    let password = Zeroizing::new(secret);
    Slot::acquire(&app.kdf).await?.encode(password).await
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::{
        sync::oneshot,
        time::{Duration, timeout},
    };

    #[tokio::test]
    async fn cancellation_does_not_release_a_running_worker() {
        let slots = Arc::new(Semaphore::new(2));
        let issuing = Slot::acquire(&slots).await.unwrap();
        issuing.run(|| Ok(())).await.unwrap();
        let working = Slot::acquire(&slots).await.unwrap();
        let (started, ready) = oneshot::channel();
        let (finish, waiting) = oneshot::channel();
        let job = tokio::spawn(async move {
            working
                .run(move || {
                    started.send(()).unwrap();
                    waiting.blocking_recv().unwrap();
                    Ok(())
                })
                .await
        });
        ready.await.unwrap();
        job.abort();
        assert!(job.await.unwrap_err().is_cancelled());
        let queued = Slot::acquire(&slots);
        tokio::pin!(queued);
        assert!(futures_util::poll!(&mut queued).is_pending());
        finish.send(()).unwrap();
        let next = timeout(Duration::from_secs(2), queued)
            .await
            .unwrap()
            .unwrap();
        assert_eq!(slots.available_permits(), 0);
        drop((next, issuing));
        assert_eq!(slots.available_permits(), 2);
    }
}
