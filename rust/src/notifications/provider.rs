//! Direct, bounded delivery to fixed push services. No proxy or redirects.
use super::*;
use ring::hkdf;
use rustls::{
    ClientConfig, RootCertStore,
    pki_types::{CertificateDer, ServerName},
};
use std::{sync::Arc, time::Duration};
use tokio::{
    io::{AsyncRead, AsyncReadExt, AsyncWriteExt},
    net::TcpStream,
    time::timeout,
};
use tokio_rustls::TlsConnector;

struct Width<const N: usize>;
impl<const N: usize> hkdf::KeyType for Width<N> {
    fn len(&self) -> usize {
        N
    }
}
fn derive<const N: usize>(salt: &[u8], secret: &[u8], info: &[u8]) -> Option<Zeroizing<[u8; N]>> {
    let prk = hkdf::Salt::new(hkdf::HKDF_SHA256, salt).extract(secret);
    let mut out = Zeroizing::new([0; N]);
    prk.expand(&[info], Width::<N>)
        .ok()?
        .fill(&mut out[..])
        .ok()?;
    Some(out)
}

// RFC 8291, a single aes128gcm record with the final-record delimiter.
fn encrypt(keys: &Keys, payload: &Value) -> Option<Vec<u8>> {
    let auth = Zeroizing::new(decode(&keys.auth, 32, 16).ok()?);
    let receiver = decode(&keys.p256dh, 100, 65).ok()?;
    let alg = &agreement::ECDH_P256;
    let private = agreement::EphemeralPrivateKey::generate(alg, &SystemRandom::new()).ok()?;
    let sender = private.compute_public_key().ok()?;
    let info = [b"WebPush: info\0".as_slice(), &receiver, sender.as_ref()].concat();
    let peer = agreement::UnparsedPublicKey::new(alg, receiver);
    let ikm =
        agreement::agree_ephemeral(private, &peer, |z| derive::<32>(&auth, z, &info)).ok()??;
    let salt = crypto::random::<16>();
    let key = derive::<16>(&salt, &ikm[..], b"Content-Encoding: aes128gcm\0")?;
    let nonce = derive::<12>(&salt, &ikm[..], b"Content-Encoding: nonce\0")?;
    let cipher = aead::LessSafeKey::new(aead::UnboundKey::new(&aead::AES_128_GCM, &key[..]).ok()?);
    let mut record = serde_json::to_vec(payload).ok()?;
    if record.len() > 3993 {
        return None;
    }
    record.push(2);
    cipher
        .seal_in_place_append_tag(
            aead::Nonce::assume_unique_for_key(*nonce),
            aead::Aad::empty(),
            &mut record,
        )
        .ok()?;
    Some(
        [
            salt.as_slice(),
            &4096u32.to_be_bytes(),
            &[65],
            sender.as_ref(),
            &record,
        ]
        .concat(),
    )
}

fn authorize(k: &EcdsaKeyPair, host: &str) -> Option<String> {
    let header = B64.encode(br#"{"typ":"JWT","alg":"ES256"}"#);
    let claims = json!({"aud":format!("https://{host}"),"sub":"https://github.com/wanguo99/codex-rc","exp":now() as u64+3600});
    let token = format!("{header}.{}", B64.encode(claims.to_string()));
    let sig = k.sign(&SystemRandom::new(), token.as_bytes()).ok()?;
    Some(format!(
        "vapid t={token}.{},k={}",
        B64.encode(sig.as_ref()),
        B64.encode(k.public_key().as_ref())
    ))
}

async fn response(io: impl AsyncRead + Unpin, is_bark: bool) -> Option<u16> {
    use tokio::io::{AsyncBufReadExt, BufReader};
    let mut input = BufReader::new(io.take(32768));
    let mut head = Vec::new();
    while !head.ends_with(b"\r\n\r\n") {
        if input.read_until(b'\n', &mut head).await.ok()? == 0 || head.len() > 16384 {
            return None;
        }
    }
    let mut headers = [httparse::EMPTY_HEADER; 64];
    let mut r = httparse::Response::new(&mut headers);
    if !r.parse(&head).ok()?.is_complete() {
        return None;
    }
    let code = r.code?;
    if !is_bark || code != 200 {
        return Some(code);
    }
    let mut len = None;
    let mut chunks = false;
    for h in r.headers.iter() {
        if h.name.eq_ignore_ascii_case("Content-Length") {
            if len.is_some() {
                return None;
            }
            len = Some(
                std::str::from_utf8(h.value)
                    .ok()?
                    .trim()
                    .parse::<usize>()
                    .ok()?,
            );
        } else if h.name.eq_ignore_ascii_case("Transfer-Encoding") {
            if chunks || !h.value.eq_ignore_ascii_case(b"chunked") {
                return None;
            }
            chunks = true;
        }
    }
    let mut body = Vec::new();
    if chunks {
        if len.is_some() {
            return None;
        }
        loop {
            let mut line = Vec::new();
            if input.read_until(b'\n', &mut line).await.ok()? > 256 {
                return None;
            }
            let httparse::Status::Complete((_, n)) = httparse::parse_chunk_size(&line).ok()? else {
                return None;
            };
            let start = body.len();
            if n > 4096 - start as u64 {
                return None;
            }
            if n == 0 {
                break;
            }
            body.resize(start + n as usize, 0);
            input.read_exact(&mut body[start..]).await.ok()?;
            let mut end = [0; 2];
            input.read_exact(&mut end).await.ok()?;
            if end != *b"\r\n" {
                return None;
            }
        }
    } else if let Some(n) = len {
        if n > 4096 {
            return None;
        }
        body.resize(n, 0);
        input.read_exact(&mut body).await.ok()?;
    } else if input.take(4097).read_to_end(&mut body).await.ok()? > 4096 {
        return None;
    }
    (serde_json::from_slice::<Value>(&body).ok()?["code"] == 200).then_some(200)
}

#[cfg(windows)]
fn windows_roots(roots: &mut RootCertStore) {
    use windows_sys::Win32::Security::Cryptography::*;
    let name = [82u16, 79, 79, 84, 0];
    // SAFETY: ROOT is a live NUL-terminated UTF-16 string. Enumeration consumes
    // the previous context. Rustls copies each anchor before we advance.
    unsafe {
        let store = CertOpenStore(
            CERT_STORE_PROV_SYSTEM_W,
            0,
            0,
            CERT_SYSTEM_STORE_CURRENT_USER
                | CERT_STORE_OPEN_EXISTING_FLAG
                | CERT_STORE_READONLY_FLAG,
            name.as_ptr().cast(),
        );
        if store.is_null() {
            return;
        }
        let mut cur = CertEnumCertificatesInStore(store, std::ptr::null());
        while let Some(cert) = cur.as_ref() {
            if !cert.pbCertEncoded.is_null() && cert.cbCertEncoded > 0 {
                let bytes =
                    std::slice::from_raw_parts(cert.pbCertEncoded, cert.cbCertEncoded as usize);
                let _ = roots.add(CertificateDer::from(bytes));
            }
            cur = CertEnumCertificatesInStore(store, cur);
        }
        CertCloseStore(store, 0);
    }
}
fn trust() -> Option<Arc<ClientConfig>> {
    let mut roots = RootCertStore::empty();
    #[cfg(windows)]
    windows_roots(&mut roots);
    #[cfg(unix)]
    for file in [
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/cert.pem",
        "/etc/ssl/ca-bundle.pem",
    ] {
        let Ok(pem) = std::fs::read(file) else {
            continue;
        };
        roots.add_parsable_certificates(CertificateDer::pem_slice_iter(&pem).flatten());
        if !roots.is_empty() {
            break;
        }
    }
    if roots.is_empty() {
        return None;
    }
    #[allow(deprecated)]
    let provider = rustls::crypto::ring::default_provider();
    Some(Arc::new(
        ClientConfig::builder_with_provider(Arc::new(provider))
            .with_safe_default_protocol_versions()
            .ok()?
            .with_root_certificates(roots)
            .with_no_client_auth(),
    ))
}

async fn post(url: &str, auth: Option<String>, body: Vec<u8>) -> u16 {
    let send = async {
        let bark = auth.is_none();
        if (bark && url != "https://api.day.app/push") || (!bark && !endpoint(url)) {
            return None;
        }
        let (host, path) = url
            .strip_suffix('#')
            .unwrap_or(url)
            .split_once("://")?
            .1
            .split_once('/')?;
        let headers = match auth {
            None => "Content-Type: application/json\r\n".to_owned(),
            Some(v) => format!(
                "Authorization: {v}\r\nContent-Encoding: aes128gcm\r\nContent-Type: application/octet-stream\r\nTTL: 60\r\nUrgency: high\r\n"
            ),
        };
        let req = format!(
            "POST /{path} HTTP/1.1\r\nHost: {host}\r\n{headers}Content-Length: {}\r\nConnection: close\r\n\r\n",
            body.len()
        );
        static TLS: tokio::sync::OnceCell<Arc<ClientConfig>> = tokio::sync::OnceCell::const_new();
        let cfg = TLS
            .get_or_try_init(|| async {
                tokio::task::spawn_blocking(trust)
                    .await
                    .map_err(|_| ())?
                    .ok_or(())
            })
            .await
            .ok()?;
        let name = ServerName::try_from(host.to_owned()).ok()?;
        let tcp = TcpStream::connect((host, 443)).await.ok()?;
        let mut io = TlsConnector::from(cfg.clone())
            .connect(name, tcp)
            .await
            .ok()?;
        io.write_all(req.as_bytes()).await.ok()?;
        io.write_all(&body).await.ok()?;
        io.flush().await.ok()?;
        response(io, bark).await
    };
    timeout(Duration::from_secs(6), send)
        .await
        .ok()
        .flatten()
        .unwrap_or(0)
}
fn prepare(
    k: &EcdsaKeyPair,
    s: &Subscription,
    device: &str,
    ticket: &str,
    text: &str,
) -> Option<(String, Vec<u8>)> {
    if !endpoint(&s.endpoint) {
        return None;
    }
    let (host, _) = s.endpoint.split_once("://")?.1.split_once('/')?;
    Some((
        authorize(k, host)?,
        encrypt(
            &s.keys,
            &json!({"device":device,"ticket":ticket,"body":text}),
        )?,
    ))
}
pub(super) async fn web(
    k: &EcdsaKeyPair,
    s: &Subscription,
    device: &str,
    ticket: &str,
    text: &str,
) -> u16 {
    let Some((auth, body)) = prepare(k, s, device, ticket, text) else {
        return 0;
    };
    post(&s.endpoint, Some(auth), body).await
}
pub(super) async fn bark(device_key: &str, text: &str, jump: Option<&str>) -> bool {
    let mut v = json!({"device_key":device_key,"title":"Codex RC","body":text});
    if let Some(url) = jump {
        v["url"] = json!(url);
    }
    post("https://api.day.app/push", None, v.to_string().into_bytes()).await == 200
}
#[cfg(test)]
mod tests {
    use super::*;
    #[tokio::test]
    async fn fixed_status() {
        for (raw, expected) in [
            (
                "HTTP/1.1 200 OK\r\nContent-Length: 12\r\n\r\n{\"code\":200}",
                Some(200),
            ),
            (
                "HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nC\r\n{\"code\":200}\r\n0\r\n\r\n",
                Some(200),
            ),
            (
                "HTTP/1.1 200 OK\r\nContent-Length: 12\r\n\r\n{\"code\":400}",
                None,
            ),
            (
                "HTTP/1.1 302 Found\r\nLocation: https://invalid.invalid\r\n\r\n",
                Some(302),
            ),
        ] {
            assert_eq!(response(raw.as_bytes(), true).await, expected);
        }
    }
    #[test]
    fn receiver() {
        let alg = &agreement::ECDH_P256;
        let private = agreement::EphemeralPrivateKey::generate(alg, &SystemRandom::new()).unwrap();
        let rx = private.compute_public_key().unwrap();
        let auth = [7; 16];
        let keys = Keys {
            auth: B64.encode(auth),
            p256dh: B64.encode(rx.as_ref()),
        };
        let payload = json!({"ticket":"fixture","device":"synthetic","body":"测试通知已送达"});
        let rng = SystemRandom::new();
        let signing = &ECDSA_P256_SHA256_FIXED_SIGNING;
        let pk = EcdsaKeyPair::generate_pkcs8(signing, &rng).unwrap();
        let key = EcdsaKeyPair::from_pkcs8(signing, pk.as_ref(), &rng).unwrap();
        let s = Subscription {
            endpoint: "https://web.push.apple.com/unit".into(),
            keys,
        };
        let (_, data) = prepare(&key, &s, "synthetic", "fixture", "测试通知已送达").unwrap();
        assert_eq!(&data[16..21], &[0, 0, 16, 0, 65]);
        let info = [b"WebPush: info\0".as_slice(), rx.as_ref(), &data[21..86]].concat();
        let other = agreement::UnparsedPublicKey::new(alg, &data[21..86]);
        let ikm = agreement::agree_ephemeral(private, &other, |z| derive::<32>(&auth, z, &info))
            .unwrap()
            .unwrap();
        let key = derive::<16>(&data[..16], &ikm[..], b"Content-Encoding: aes128gcm\0").unwrap();
        let iv = derive::<12>(&data[..16], &ikm[..], b"Content-Encoding: nonce\0").unwrap();
        let cipher =
            aead::LessSafeKey::new(aead::UnboundKey::new(&aead::AES_128_GCM, &key[..]).unwrap());
        let mut buf = data[86..].to_vec();
        let raw = cipher
            .open_in_place(
                aead::Nonce::assume_unique_for_key(*iv),
                aead::Aad::empty(),
                &mut buf,
            )
            .unwrap();
        assert_eq!(
            serde_json::from_slice::<Value>(raw.strip_suffix(&[2]).unwrap()).unwrap(),
            payload
        );
    }
    #[test]
    fn token() {
        use ring::signature::{ECDSA_P256_SHA256_FIXED, UnparsedPublicKey};
        let rng = SystemRandom::new();
        let alg = &ECDSA_P256_SHA256_FIXED_SIGNING;
        let pk = EcdsaKeyPair::generate_pkcs8(alg, &rng).unwrap();
        let k = EcdsaKeyPair::from_pkcs8(alg, pk.as_ref(), &rng).unwrap();
        let header = authorize(&k, "fcm.googleapis.com").unwrap();
        let (jwt, public) = header
            .strip_prefix("vapid t=")
            .unwrap()
            .split_once(",k=")
            .unwrap();
        let (msg, sig) = jwt.rsplit_once('.').unwrap();
        UnparsedPublicKey::new(&ECDSA_P256_SHA256_FIXED, B64.decode(public).unwrap())
            .verify(msg.as_bytes(), &B64.decode(sig).unwrap())
            .unwrap();
        let body = B64.decode(msg.split_once('.').unwrap().1).unwrap();
        assert_eq!(
            serde_json::from_slice::<Value>(&body).unwrap()["aud"],
            "https://fcm.googleapis.com"
        );
    }
}
