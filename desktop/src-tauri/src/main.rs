// No console window next to the app on Windows.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;
mod browser;
mod reminders;
mod tray;
mod updater;

use std::sync::Arc;
use std::time::{Duration, Instant};

use backend::{Backend, Paths, PORT};
use tauri::webview::NewWindowResponse;
use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};

/// Windows starts ORBIT with this flag at login: straight to the tray, no window.
const HIDDEN: &str = "--hidden";

fn show_error(app: &tauri::AppHandle, text: &str) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.eval(format!("window.orbitStartFailed({})", serde_json::to_string(text).unwrap_or_default()));
    }
}

fn open_dashboard(app: &tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        if let Ok(url) = format!("http://127.0.0.1:{PORT}/").parse() {
            let _ = window.navigate(url);
        }
    }
}

/// On the very first start ORBIT turns on starting with Windows; the tray menu turns it off.
fn first_run(app: &tauri::AppHandle) {
    let Ok(dir) = app.path().app_config_dir() else { return };
    let marker = dir.join("first-run-done");
    if marker.exists() {
        return;
    }
    let _ = app.autolaunch().enable();
    let _ = std::fs::create_dir_all(&dir);
    let _ = std::fs::write(marker, "");
}

fn main() {
    let app = tauri::Builder::default()
        // Starting ORBIT a second time brings the running one to the front.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| tray::show_window(app)))
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, Some(vec![HIDDEN])))
        .plugin(tauri_plugin_updater::Builder::new().build())
        .setup(|app| {
            let hidden = std::env::args().any(|a| a == HIDDEN);
            let handle = app.handle().clone();
            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("ORBIT")
                // "Originalseite" and other links meant for a new tab go to the browser window, never into this one.
                .on_new_window(move |url, _| {
                    if let Some(url) = browser::target(&url) {
                        let handle = handle.clone();
                        std::thread::spawn(move || browser::open(&handle, url));
                    }
                    NewWindowResponse::Deny
                })
                .inner_size(1280.0, 860.0)
                .min_inner_size(380.0, 600.0)
                .visible(!hidden)
                .build()?;
            first_run(app.handle());
            if let Err(err) = tray::build(app.handle()) {
                eprintln!("no tray icon: {err}"); // ORBIT still works through its window
            }

            let install = app.path().resource_dir()?;
            let backend = Arc::new(Backend::new(Paths::find(&install)));
            app.manage(backend.clone());
            updater::start(app.handle().clone());
            reminders::start(app.handle().clone());

            if backend::is_up() {
                // Already running, e.g. still started from Start_ORBIT.bat: use that one.
                open_dashboard(app.handle());
                return Ok(());
            }
            let handle = app.handle().clone();
            let runner = backend.clone();
            std::thread::spawn(move || {
                if let Some(error) = runner.supervise() {
                    show_error(&handle, &error);
                }
            });
            let handle = app.handle().clone();
            std::thread::spawn(move || {
                let deadline = Instant::now() + Duration::from_secs(180);
                while Instant::now() < deadline {
                    if backend::is_up() {
                        open_dashboard(&handle);
                        return;
                    }
                    std::thread::sleep(Duration::from_millis(500));
                }
                let tail = handle.state::<Arc<Backend>>().log_tail();
                show_error(&handle, &format!("ORBIT antwortet nach drei Minuten noch nicht.\n\n{tail}"));
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing the main window keeps ORBIT in the tray; "Beenden" in the tray menu quits. The browser window really closes.
            if let (WindowEvent::CloseRequested { api, .. }, "main") = (event, window.label()) {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("ORBIT could not start");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            handle.state::<Arc<Backend>>().stop();
        }
    });
}
