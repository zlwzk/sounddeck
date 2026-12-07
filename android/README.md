# SoundDeck 安卓遥控壳

轻量原生 WebView 外壳：装上手机后直接连接电脑端 SoundDeck，不再经过浏览器网页登录。
遥控页面与全部联动逻辑复用电脑端 `/remote` 页面，后端无需改动；壳只负责连接配置、WebView 容器、返回键、错误重试与断开重连。

## 连接方式

- **数据线直连（USB）**：主机填 `127.0.0.1`，端口默认 `17890`。依赖电脑端 USB 守护线程自动建立 `adb reverse` 桥接；手机经数据线访问本机端口即可。
- **局域网 / 热点**：主机填电脑在同一局域网下的 IP 地址，端口与口令（token）从电脑端「设置 → 遥控」页面复制。
- **粘贴链接**：在电脑端复制完整遥控地址（形如 `http://<主机>:<端口>/remote?token=<口令>`），在连接页点「粘贴链接」，自动解析回填主机 / 端口 / 口令。

连接信息保存在本机 SharedPreferences；下次打开 App 自动进入遥控页，无需重新填写。遥控主界面保持屏幕常亮，避免锁屏断开联动。

## 工程结构

```
android/
├── settings.gradle          # 工程与模块声明
├── build.gradle             # 根构建脚本（AGP 版本）
├── gradle.properties
└── app/
    ├── build.gradle         # applicationId / 版本 / 构建类型 / 签名
    └── src/main/
        ├── AndroidManifest.xml
        ├── java/com/zlwzk/sounddeck/
        │   ├── Prefs.java          # 连接配置读写
        │   ├── ConnectActivity.java # 首屏连接 / 粘贴解析 / 直连跳转
        │   └── MainActivity.java    # WebView 遥控主界面
        └── res/                 # 图标、颜色、主题、按钮与布局
```

## 构建要求

- JDK 17、Android SDK（compileSdk 35 / minSdk 26 / targetSdk 35）。
- 命令行构建前设置环境变量：

```powershell
$env:JAVA_HOME = "<JDK17 路径>"
$env:ANDROID_HOME = "<Android SDK 路径>"
$env:ANDROID_SDK_ROOT = "<Android SDK 路径>"
$env:PATH = "$env:JAVA_HOME\bin;$env:PATH"
```

构建产物：

```powershell
gradle assembleDebug     # 调试包（允许 WebView 调试）
gradle assembleRelease    # 发布包
```

输出位于 `app/build/outputs/apk/`。

## 签名说明

当前 `release` 构建临时复用 debug 签名，仅用于本机调试与内测；正式对外分发前应生成独立 release keystore，并在 `app/build.gradle` 的 `signingConfigs` 中配置正式签名。

## 隐私

壳工程不内置任何个人信息；连接口令仅保存在手机本机配置中，不上传第三方。
