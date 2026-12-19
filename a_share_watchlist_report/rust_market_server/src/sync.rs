use std::collections::VecDeque;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Instant, SystemTime, UNIX_EPOCH};

use serde::Serialize;

const MAX_LOG_LINES: usize = 260;

#[derive(Debug, Clone, Serialize)]
pub struct SyncStatusResponse {
    pub ok: bool,
    pub running: bool,
    pub started_at: Option<String>,
    pub finished_at: Option<String>,
    pub elapsed_secs: Option<u64>,
    pub exit_code: Option<i32>,
    pub step_num: u8,
    pub step_total: u8,
    pub current_step: String,
    pub script_path: String,
    pub logs: Vec<String>,
}

struct SyncInner {
    running: bool,
    started_at: Option<String>,
    finished_at: Option<String>,
    started_instant: Option<Instant>,
    final_elapsed_secs: Option<u64>,
    exit_code: Option<i32>,
    step_num: u8,
    current_step: String,
    logs: VecDeque<String>,
}

#[derive(Clone)]
pub struct SyncManager {
    script_path: PathBuf,
    inner: Arc<Mutex<SyncInner>>,
}

fn now_cst_string() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0)
        + 8 * 3600;
    let days = secs.div_euclid(86400);
    let rem = secs.rem_euclid(86400);
    let hh = rem / 3600;
    let mm = (rem % 3600) / 60;
    let ss = rem % 60;
    // Howard Hinnant civil_from_days
    let z = days + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = (z - era * 146097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = (yoe as i64) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let yr = if m <= 2 { y + 1 } else { y };
    format!("{yr:04}-{m:02}-{d:02} {hh:02}:{mm:02}:{ss:02}")
}

fn parse_step_hint(line: &str) -> Option<(u8, String)> {
    let idx = line.find("Step ")?;
    let rest = &line[idx + 5..];
    let slash = rest.find('/')?;
    let num: u8 = rest[..slash].trim().parse().ok()?;
    Some((num, line[idx..].trim().to_string()))
}

impl SyncManager {
    pub fn new(script_path: PathBuf) -> Self {
        Self {
            script_path,
            inner: Arc::new(Mutex::new(SyncInner {
                running: false,
                started_at: None,
                finished_at: None,
                started_instant: None,
                final_elapsed_secs: None,
                exit_code: None,
                step_num: 0,
                current_step: "就绪（点击开始增量更新）".to_string(),
                logs: VecDeque::with_capacity(MAX_LOG_LINES),
            })),
        }
    }

    pub fn script_path(&self) -> &Path {
        &self.script_path
    }

    pub fn status(&self) -> SyncStatusResponse {
        let g = self.inner.lock().expect("sync mutex poisoned");
        let elapsed_secs = if g.running {
            g.started_instant.map(|i| i.elapsed().as_secs())
        } else {
            g.final_elapsed_secs
        };
        SyncStatusResponse {
            ok: true,
            running: g.running,
            started_at: g.started_at.clone(),
            finished_at: g.finished_at.clone(),
            elapsed_secs,
            exit_code: g.exit_code,
            step_num: g.step_num,
            step_total: 7,
            current_step: g.current_step.clone(),
            script_path: self.script_path.display().to_string(),
            logs: g.logs.iter().cloned().collect(),
        }
    }

    pub fn start(&self) -> Result<SyncStatusResponse, (u16, String)> {
        if !self.script_path.exists() {
            return Err((
                500,
                format!("同步脚本不存在：{}", self.script_path.display()),
            ));
        }
        {
            let mut g = self.inner.lock().expect("sync mutex poisoned");
            if g.running {
                return Err((409, "数据库增量更新正在进行中，请勿重复触发".to_string()));
            }
            g.running = true;
            g.started_at = Some(now_cst_string());
            g.finished_at = None;
            g.started_instant = Some(Instant::now());
            g.final_elapsed_secs = None;
            g.exit_code = None;
            g.step_num = 0;
            g.current_step = "正在启动同步任务...".to_string();
            g.logs.clear();
            g.logs.push_back(format!(
                "[market_server] {} 启动全量/增量同步脚本: {}",
                now_cst_string(),
                self.script_path.display()
            ));
        }

        let inner = self.inner.clone();
        let script = self.script_path.clone();

        std::thread::spawn(move || {
            let spawn_res = Command::new("bash")
                .arg("-c")
                .arg("exec \"$1\" 2>&1")
                .arg("_")
                .arg(&script)
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .spawn();

            match spawn_res {
                Ok(mut child) => {
                    if let Some(stdout) = child.stdout.take() {
                        let reader = BufReader::new(stdout);
                        for line in reader.lines().map_while(Result::ok) {
                            let mut g = inner.lock().expect("sync mutex poisoned");
                            if let Some((num, hint)) = parse_step_hint(&line) {
                                g.step_num = num;
                                g.current_step = hint;
                            }
                            if g.logs.len() >= MAX_LOG_LINES {
                                g.logs.pop_front();
                            }
                            g.logs.push_back(line);
                        }
                    }
                    let status = child.wait();
                    let code = status.ok().and_then(|s| s.code()).unwrap_or(-1);
                    let mut g = inner.lock().expect("sync mutex poisoned");
                    g.running = false;
                    g.exit_code = Some(code);
                    g.finished_at = Some(now_cst_string());
                    g.final_elapsed_secs = g.started_instant.map(|i| i.elapsed().as_secs());
                    if code == 0 {
                        g.step_num = 7;
                        g.current_step = "同步完成，数据库已更新至最新".to_string();
                    } else {
                        g.current_step = format!("同步异常退出（exit_code={code}）");
                    }
                    if g.logs.len() >= MAX_LOG_LINES {
                        g.logs.pop_front();
                    }
                    g.logs.push_back(format!(
                        "[market_server] {} 任务结束 (exit_code={code})",
                        now_cst_string()
                    ));
                }
                Err(e) => {
                    let mut g = inner.lock().expect("sync mutex poisoned");
                    g.running = false;
                    g.exit_code = Some(-1);
                    g.finished_at = Some(now_cst_string());
                    g.final_elapsed_secs = g.started_instant.map(|i| i.elapsed().as_secs());
                    g.current_step = format!("启动脚本失败: {e}");
                    g.logs.push_back(format!("[ERROR] 启动同步脚本失败: {e}"));
                }
            }
        });

        Ok(self.status())
    }
}
