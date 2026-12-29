//! Bounded HTTP/1 framing for direct TLS clients. Each caller owns status and trust policy.
use std::io;
use tokio::io::{AsyncBufRead, AsyncBufReadExt, AsyncReadExt};

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "Invalid HTTP framing")
}

// Limit each read before buffering. A peer need not ever send a newline.
pub(crate) async fn line(
    input: &mut (impl AsyncBufRead + Unpin),
    dst: &mut Vec<u8>,
    limit: usize,
) -> Result<(), io::Error> {
    let count = input
        .take((limit - dst.len()) as u64)
        .read_until(b'\n', dst)
        .await?;
    if count < 2 || !dst.ends_with(b"\r\n") {
        return Err(invalid());
    }
    Ok(())
}

pub(crate) async fn read_body(
    input: &mut (impl AsyncBufRead + Unpin),
    len: Option<u64>,
    transfer: Option<&str>,
    limit: usize,
) -> Result<Vec<u8>, io::Error> {
    let mut body = Vec::new();
    match (len, transfer) {
        (Some(n), None) if n <= limit as u64 => {
            body.resize(n as usize, 0);
            input.read_exact(&mut body).await?;
        }
        (None, Some(enc)) if enc.eq_ignore_ascii_case("chunked") => {
            let mut size = Vec::new();
            let mut overhead = 0;
            loop {
                size.clear();
                line(input, &mut size, 256).await?;
                overhead += size.len() + 2;
                let Ok(httparse::Status::Complete((end, n))) = httparse::parse_chunk_size(&size)
                else {
                    return Err(invalid());
                };
                let start = body.len();
                if end != size.len() || n > (limit - start) as u64 || overhead > 256 * 1024 {
                    return Err(invalid());
                }
                body.resize(start + n as usize, 0);
                input.read_exact(&mut body[start..]).await?;
                let mut crlf = [0; 2];
                input.read_exact(&mut crlf).await?;
                if crlf != *b"\r\n" {
                    return Err(invalid());
                }
                if n == 0 {
                    break;
                }
            }
        }
        (None, None) => {
            if input.take(limit as u64 + 1).read_to_end(&mut body).await? > limit {
                return Err(invalid());
            }
        }
        _ => return Err(invalid()),
    }
    Ok(body)
}
