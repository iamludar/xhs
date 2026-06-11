# 小红书 Android Appium 监测工具

这个项目通过连接到电脑的 Android 手机，用 Appium 操控小红书客户端，完成账号公开主页信息监测和“互粉”搜索结果巡检。

本项目只读取手机端登录状态下正常可见的信息。不绕过登录、验证码、滑块、私密内容或平台访问限制，也不提供自动批量发送评论/刷互动功能。

## 功能

- 监测指定小红书账号公开主页信息。
- 保存历史快照到 SQLite。
- 导出最新结果到 CSV。
- 记录字段变化日志。
- 打开“互粉”搜索结果，巡检多个帖子和评论区可见内容。

## 目录说明

- `config.yaml`：账号列表、轮询间隔、Appium 地址等配置。
- `monitor.py`：执行一次账号监测。
- `scheduler.py`：按固定间隔持续监测。
- `mutual_follow.py`：巡检“互粉”搜索结果和评论区。
- `env_check.py`：检查 Python、ADB、Appium、UiAutomator2 和手机授权状态。
- `data/`：输出 SQLite、CSV 和日志。
- `.tools/android-sdk/platform-tools/`：Windows 本地 ADB 工具目录。

## Windows 环境

安装 Python 依赖：

```powershell
python -m pip install -r requirements.txt
```

安装 Appium 2 和 UiAutomator2 driver：

```powershell
npm install -g appium@2.19.0
appium.cmd driver install uiautomator2@4.2.3
```

检查环境和手机连接：

```powershell
python env_check.py
```

如果手机没有显示为 `device`，请重新插拔手机，并在手机上确认“允许 USB 调试”。

启动 Appium：

```powershell
.\start_appium.cmd
```

如果 PowerShell 允许执行脚本，也可以用：

```powershell
.\start_appium.ps1
```

## Ubuntu 环境

一键安装依赖：

```bash
chmod +x setup_ubuntu.sh start_appium.sh run_once.sh
./setup_ubuntu.sh
```

手动安装方式：

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-pip python3-venv nodejs npm android-tools-adb
python3 -m pip install -r requirements.txt
sudo npm install -g appium@2.19.0
appium driver install uiautomator2@4.2.3
```

检查手机：

```bash
adb devices
python3 env_check.py
```

启动 Appium：

```bash
./start_appium.sh
```

如果 `adb devices` 显示 `no permissions`，需要添加对应手机厂商的 udev 规则，或临时执行：

```bash
sudo adb kill-server
sudo adb start-server
```

然后重新插拔手机并确认 USB 调试授权。

## 配置账号

编辑 `config.yaml`：

```yaml
accounts:
  - "https://www.xiaohongshu.com/user/profile/55719fa6e4b1cf5fdd974e43"

interval_minutes: 30
device_name: ""
appium_server_url: "http://127.0.0.1:4723"
app_package: "com.xingin.xhs"
output_dir: "data"
android_install_timeout_seconds: 180
uiautomator2_server_launch_timeout_seconds: 90
skip_server_installation: true
skip_device_initialization: false
```

字段说明：

- `accounts`：要监测的小红书主页链接或小红书号。
- `interval_minutes`：定时监测间隔。
- `device_name`：设备序列号，可从 `adb devices` 获取；为空时自动使用连接设备。
- `appium_server_url`：Appium 服务地址。
- `app_package`：小红书 Android 包名，默认 `com.xingin.xhs`。
- `output_dir`：输出目录。
- `android_install_timeout_seconds`：手机端 Appium 辅助 APK 安装超时。新手机首次初始化慢时可调大。
- `uiautomator2_server_launch_timeout_seconds`：UiAutomator2 server 启动超时。新手机首次启动慢时可调大。
- `skip_server_installation`：跳过重复安装 Appium 手机端服务。手机端已安装过时建议保持 `true`。
- `skip_device_initialization`：跳过重复初始化 Appium Settings 辅助应用。固定同一台手机时可设为 `true`；换手机时建议先设为 `false`。

## 运行账号监测

执行一次监测：

```powershell
python monitor.py --once
```

Windows 也可以用：

```powershell
.\run_once.cmd
```

Ubuntu：

```bash
./run_once.sh
```

临时监测单个账号：

```powershell
python monitor.py --account "https://www.xiaohongshu.com/user/profile/xxxx"
```

持续定时监测：

```powershell
python scheduler.py
```

## 运行互粉巡检

巡检“互粉”搜索结果中的 4 个帖子，每个帖子读取最多 5 条可见评论：

```powershell
python mutual_follow.py --post-limit 4 --comment-limit 5
```

巡检 10 个帖子：

```powershell
python mutual_follow.py --post-limit 10 --comment-limit 5
```

指定搜索词：

```powershell
python mutual_follow.py --keyword "互粉" --post-limit 4 --comment-limit 5
```

说明：

- 该流程会打开小红书、搜索关键词、进入帖子、打开评论区并读取可见内容。
- 该流程不会自动发送评论，也不会自动执行互粉、关注、点赞等互动。

## 输出文件

默认写入 `data/`：

- `xhs_monitor.sqlite3`：账号快照和变化记录。
- `latest_profiles.csv`：每个账号的最新结果。
- `monitor.log`：运行日志和变化摘要。
- `appium.out.log` / `appium.err.log`：Appium 服务日志。

如果 `latest_profiles.csv` 正被 Excel/WPS 打开导致无法覆盖，程序会自动生成带时间戳的备用 CSV。

## 测试

运行单元测试：

```powershell
python -m unittest discover -s tests -v
```

编译检查：

```powershell
python -m compileall monitor.py scheduler.py env_check.py mutual_follow.py xhs_monitor tests
```

环境检查：

```powershell
python env_check.py
```

## 常见问题

### ADB 看不到手机

运行：

```powershell
.\.tools\android-sdk\platform-tools\adb.exe devices -l
```

如果没有设备：

- 重新插拔 USB。
- 手机选择“文件传输”或允许 USB 调试。
- 开发者选项里确认 USB 调试已开启。

如果显示 `unauthorized`：

- 解锁手机。
- 确认“允许 USB 调试”弹窗。
- 必要时撤销 USB 调试授权后重新插拔。

### Appium 不需要每次安装吗？

不需要。

- 电脑端 Appium、UiAutomator2 driver、ADB 安装一次即可。
- 手机端 Appium 辅助服务首次会话可能自动安装，后续通常复用。
- 配置里的 `skip_server_installation: true` 会尽量跳过 UiAutomator2 server 重复安装。
- 固定同一台手机时，可以把 `skip_device_initialization: true` 打开，尽量跳过 Appium Settings 辅助应用重复初始化/安装。

### 小红书页面字段抓不到

小红书 UI 和无障碍文本可能变化。可以查看 Appium page source，再调整 `xhs_monitor/extractor.py` 或 `xhs_monitor/mutual_follow.py` 的解析规则。

## 合规说明

本项目用于个人设备上的公开页面监测和辅助巡检。请遵守平台规则，不要用于垃圾互动、刷粉、刷赞、自动批量评论或骚扰用户。
