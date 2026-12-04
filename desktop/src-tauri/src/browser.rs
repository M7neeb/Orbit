//! "Originalseite" in the dashboard: real web pages open in ORBIT's own browser window, never in the main window.

use std::net::IpAddr;

use tauri::webview::NewWindowResponse;
use tauri::{AppHandle, Manager, Url, WebviewUrl, WebviewWindowBuilder};

pub const LABEL: &str = "browser";

/// The page to show in the browser window, or None for anything that is not a web page out on the internet.
pub fn target(url: &Url) -> Option<Url> {
    if !matches!(url.scheme(), "http" | "https") {
        return None;
    }
    let host = url.host_str()?.trim_start_matches('[').trim_end_matches(']');
    let own = host.eq_ignore_ascii_case("localhost") || host.parse::<IpAddr>().is_ok_and(|ip| ip.is_loopback());
    (!own).then(|| url.clone())
}

/// Shows the page in the browser window, which is made on first use. It has no access to ORBIT's commands.
pub fn open(app: &AppHandle, url: Url) {
    if let Some(window) = app.get_webview_window(LABEL) {
        let _ = window.navigate(url);
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
        return;
    }
    let handle = app.clone();
    let built = WebviewWindowBuilder::new(app, LABEL, WebviewUrl::External(url))
        .title("ORBIT Browser")
        .inner_size(1100.0, 800.0)
        .on_document_title_changed(|window, title| {
            let _ = window.set_title(&format!("{title} – ORBIT"));
        })
        // Pages that open a new tab stay in this one window.
        .on_new_window(move |url, _| {
            if let Some(url) = target(&url) {
                let handle = handle.clone();
                std::thread::spawn(move || open(&handle, url));
            }
            NewWindowResponse::Deny
        })
        .build();
    if let Err(err) = built {
        eprintln!("browser window: {err}");
    }
}

#[cfg(test)]
mod tests {
    use super::target;

    fn check(url: &str) -> Option<String> {
        target(&url.parse().unwrap()).map(|u| u.to_string())
    }

    #[test]
    fn web_pages_open() {
        assert_eq!(check("https://www.tagesschau.de/inland/x.html"), Some("https://www.tagesschau.de/inland/x.html".into()));
        assert_eq!(check("http://example.org/a?b=1#c"), Some("http://example.org/a?b=1#c".into()));
    }

    #[test]
    fn orbit_itself_and_other_schemes_stay_closed() {
        for url in ["http://127.0.0.1:8765/", "http://localhost:8765/api/tags", "http://LOCALHOST/", "http://[::1]:8765/",
                    "http://127.1.2.3/", "file:///C:/Windows/win.ini", "javascript:alert(1)", "tauri://localhost/", "mailto:a@b.de", "about:blank"] {
            assert_eq!(check(url), None, "{url}");
        }
    }
}
