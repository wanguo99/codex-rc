//! Public account actions have independent one-minute windows. Bucket
//! names contain keyed identities, never the submitted username or address.
use crate::{
    auth,
    crypto::Secrets,
    web::{Api, App, Limits},
};
use std::{net::IpAddr, time::Instant};

pub(super) enum Action<'a> {
    Registration,
    Recovery(&'a str),
}

impl Action<'_> {
    pub(super) fn take(&self, app: &App, source: IpAddr) -> Api<()> {
        self.take_at(&app.limits, &app.store.keys, source, Instant::now)
    }

    fn take_at(
        &self,
        limits: &Limits,
        keys: &Secrets,
        source: IpAddr,
        clock: impl FnOnce() -> Instant,
    ) -> Api<()> {
        let address = source.to_string();
        let result = match self {
            Self::Registration => limits.take_group_at(
                [
                    ("registration".into(), 20),
                    (keys.digest("register-source", &address), 5),
                ],
                60,
                clock,
            ),
            Self::Recovery(name) => limits.take_group_at(
                [
                    ("recovery".into(), 20),
                    (keys.digest("recovery-source", &address), 5),
                    (keys.digest("recovery-name", name), 5),
                ],
                60,
                clock,
            ),
        };
        result.map_err(|e| auth::rate_error(e, "请求次数过多，请稍后重试。"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    #[test]
    fn action_windows_keep_the_exact_minute_and_free_all_dimensions_after_it() {
        let limits = Limits::default();
        let keys = Secrets::new(&[1; 32], &[2; 32]).unwrap();
        let start = Instant::now();
        let edge = start + Duration::from_secs(60);
        let next = edge + Duration::from_nanos(1);
        for when in [start, next] {
            for i in 1..=4 {
                let source = IpAddr::from([127, 0, 0, i]);
                let owner = format!("synthetic-{i}");
                let recovery = Action::Recovery(&owner);
                for _ in 0..5 {
                    recovery.take_at(&limits, &keys, source, || when).unwrap();
                    Action::Registration
                        .take_at(&limits, &keys, source, || when)
                        .unwrap();
                }
                for action in [recovery, Action::Registration] {
                    assert_eq!(
                        action
                            .take_at(&limits, &keys, source, || when)
                            .unwrap_err()
                            .1,
                        "HTTP_429"
                    );
                }
            }
            for action in [Action::Recovery("another"), Action::Registration] {
                let source = IpAddr::from([127, 0, 0, 10]);
                assert_eq!(
                    action
                        .take_at(&limits, &keys, source, || when + Duration::from_secs(60))
                        .unwrap_err()
                        .1,
                    "HTTP_429"
                );
            }
        }
    }
}
