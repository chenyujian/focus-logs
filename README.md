# 电脑学习与娱乐时间账本（`focus-logs`）

本仓库与 `oi-coach-workspace`（AI 教练工作台）**100% 物理隔离**，仅作为透明、只读的每日屏幕时间与游戏启动统计日志库：
- **底层采样**：开源软件 [ActivityWatch](https://activitywatch.net/)（本地 SQLite，不上传任何第三方云，自动剔除离开电脑挂机时间）。
- **最小化隐私原则**：只汇总四大分类时长、游戏进程起止时段、以及浏览器高频**纯域名**（如 `haoba.vip`、`bilibili.com`），**绝不保存 URL 路径参数、Cookie、密码、聊天内容或截图**。
- **不拦截、不锁机**：仅做只读时间统计，方便亲子透明复盘每日专注与放松分配。

---

## 一、 Mac mini 首次绑定私有远程库（2 分钟）

1. 在 GitHub 新建一个 **Private（私有）** 空仓库，例如 `chenyujian/focus-logs`（不要勾选 README/gitignore）。
2. 在 Mac mini 终端执行：
   ```bash
   cd /Users/chenyujian/.gemini/antigravity/scratch/focus-logs
   git remote add origin git@github.com:chenyujian/focus-logs.git
   git push -u origin main
   bash scripts/install_mac_timer.sh
   ```
   完成后，Mac mini 每 15 分钟会自动拉取最新日报，您直接打开根目录的 `LATEST.md` 或 `reports/YYYY-MM-DD.md` 即可查看。

---

## 二、 Windows 孩子电脑安装与配置（5 分钟）

> **建议提前明牌沟通**：告诉孩子电脑装了一个学习时间账本（只统计每天写代码、刷题、玩游戏各用了多久，不锁电脑、不截屏、不看私聊）。

### 1. 安装 ActivityWatch 主程序（开机自启）
在 PowerShell 中运行（或去官网 https://activitywatch.net/ 下载安装包）：
```powershell
winget install ActivityWatch.ActivityWatch
```
启动一次 ActivityWatch，确认托盘图标出现，且浏览器打开 `http://127.0.0.1:5600` 能看到本地时间轴。

### 2. 为 Chrome 和 Edge 分别安装官方网页扩展
- **Chrome**：打开 Chrome 应用商店搜索并安装 **`ActivityWatch Web Watcher`**；
- **Edge**：打开 Edge 外接程序商店（或直接用 Edge 打开 Chrome 应用商店）搜索并安装 **`ActivityWatch Web Watcher`**；
- 装完后在 `http://127.0.0.1:5600` → **Raw Data** 里能看到 `aw-watcher-web-chrome_*`（或 `aw-watcher-web-edge_*`）即成功。

### 3. 克隆独立日志库并注册 15 分钟自动同步（无需管理员权限）
在 PowerShell 中运行（放到与 `oi-coach-workspace` 完全独立的目录）：
```powershell
cd $env:USERPROFILE
git clone git@github.com:chenyujian/focus-logs.git focus-logs
cd focus-logs
.\scripts\sync_focus_win.bat
powershell -ExecutionPolicy Bypass -File .\scripts\install_win_task.ps1
```

---

## 三、 自定义分类规则

随时编辑根目录的 `rules.json`（添加/修改网站域名、游戏进程名或关键词）并推送到 `main`，Windows 端下次同步自动生效。
