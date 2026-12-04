//! Reminders: asks the backend every 30 seconds what is due and shows it as a Windows notification,
//! also while the window is closed. The backend remembers what was shown, so nothing comes twice.

// The desktop app ships for Windows; elsewhere this only compiles, so the click handling is unused there.
#![cfg_attr(not(windows), allow(dead_code))]

use std::time::Duration;

use serde_json::{json, Value};
use tauri::AppHandle;

use crate::backend::PORT;

const POLL_EVERY: Duration = Duration::from_secs(30);
const SNOOZE_MIN: u64 = 60;
/// More missed reminders than this are listed as "und N weitere".
const LIST_MISSED: usize = 3;

#[derive(Debug, PartialEq)]
pub struct Notice {
    pub title: String,
    pub body: String,
    /// The item behind the "Erledigt" and "In 1 Stunde" buttons; none for a summary.
    pub item: Option<(String, i64)>,
    /// Everything this notice tells about, reported as shown once it is on screen.
    pub covers: Vec<(String, i64)>,
}

#[derive(Debug, PartialEq)]
pub enum Action {
    Open,
    Done(String, i64),
    Snooze(String, i64),
}

fn item_of(entry: &Value) -> Option<(String, i64)> {
    Some((entry["kind"].as_str()?.to_string(), entry["id"].as_i64()?))
}

fn single(entry: &Value, missed: bool) -> Option<Notice> {
    let text = entry["text"].as_str().unwrap_or_default();
    Some(Notice {
        title: entry["title"].as_str()?.to_string(),
        body: if missed { format!("Verpasst · {text}") } else { text.to_string() },
        // Only tasks and appointments get the buttons; the mail summary just opens ORBIT.
        item: item_of(entry).filter(|(kind, _)| matches!(kind.as_str(), "task" | "event")),
        covers: item_of(entry).into_iter().collect(),
    })
}

/// What to show for one answer of /api/reminders/due. While a game runs fullscreen nothing is shown;
/// the reminders stay due and come once the game is closed.
pub fn notices(status: &Value) -> Vec<Notice> {
    if status["enabled"] != json!(true) || status["quiet"] == json!(true) {
        return Vec::new();
    }
    let list = |key: &str| status[key].as_array().cloned().unwrap_or_default();
    let mut out: Vec<Notice> = list("due").iter().filter_map(|e| single(e, false)).collect();
    let missed = list("missed");
    match missed.len() {
        0 => {}
        1 => out.extend(single(&missed[0], true)),
        n => {
            let mut names: Vec<String> = missed.iter().take(LIST_MISSED).filter_map(|e| e["title"].as_str().map(String::from)).collect();
            if n > LIST_MISSED {
                names.push(format!("und {} weitere", n - LIST_MISSED));
            }
            let covers = missed.iter().filter_map(item_of).collect();
            out.push(Notice { title: format!("{n} Erinnerungen verpasst"), body: names.join(", "), item: None, covers });
        }
    }
    out
}

pub fn button_argument(verb: &str, item: &(String, i64)) -> String {
    format!("{verb}:{}:{}", item.0, item.1)
}

/// What a click on the notification means: a button sends its argument, the notification itself none.
pub fn action(argument: Option<&str>) -> Action {
    let parts: Vec<&str> = argument.unwrap_or_default().split(':').collect();
    let item = |kind: &str, id: &str| -> Option<(String, i64)> {
        matches!(kind, "task" | "event").then_some(())?;
        Some((kind.to_string(), id.parse().ok()?))
    };
    match parts.as_slice() {
        ["done", kind, id] => item(kind, id).map_or(Action::Open, |(k, i)| Action::Done(k, i)),
        ["snooze", kind, id] => item(kind, id).map_or(Action::Open, |(k, i)| Action::Snooze(k, i)),
        _ => Action::Open,
    }
}

fn post(path: &str, body: Value) -> bool {
    ureq::post(&format!("http://127.0.0.1:{PORT}{path}"))
        .timeout(Duration::from_secs(10))
        .send_json(body)
        .is_ok()
}

fn run(app: &AppHandle, action: Action) {
    match action {
        Action::Open => crate::tray::show_window(app),
        Action::Done(kind, id) => {
            post("/api/reminders/done", json!({"kind": kind, "id": id}));
        }
        Action::Snooze(kind, id) => {
            post("/api/reminders/snooze", json!({"kind": kind, "id": id, "minutes": SNOOZE_MIN}));
        }
    }
}

#[cfg(windows)]
fn show(app: &AppHandle, notice: &Notice) -> bool {
    use tauri_winrt_notification::{Scenario, Toast};
    // The installer's start menu shortcut carries this id; Windows shows the notification under ORBIT.
    let app_id = app.config().identifier.clone();
    let mut toast = Toast::new(&app_id).title(&notice.title).text1(&notice.body);
    if let Some(item) = &notice.item {
        toast = toast
            .scenario(Scenario::Reminder)
            .add_button("Erledigt", &button_argument("done", item))
            .add_button("In 1 Stunde", &button_argument("snooze", item));
    }
    let handle = app.clone();
    toast
        .on_activated(move |argument| {
            let handle = handle.clone();
            // Windows calls this on its own thread; the HTTP call must not hold it up.
            std::thread::spawn(move || run(&handle, action(argument.as_deref())));
            Ok(())
        })
        .show()
        .map_err(|err| eprintln!("notification failed: {err}"))
        .is_ok()
}

#[cfg(not(windows))]
fn show(app: &AppHandle, notice: &Notice) -> bool {
    let _ = (app, notice);
    false
}

pub fn start(app: AppHandle) {
    std::thread::spawn(move || {
        crate::updater::wait_until_up();
        loop {
            let status = ureq::get(&format!("http://127.0.0.1:{PORT}/api/reminders/due"))
                .timeout(Duration::from_secs(10))
                .call()
                .ok()
                .and_then(|r| r.into_json::<Value>().ok());
            if let Some(status) = status {
                // Only what reached the screen counts as shown; the rest is tried again next time.
                let shown: Vec<Value> = notices(&status)
                    .iter()
                    .filter(|n| show(&app, n))
                    .flat_map(|n| n.covers.iter().map(|(kind, id)| json!({"kind": kind, "id": id})))
                    .collect();
                if !shown.is_empty() {
                    post("/api/reminders/shown", json!({"items": shown}));
                }
            }
            std::thread::sleep(POLL_EVERY);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    fn entry(kind: &str, id: i64, title: &str) -> Value {
        json!({"kind": kind, "id": id, "title": title, "text": "Fällig um 15:00 Uhr", "at": "2026-12-03T15:00"})
    }

    #[test]
    fn one_notice_per_due_reminder_with_buttons() {
        let status = json!({"enabled": true, "quiet": false, "due": [entry("task", 4, "Referat"), entry("event", 9, "Kino")], "missed": []});
        let list = notices(&status);
        assert_eq!(list.len(), 2);
        let referat = ("task".to_string(), 4);
        assert_eq!(list[0], Notice { title: "Referat".into(), body: "Fällig um 15:00 Uhr".into(), item: Some(referat.clone()), covers: vec![referat] });
        assert_eq!(list[1].covers, vec![("event".to_string(), 9)]);
    }

    #[test]
    fn missed_reminders_come_as_one_summary() {
        let missed: Vec<Value> = (1..=5).map(|i| entry("task", i, &format!("Aufgabe {i}"))).collect();
        let list = notices(&json!({"enabled": true, "quiet": false, "due": [], "missed": missed}));
        assert_eq!(list.len(), 1);
        assert_eq!(list[0].title, "5 Erinnerungen verpasst");
        assert_eq!(list[0].body, "Aufgabe 1, Aufgabe 2, Aufgabe 3, und 2 weitere");
        assert_eq!(list[0].item, None);
        assert_eq!(list[0].covers.len(), 5, "all five count as shown, also those not named");
        let one = notices(&json!({"enabled": true, "due": [], "missed": [entry("event", 2, "Arzt")]}));
        assert_eq!(one[0].body, "Verpasst · Fällig um 15:00 Uhr");
        assert_eq!(one[0].item, Some(("event".into(), 2)));
    }

    #[test]
    fn mail_summary_has_no_buttons() {
        let list = notices(&json!({"enabled": true, "quiet": false, "due": [entry("mail", 3, "Neue E-Mails")], "missed": []}));
        assert_eq!(list[0].item, None, "Erledigt and In 1 Stunde make no sense for mail; a click opens ORBIT");
        assert_eq!(list[0].covers, vec![("mail".to_string(), 3)]);
    }

    #[test]
    fn nothing_while_off_or_a_game_runs() {
        let due = json!([entry("task", 1, "Lernen")]);
        assert!(notices(&json!({"enabled": false, "quiet": false, "due": due, "missed": []})).is_empty());
        assert!(notices(&json!({"enabled": true, "quiet": true, "due": due, "missed": []})).is_empty());
        assert!(notices(&json!({"detail": "Not Found"})).is_empty(), "an older backend has no reminders");
    }

    #[test]
    fn buttons_and_clicks() {
        let item = ("task".to_string(), 12);
        assert_eq!(action(Some(&button_argument("done", &item))), Action::Done("task".into(), 12));
        assert_eq!(action(Some(&button_argument("snooze", &item))), Action::Snooze("task".into(), 12));
        assert_eq!(action(None), Action::Open, "a click on the notification opens ORBIT");
        assert_eq!(action(Some("done:note:3")), Action::Open);
        assert_eq!(action(Some("done:task:x")), Action::Open);
    }
}
