//! Updates: looks for a new ORBIT on GitHub, tells the dashboard, and installs when the user asks.
//! Small bug-fix releases (only the last number changes) install by themselves while the PC is idle,
//! unless that is turned off in the dashboard settings.

use std::sync::Arc;
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use tauri::{AppHandle, Manager};
use tauri_plugin_updater::{Update, UpdaterExt};

use crate::backend::{Backend, PORT};

const FIRST_CHECK: Duration = Duration::from_secs(10);
const CHECK_EVERY: Duration = Duration::from_secs(6 * 3600);
const POLL_EVERY: Duration = Duration::from_secs(5);
/// Same idle time ORBIT waits before it starts working on itself.
const IDLE_BEFORE_INSTALL_S: f64 = 15.0 * 60.0;

fn version(text: &str) -> Option<(u64, u64, u64)> {
    let mut parts = text.trim().trim_start_matches('v').split('.').map(|p| p.parse::<u64>().ok());
    let found = (parts.next()??, parts.next()??, parts.next()??);
    parts.next().is_none().then_some(found)
}

/// A bug-fix release: same major and minor version, higher last number.
pub fn is_patch(current: &str, new: &str) -> bool {
    match (version(current), version(new)) {
        (Some(c), Some(n)) => c.0 == n.0 && c.1 == n.1 && n.2 > c.2,
        _ => false,
    }
}

/// Whether to install without asking: only bug fixes, only if allowed, and only when nobody is
/// using the PC and ORBIT is not in the middle of changing itself.
pub fn install_by_itself(current: &str, new: &str, auto_update: bool, idle_s: Option<f64>, dev_active: bool) -> bool {
    auto_update && !dev_active && is_patch(current, new) && idle_s.is_some_and(|s| s >= IDLE_BEFORE_INSTALL_S)
}

fn api_get() -> Option<Value> {
    ureq::get(&format!("http://127.0.0.1:{PORT}/api/update"))
        .timeout(Duration::from_secs(15))
        .call()
        .ok()?
        .into_json()
        .ok()
}

/// The user can turn update checks off; then ORBIT does not contact GitHub at all.
pub fn checks_allowed(status: Option<&Value>) -> bool {
    status.is_none_or(|s| s["update_check"] != json!(false))
}

fn report(state: Value) {
    let _ = ureq::post(&format!("http://127.0.0.1:{PORT}/api/update/state"))
        .timeout(Duration::from_secs(15))
        .send_json(state);
}

fn check(app: &AppHandle) -> Option<Update> {
    let updater = app.updater().ok()?;
    match tauri::async_runtime::block_on(updater.check()) {
        Ok(Some(update)) => {
            report(json!({"available": true, "version": update.version, "notes": update.body, "state": "idle", "error": null}));
            Some(update)
        }
        Ok(None) => {
            report(json!({"available": false, "version": null, "notes": null, "state": "idle"}));
            None
        }
        Err(err) => {
            // No internet or GitHub unreachable: say nothing in the dashboard, try again later.
            eprintln!("update check failed: {err}");
            report(json!({"state": "idle"}));
            None
        }
    }
}

fn install(app: &AppHandle, update: &Update) {
    report(json!({"state": "downloading", "progress": 0, "error": null}));
    let mut done: u64 = 0;
    let mut shown = 0;
    let bytes = tauri::async_runtime::block_on(update.download(
        |chunk, total| {
            done += chunk as u64;
            if let Some(total) = total.filter(|t| *t > 0) {
                let percent = (done * 100 / total).min(100);
                // One report per 5 % is plenty for the progress line.
                if percent >= shown + 5 {
                    shown = percent;
                    report(json!({"state": "downloading", "progress": percent}));
                }
            }
        },
        || {},
    ));
    let bytes = match bytes {
        Ok(bytes) => bytes,
        Err(err) => {
            report(json!({"state": "failed", "error": format!("Download fehlgeschlagen: {err}")}));
            return;
        }
    };
    report(json!({"state": "installing"}));
    // The setup replaces ORBIT's Python files: the backend has to let go of them first.
    let backend = app.state::<Arc<Backend>>().inner().clone();
    backend.stop_and_wait(Duration::from_secs(20));
    if let Err(err) = update.install(bytes) {
        // Bring the backend back so ORBIT keeps working on the old version.
        backend.resume();
        if !crate::backend::is_up() {
            std::thread::spawn(move || backend.supervise());
        }
        wait_until_up();
        report(json!({"state": "failed", "error": format!("Installation fehlgeschlagen: {err}")}));
        return;
    }
    app.restart();
}

pub fn wait_until_up() {
    let deadline = Instant::now() + Duration::from_secs(180);
    while Instant::now() < deadline && !crate::backend::is_up() {
        std::thread::sleep(Duration::from_millis(500));
    }
}

pub fn start(app: AppHandle) {
    std::thread::spawn(move || {
        std::thread::sleep(FIRST_CHECK);
        wait_until_up();
        let current = app.package_info().version.to_string();
        let mut allowed = checks_allowed(api_get().as_ref());
        let mut update = if allowed { check(&app) } else { None };
        let mut checked = Instant::now();
        loop {
            std::thread::sleep(POLL_EVERY);
            let Some(status) = api_get() else { continue };
            let now_allowed = checks_allowed(Some(&status));
            if !now_allowed {
                update = None;
                allowed = false;
                continue;
            }
            if !allowed || checked.elapsed() >= CHECK_EVERY {
                // Turned back on, or time for the regular check.
                allowed = true;
                update = check(&app);
                checked = Instant::now();
                continue;
            }
            let Some(found) = update.as_ref() else {
                if status["desktop"] != json!(true) {
                    // The backend restarted and forgot that it runs inside the app.
                    report(json!({"state": "idle"}));
                }
                continue;
            };
            if status["available"] != json!(true) {
                // The backend restarted (e.g. after a self-change) and lost the news: report it again.
                report(json!({"available": true, "version": found.version, "notes": found.body, "state": "idle"}));
                continue;
            }
            let asked = status["install_requested"] == json!(true);
            let by_itself = install_by_itself(
                &current,
                &found.version,
                status["auto_update"] != json!(false),
                status["idle_s"].as_f64(),
                status["dev_active"] == json!(true),
            );
            if asked || by_itself {
                install(&app, found);
                // Only reached when the install failed: wait for the next check before trying again.
                update = None;
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bug_fix_releases() {
        assert!(is_patch("0.6.0", "0.6.1"));
        assert!(is_patch("0.6.9", "v0.6.10"));
        assert!(!is_patch("0.6.1", "0.7.0"));
        assert!(!is_patch("0.6.1", "1.6.2"));
        assert!(!is_patch("0.6.1", "0.6.1"));
        assert!(!is_patch("0.6.2", "0.6.1"));
        assert!(!is_patch("0.6.0", "0.6.1-beta"));
    }

    #[test]
    fn update_checks_can_be_turned_off() {
        assert!(checks_allowed(None), "backend not reachable yet: keep the default");
        assert!(checks_allowed(Some(&json!({"update_check": true}))));
        assert!(checks_allowed(Some(&json!({}))), "older backend without the setting");
        assert!(!checks_allowed(Some(&json!({"update_check": false}))));
    }

    #[test]
    fn installs_by_itself_only_when_idle_and_allowed() {
        let idle = Some(IDLE_BEFORE_INSTALL_S);
        assert!(install_by_itself("0.6.0", "0.6.1", true, idle, false));
        assert!(!install_by_itself("0.6.0", "0.6.1", false, idle, false), "turned off");
        assert!(!install_by_itself("0.6.0", "0.6.1", true, Some(30.0), false), "someone is using the PC");
        assert!(!install_by_itself("0.6.0", "0.6.1", true, None, false), "idle time unknown");
        assert!(!install_by_itself("0.6.0", "0.6.1", true, idle, true), "ORBIT is changing itself");
        assert!(!install_by_itself("0.6.0", "0.7.0", true, idle, false), "new features wait for the user");
    }
}
