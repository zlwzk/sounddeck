# SoundDeck

> **Soundpad 全功能复刻 + 升级版**：把任意音视频变成一键可播的「声音板」，同时输出到耳机与虚拟麦克风，让对方在语音里听到。
> 新增**文件夹库自动识别**、**原名保留 / 软件内改名同步源文件**、**时长醒目展示**、**局域网手机遥控（exe 内置，不跳网页）**。

![Windows](https://img.shields.io/badge/Windows-10%2F11-0078D6) ![Python](https://img.shields.io/badge/Python-3.14-3776AB) ![License](https://img.shields.io/badge/License-MIT-green) ![Release](https://img.shields.io/badge/Release-v1.2.1-4f8cff)

---

## ✨ v1.2.1 新增

安装包改为**目录版**（启动免解压、1 秒内打开）；悬浮窗新增热栏格子与任务流进度；托盘菜单新增最近播放 / 随机 / 静音麦克风 / 停止全部；手机遥控新增「工具」页（TTS + 统计）；「所有分类共用行热键」开关真正生效；修复某些情况下双击无反应不提示的问题。
## ✨ v1.2.0 新增

| 类别 | 内容 |
| --- | --- |
| **联动修复** | 真实的更新检查（比对 GitHub Release，发现新版弹提示）；语音激活提示音随 Auto Keys 按下 PTT 时自动播放；「静音麦克风」可绑定为全局热键 |
| **任务流** | 新增步骤类型：随机播放 / 分类内随机、停止并清空队列、切换播放模式、调节音量、纯等待 |
| **编辑器** | 变速（保音高）、变调（保时长）、裁首尾静音、去除中间静音、叠加另一段音频 |
| **搜索与统计** | 支持拼音全拼搜索；统计面板新增「按触发方式」（界面 / 热键 / 手机 / 任务流） |
## ✨ v1.1.0 新增（26 项）

| 分类 | 功能 | 说明 |
| --- | --- | --- |
| **音质优先** | 32 位浮点混音修复 | 修复 v1.0.0 混音器 16 位导致部分设备静音/噪声与时长错误的 bug；播放、淡入淡出、多路输出全部走 float32 |
| | 淡入淡出 | 播放 / 停止可设 50–500 ms 淡入淡出，杜绝爆音与硬切 |
| | 每个声音独立音量 / 输出模式 | 右键 →「标签与属性」：单独音量、仅麦克风 / 仅扬声器 / 双路、标签、语音触发词（预留） |
| | 多虚拟麦输出 | 同时推给 VB-Cable 与 Voicemod 等多个虚拟麦（设置 → 设备） |
| | 回环录音屏蔽麦克风 | 「只录系统声音」时自动短暂静音麦克风输出，录完恢复 |
| **播放体验** | 悬浮窗（不抢焦点） | 游戏上方置顶显示当前播放 / 进度 / 电平 / 队列，`WS_EX_NOACTIVATE` 不夺焦点，可拖文件入库；模式：关 / 播放时 / 常驻 |
| | 播放队列 + 任务流 | 「下一首播放 / 加入队列」；任务流 = 按顺序播放并可在每步后等待 N 秒、可重复，适合连播 / 开场仪式 |
| | Ctrl 悬停试听 | 鼠标停在行上按住 Ctrl，低音量试听前 3 秒，不占用主播放通道 |
| | 一键切片 | 编辑器选区 →「选区另存为新声音」，自动入库；选区可精确到 ms（±10 ms、放大选区、撤销栈、另存 wav/mp3/m4a/flac） |
| | 行内迷你波形 | 列表直接看到波形，一眼认出「这是哪段」 |
| **声音库** | 搜索增强 | 多关键词、**拼音首字母**（`ajjd` → 按键精灵）、标签多选、按默认 / 最近 / 次数 / 时长 / 添加时间排序 |
| | 文件夹实时同步 | 后台 watchdog 监视文件夹库，增删改名即时反映，不再手动「扫描」 |
| | 拖放入库 | 把文件拖到悬浮窗即可入库 |
| | 统计面板 | 最近播放 / 最常播放 / 从未播放（可一键整理）/ 14 天趋势 / 分类使用次数 |
| | 音效库市场 | 内置 Freesound 在线搜索下载（需在 freesound.org 免费申请 API Key） |
| | 配置导入导出 | 含热键、任务流、分类、设置，一键迁移到新电脑（合并导入，不覆盖已有） |
| **界面** | 主题色板 | 深色 / 浅色 / 樱花 / 赛博 / 海洋 五套预设 |
| | 紧凑 / 舒适密度 | 大屏小屏各取所需 |
| | 列可配置 | 拖动排序、显示隐藏 时长 / 热键 / 次数 / 波形 / 路径 等列 |
| | 首次使用向导 | 主题语言 → 虚拟麦 → 第一个文件夹 → 第一个热键 → 完成 |
| | 中 / 英多语言 | 顶栏一键切换，手机遥控页同步 |
| **手机遥控** | 热栏页 + 搜索 + 队列 | 底部五页：热栏 / 分类（含收藏、全部）/ 搜索（拼音、标签、排序）/ 队列与任务流 / 设置；长按出「下一首 / 入队 / 收藏」；可拖动进度、麦克风静音、触感反馈 |
| **安装** | Inno Setup 安装包 | `SoundDeck-Setup-1.2.1.exe`：可选桌面图标、开机自启、装完即用；绿色版 exe 仍提供 |

> 已知取舍：「把文件拖到桌面任意位置按住 Alt 即入库」需要全局拖放钩子，Windows 不允许拦截其他程序的拖放，因此改为**拖到常驻悬浮窗即入库**。语音识别触发当前为预留字段，未开启识别引擎。

---

## 一、它能做什么

| 分类 | 功能 | 说明 |
| --- | --- | --- |
| **播放链路** | 双路输出 | 同一声音同时推到「扬声器/耳机」+「虚拟麦克风（VB-Cable 等）」，语音软件把麦克风设为 `CABLE Output` 即可让对方听到 |
| | 三种模式 | 耳机+麦克风 / 仅耳机 / 仅麦克风，顶栏一键切换 |
| | 播放控制 | 播放 / 暂停 / 停止 / 上一首 / 下一首 / 拖动进度 / 单曲循环 / 连播 / 分类内随机 / 全库随机 |
| | 响度归一化 | EBU R128（LUFS）纯 Python 实现，可「动态」先估后精；可一键测量你的语音响度并以之为目标 |
| | 麦克风音量 / 增益 | 独立的麦克风输出音量与 dB 增益，实时电平表 |
| | 语音激活提示音 | 可选的提示音文件 |
| **声音库** | 文件夹库 | 选择路径 → 自动递归识别音频/视频 → 以文件夹名建分类；文件夹增删改名自动同步 |
| | 原名保留 + F2 改名 | 列表显示源文件名；`F2` 行内改名并**同步修改源文件名**（重名自动加「(2)」） |
| | 时长醒目展示 | 每条声音用胶囊标签显示 `mm:ss`，视频额外标记 |
| | 分类树 | 无限层级子分类、分类颜色、分类随机播放热键 |
| | 收藏 / 搜索 / 最近播放 / 播放次数 | 即时搜索（Ctrl+F）、收藏（Ctrl+D）、最近播放 |
| | 热栏 Hotbar | 多页、着色、热栏专属热键，右键设置 |
| | 视频 / 任意格式 | mp4 / mkv / webm / mov 等自动用 ffmpeg 提取音轨并缓存为 Opus |
| | 导入 Soundpad | 一键读取正在运行的 Soundpad 分类列表（不复制文件，直接引用） |
| **热键** | 全局热键 | 单键 / 组合键 / 鼠标侧键（Ctrl+Mouse4）/ 小键盘 Alt+数字码 / 索引热键（Ctrl+Alt+N）/ 分类热键 / 特殊热键（停止、暂停、上一首、随机、开始录音、音量±、切换模式…） |
| | 热键透传开关 | 默认拦截（按 W 播放时游戏不会收到 W） |
| | Auto Keys | 播放时自动按下/切换语音软件的「按键说话」键：按住直到播完 / 播放前后各按一下；条件：总是 / 全屏时 / 指定程序运行时 / 指定程序前台时 |
| **工具** | 录音器 | 扬声器回环或麦克风录制，自动归一化、裁剪首尾静音，M4A / MP3 / WAV |
| | 文字转语音 | 系统语音（中文/英文），语速/音调可调，生成后直接加入列表 |
| | 声音编辑器 | 波形图选区：裁切保留 / 删除选区 / 淡入淡出 / 响度归一化 / 撤销 / 另存为 |
| | 在资源管理器中显示 | Ctrl+E |
| **遥控与兼容** | 局域网手机遥控 | 连接中心显示二维码，手机扫码即用触控大按钮遥控（可「添加到主屏幕」当 App 用）；电脑端**不弹浏览器** |
| | Soundpad Remote Control 兼容 | 命名管道 `\\.\pipe\sounddeck_remote_control`（同时兼容 `sp_remote_control` 名）与 `-rc` 命令行：`SoundDeck.exe -rc DoPlaySound(1)` |
| | 托盘 / 自启 / 静默启动 | 关窗口驻留托盘，可开机自启 |

> 关于 **Block voice**：Soundpad 通过驱动在播放时压低麦克风。SoundDeck 采用「虚拟麦克风」链路——语音软件只接收 `CABLE Output`，你的真实麦克风不被混入，因此天然不会把你的声音和音效叠在一起；需要完全静音麦克风时在语音软件里静音即可。

---

## 二、安装与首次使用

1. 到 [Releases](../../releases) 下载 `SoundDeck-Setup-1.2.1.exe`（安装包，可选开机自启）或绿色版 `SoundDeck.exe`（单文件，无需安装）。
2. **安装虚拟声卡**（只需一次，免费）：[VB-Audio Virtual Cable](https://vb-audio.com/Cable/) → 重启。首次启动的向导会引导你完成后续步骤。
3. 运行 SoundDeck：
   - 「添加文件夹库」选择你的音效/游戏目录（例如游戏 `sound` 目录），自动识别并显示时长。
   - 顶栏模式选「双路」。在 Discord / YY / 腾讯会议等语音软件里把**麦克风**设为 `CABLE Output`。
   - 双击或按热键播放，对方即可听到。
4. 手机遥控：顶栏「▦」→ 扫码（同一 Wi‑Fi）。

> 首次播放视频文件会花几秒转码（缓存在 `%APPDATA%\SoundDeck\cache`），之后秒播。

---

## 三、快捷键

| 按键 | 作用 |
| --- | --- |
| `Enter` / 双击 | 播放选中声音 |
| `F2` | 重命名（同步源文件名） |
| `Del` / `Shift+Del` | 从列表移除 / 移除并放入回收站 |
| `Ctrl+F` `Ctrl+D` `Ctrl+H` `Ctrl+E` `Ctrl+O` | 搜索 / 收藏 / 设置热键 / 定位文件 / 编辑 |
| `Ctrl+R` `Ctrl+T` `Space` | 录音 / 文字转语音 / 播放暂停 |

---

## 四、从源码运行 / 打包

```powershell
git clone https://github.com/zlwzk/sounddeck.git
cd sounddeck
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
# BASS 运行库（bass / basswasapi / bassmix / bassenc / bassflac / bassopus）
# 从 https://www.un4seen.com/files/bassXX24.zip 下载，解压 x64 dll 到 sounddeck\lib\bass\
set PYTHONPATH=%cd%
.venv\Scripts\python -m sounddeck            # 运行
build.bat                                      # 打包 → dist\SoundDeck.exe
```

命令行参数：`--silent`（静默启动）`--port 17890` `--rc "DoPlaySound(1)"` `--autostart on|off|status` `--no-window` `--console`

---

## 五、目录结构

```
sounddeck/
├─ app.py              入口：单实例、托盘、pywebview 窗口、自启、-rc
├─ server.py           FastAPI REST + WebSocket + 命名管道（Soundpad 兼容）
├─ engine.py           播放引擎：双路输出、归一化、录音、TTS、编辑
├─ bass.py             BASS/BASSWASAPI/BASSMIX ctypes 封装
├─ loudness.py         EBU R128 LUFS 测量（numpy）
├─ library.py          声音库模型、文件夹扫描、改名同步、热栏
├─ media.py            ffmpeg 转码 / 缓存 / WAV 编解码
├─ hotkeys.py autokeys.py tts.py adapters_soundpad.py rc_client.py
├─ web/                桌面 UI（index.html / app.js / style.css）与手机遥控页 remote.html
└─ lib/bass/           BASS dll
```

---

## 六、许可与致谢

- 代码：MIT License。
- 音频引擎 [BASS](https://www.un4seen.com/)（un4seen）：**非商业用途免费**；若用于商业产品需向 un4seen 购买许可。
- 视频解码：[ffmpeg](https://ffmpeg.org/)（via `imageio-ffmpeg`，LGPL/GPL 构建）。
- 设计灵感来自 [Soundpad](https://www.leppsoft.com/soundpad/) 与作者自己的 [CompanionDeck](https://github.com/zlwzk/companion-deck)。本项目为独立实现，**不包含** Soundpad 的任何代码或驱动。
