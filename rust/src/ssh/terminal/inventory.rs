//! tmux discovery and exact instance control. No caller-supplied commands or session names.
use super::*;
use serde_json::Value;
use std::collections::BTreeMap;

async fn control(ssh: &Ssh, script: &str) -> R<String> {
    control_checked(ssh, script, std::future::ready(Ok(()))).await
}

async fn control_checked(ssh: &Ssh, script: &str, guard: impl Future<Output = R<()>>) -> R<String> {
    timeout(Duration::from_secs(4), async {
        let mut ch = ssh
            .handle
            .channel_open_session()
            .await
            .map_err(|_| "probe")?;
        guard.await?;
        ch.exec(true, format!("exec /bin/{}", sh(script)))
            .await
            .map_err(|_| "probe")?;
        ch.eof().await.map_err(|_| "probe")?;
        let mut output = Vec::new();
        let mut success = false;
        while let Some(msg) = ch.wait().await {
            match msg {
                ChannelMsg::Data { data }
                    if data.is_ascii() && data.len() <= 2048 - output.len() =>
                {
                    output.extend_from_slice(&data)
                }
                ChannelMsg::ExitStatus { exit_status: 0 } if !success => success = true,
                ChannelMsg::Failure
                | ChannelMsg::ExitStatus { .. }
                | ChannelMsg::ExitSignal { .. }
                | ChannelMsg::Data { .. } => return Err("probe"),
                ChannelMsg::Close => break,
                _ => {}
            }
        }
        if !success {
            return Err("probe");
        }
        String::from_utf8(output).map_err(|_| "probe")
    })
    .await
    .map_err(|_| "probe")?
}
fn parse(rows: &str) -> R<Option<BTreeMap<u8, String>>> {
    if rows.lines().eq(["unsupported"]) {
        return Ok(None);
    }
    let mut slots = BTreeMap::new();
    for row in rows.lines() {
        let (num, name) = row.split_once(':').ok_or("probe")?;
        let slot = num.parse::<u8>().map_err(|_| "probe")?;
        let raw = name.strip_prefix(&format!("rc{slot}-")).ok_or("probe")?;
        if num.len() != 1
            || !(1..=4).contains(&slot)
            || !valid_instance(raw)
            || slots.insert(slot, raw.to_owned()).is_some()
        {
            return Err("probe");
        }
    }
    Ok(Some(slots))
}
pub(super) async fn discover(ssh: &Ssh, space: &str) -> R<Option<BTreeMap<u8, String>>> {
    let script = format!(
        r#"export LC_ALL=C
if ! command -v tmux >/dev/null; then echo unsupported; exit 0; fi
for slot in 1 2 3 4; do
    sessions=$(tmux -L "{space}-$slot" list-sessions -F '#{{session_name}}' 2>&1)
    if [ "$?" -ne 0 ]; then
        case "$sessions" in
          "no server running on "*|"error connecting to "*" (No such file or directory)") continue ;;
          *) exit 1 ;;
        esac
    fi
    printf '%s:%s\n' "$slot" "$sessions"
done
"#
    );
    parse(&control(ssh, &script).await?)
}
fn status(output: &str) -> Option<&'static str> {
    if output.is_empty() {
        return None;
    }
    for line in output.lines() {
        let mut parts = line.split(':');
        let (dead, pid, cmd) = (parts.next()?, parts.next()?, parts.next()?);
        if parts.next().is_some()
            || !matches!(dead, "0" | "1")
            || pid.is_empty()
            || !pid.bytes().all(|b| b.is_ascii_digit())
            || cmd.is_empty()
        {
            return None;
        }
        if dead == "0" && !matches!(cmd, "bash" | "sh" | "dash" | "zsh" | "ksh" | "fish") {
            return Some("active");
        }
    }
    Some("idle")
}
pub(super) async fn foreground(ssh: &Ssh, namespace: &str, slot: u8, id: &str) -> &'static str {
    let cmd = format!(
        "exec tmux -L {namespace} list-panes -s -t =rc{slot}-{id} '-F' '#{{pane_dead}}:#{{pane_pid}}:#{{pane_current_command}}'"
    );
    control(ssh, &cmd)
        .await
        .ok()
        .as_deref()
        .and_then(status)
        .unwrap_or("unknown")
}
pub(super) async fn scan(
    ssh: &Ssh,
    space: &str,
    list: BTreeMap<u8, String>,
    at: i64,
) -> Vec<Value> {
    futures_util::future::join_all(list.into_iter().map(|(slot, id)| async move {
        let state = foreground(ssh, &format!("{space}-{slot}"), slot, &id).await;
        json!({"slot":slot,"instance":id,"state":state,"confirmedAt":at})
    }))
    .await
}

pub(super) struct Managed {
    pub space: String,
    pub slot: u8,
    pub instance: String,
    pub existing: bool,
}
impl Managed {
    pub(super) fn select(space: &str, slots: &mut BTreeMap<u8, String>, body: &Open) -> R<Self> {
        let requested = body.slot.ok_or("frame")?;
        let slot = if requested == 0 {
            slots.keys().next().copied().unwrap_or(1)
        } else {
            requested
        };
        let previous = slots.get(&slot);
        if requested != 0 && previous != body.instance.as_ref() {
            return Err("slot");
        }
        let existing = previous.is_some();
        let instance = slots
            .entry(slot)
            .or_insert_with(|| Uuid::new_v4().simple().to_string())
            .clone();
        Ok(Self {
            space: format!("{space}-{slot}"),
            slot,
            instance,
            existing,
        })
    }
    pub(super) async fn end(&self, ssh: &Ssh, guard: impl Future<Output = R<()>>) -> R<()> {
        // The name comes only from validated discovery or server allocation.
        let script = format!(
            "exec tmux -L {} kill-session -t =rc{}-{}",
            self.space, self.slot, self.instance
        );
        match control_checked(ssh, &script, guard).await {
            Ok(output) if output.is_empty() => Ok(()),
            Err(error @ ("changed" | "restricted")) => Err(error),
            _ => Err("unknown"),
        }
    }
    pub(super) fn startup(&self, body: &Open) -> (String, String) {
        let command = format!("tmux -L {} -f /dev/null", self.space);
        let name = format!("rc{}-{}", self.slot, self.instance);
        let create = if self.existing {
            String::new()
        } else {
            format!(
                "{command} new-session -d -s {name} -x {} -y {} -c \"$PWD\" || exit 1\n",
                body.cols, body.rows
            )
        };
        (create, format!("exec {command} attach-session -t ={name}"))
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn strict_slot_identity() {
        assert_eq!(parse("unsupported\n"), Ok(None));
        assert_eq!(parse(""), Ok(Some(BTreeMap::new())));
        let id = "a".repeat(32);
        assert_eq!(parse(&format!("1:rc1-{id}")).unwrap().unwrap()[&1], id);
        for row in [
            format!("1:rc2-{id}"),
            format!("1:rc1-{id}\n1:rc1-{id}"),
            format!("5:rc5-{id}"),
            format!("1:rc1-{id};"),
        ] {
            assert!(parse(&row).is_err());
        }
        assert_eq!(status("0:42:bash\n1:4:command"), Some("idle"));
        assert_eq!(status("0:42:command"), Some("active"));
        assert_eq!(status("1:bad:command"), None);
    }
}
