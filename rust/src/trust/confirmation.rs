//! Pending first-use proof belongs to the originating Web device, owner,
//! workspace, numeric endpoint and exact account spelling.
use super::*;
const EXPIRED: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "SSH 主机确认已失效，请重新验证。",
);
const CHANGED: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "SSH 主机指纹已变化，请核对设备上的指纹。",
);
const CONFIGURED: Fault = Fault(
    StatusCode::FORBIDDEN,
    "HTTP_403",
    "该地址已有独立的 SSH 主机信任配置，请核对配置。",
);
const FAILED: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "HTTP_503",
    "无法保存 SSH 主机指纹，请联系部署者。",
);

#[derive(Clone, PartialEq, Eq)]
pub(super) struct Scope {
    owner: String,
    workspace: String,
    device: String,
    endpoint: SocketAddr,
    login: String,
}

impl Scope {
    pub(super) fn new(user: &User, endpoint: SocketAddr, login: &str) -> Self {
        Self {
            owner: user.id.clone(),
            workspace: user.workspace.clone(),
            device: user.device.clone(),
            endpoint,
            login: login.into(),
        }
    }
}

pub(super) struct Challenge {
    scope: Scope,
    key: String,
    platform: Option<Os>,
    until: Instant,
}

impl Trust {
    pub(super) fn issue(
        &self,
        scope: Scope,
        pin: Pin,
        linux_only: bool,
        detected: Option<Os>,
        now: Instant,
    ) -> Api {
        let code = id();
        let fingerprint = pin.fingerprint()?;
        let platform = if linux_only {
            Some(Os::Linux)
        } else {
            detected
        };
        let mut pending = self.pending.lock().map_err(|_| INTERNAL)?;
        pending.retain(|_, v| v.until > now);
        if pending.len() >= 128 {
            return Err(BUSY);
        }
        pending.insert(
            code.clone(),
            Challenge {
                scope,
                key: pin.key,
                platform,
                until: now + Duration::from_secs(120),
            },
        );
        Ok(Json(
            json!({"sshPlatform":platform.map_or_else(||json!("unknown"), |os|json!(os)), "confirmationId":code,"fingerprint":fingerprint}),
        ))
    }

    fn take(&self, code: &str, scope: &Scope, os: Os, linux_only: bool, now: Instant) -> Api<Pin> {
        let mut pending = self.pending.lock().map_err(|_| INTERNAL)?;
        let item = pending.get(code).ok_or(EXPIRED)?;
        if item.scope != *scope
            || now >= item.until
            || os == Os::Macos
            || (linux_only && os != Os::Linux)
            || item.platform.is_some_and(|allowed| allowed != os)
        {
            return Err(EXPIRED);
        }
        let key = pending.remove(code).ok_or(EXPIRED)?.key;
        Ok(Pin { key, os })
    }

    pub(super) fn confirm(&self, cfg: &Config, code: &str, scope: Scope, os: Os) -> Api<Pin> {
        let addr = scope.endpoint;
        let linux_only = network(cfg, addr).map_err(|_| EXPIRED)?;
        let current = existing(cfg, addr)?;
        if current.as_ref().is_some_and(|pin| pin.os != os) {
            return Err(CONFIGURED);
        }
        let pin = self.take(code, &scope, os, linux_only, Instant::now())?;
        if loopback_alias(&configured(cfg).map_err(|_| DENIED)?, &pin.key) {
            return Err(EXPIRED);
        }
        if let Some(existing) = current {
            return if existing == pin {
                Ok(pin)
            } else {
                Err(CHANGED)
            };
        }
        let bytes = serde_json::to_vec(&pin).map_err(|_| INTERNAL)?;
        if platform::write_new(&learned_path(cfg, addr), &bytes).is_err() {
            // A concurrent owner may already have confirmed this same key.
            return match existing(cfg, addr) {
                Ok(Some(existing)) if existing == pin => Ok(pin),
                Ok(Some(_)) => Err(CHANGED),
                _ => Err(FAILED),
            };
        }
        Ok(pin)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use russh::keys::{
        PrivateKey,
        ssh_key::private::{Ed25519Keypair, KeypairData},
    };

    fn scope() -> Scope {
        Scope {
            owner: id(),
            workspace: id(),
            device: id(),
            login: "Worker".into(),
            endpoint: "10.23.4.2:22".parse().unwrap(),
        }
    }
    fn pin() -> Pin {
        let key = PrivateKey::new(
            KeypairData::Ed25519(Ed25519Keypair::from_seed(&crate::crypto::random())),
            "",
        )
        .unwrap();
        Pin {
            key: key.public_key().to_openssh().unwrap(),
            os: Os::Linux,
        }
    }

    #[test]
    fn wrong_scope_does_not_consume_the_original_confirmation() {
        let now = Instant::now();
        let trust = Trust::default();
        let owner = scope();
        let pin = pin();
        let reply = trust
            .issue(owner.clone(), pin.clone(), false, Some(Os::Windows), now)
            .unwrap()
            .0;
        assert_eq!(reply["sshPlatform"], "windows");
        assert_eq!(reply["fingerprint"], pin.fingerprint().unwrap());
        let code = reply["confirmationId"].as_str().unwrap();
        for wrong in [
            Scope {
                owner: id(),
                ..owner.clone()
            },
            Scope {
                workspace: id(),
                ..owner.clone()
            },
            Scope {
                device: id(),
                ..owner.clone()
            },
            Scope {
                endpoint: "10.23.4.3:22".parse().unwrap(),
                ..owner.clone()
            },
            Scope {
                login: "worker".into(),
                ..owner.clone()
            },
        ] {
            assert_eq!(
                trust.take(code, &wrong, Os::Windows, false, now),
                Err(EXPIRED)
            );
        }
        assert_eq!(
            trust.take(code, &owner, Os::Linux, false, now),
            Err(EXPIRED)
        );
        assert_eq!(
            trust.take(code, &owner, Os::Windows, true, now),
            Err(EXPIRED)
        );
        let almost = now + Duration::from_millis(119_999);
        let verified = trust
            .take(code, &owner, Os::Windows, false, almost)
            .unwrap();
        assert_eq!(verified.key, pin.key);
        assert_eq!(verified.os, Os::Windows);
        assert_eq!(
            trust.take(code, &owner, Os::Windows, false, almost),
            Err(EXPIRED)
        );
    }

    #[test]
    fn linux_only_override_unknown_platform_expiry_and_race() {
        let trust = Trust::default();
        let owner = scope();
        let now = Instant::now();
        let reply = trust
            .issue(owner.clone(), pin(), true, Some(Os::Windows), now)
            .unwrap()
            .0;
        assert_eq!(reply["sshPlatform"], "linux");
        let code = reply["confirmationId"].as_str().unwrap();
        assert_eq!(
            trust.take(code, &owner, Os::Windows, false, now),
            Err(EXPIRED)
        );
        assert_eq!(
            trust.take(
                code,
                &owner,
                Os::Linux,
                true,
                now + Duration::from_secs(120)
            ),
            Err(EXPIRED)
        );
        for os in [Os::Windows, Os::Linux] {
            let reply = trust
                .issue(owner.clone(), pin(), false, None, now)
                .unwrap()
                .0;
            assert_eq!(reply["sshPlatform"], "unknown");
            let code = reply["confirmationId"].as_str().unwrap();
            assert_eq!(
                trust.take(code, &owner, Os::Macos, false, now),
                Err(EXPIRED)
            );
            std::thread::scope(|pool| {
                let attempt = || trust.take(code, &owner, os, false, now);
                let left = pool.spawn(attempt);
                let right = pool.spawn(attempt);
                let attempts = [left.join().unwrap(), right.join().unwrap()];
                assert_eq!(attempts.iter().filter(|res| res.is_ok()).count(), 1);
                assert!(attempts.contains(&Err(EXPIRED)));
            });
        }
    }
}
