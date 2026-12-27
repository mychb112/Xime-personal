# 版本记录

## v1.0.3（2026-12-28）

**修复：升级安装后新词库不生效（1.0.1/1.0.2 词库更新未落到老用户）**
- 原因：`copyAssetsToRimeDir` 只在 rime 目录为空时播种子；从旧版升级安装时 rime 目录非空，新版本自带的词库（雾凇 base/ext + 腾讯词向量 88.3+98.1 万条）不会覆盖进用户目录，部署一直编译旧词表
- 修复：新增 `ensureBuiltinDictAssets` —— 按 versionCode 打标，每个应用版本首次启动时把 assets 里内容有变动的 `*.dict.yaml` 同步进 rime 目录（流式比对，不动用户词库/userdb/自定义方案），并触发全量部署重编译
- 升级 v1.0.2 的用户：装好 v1.0.3 后首次打开应用会自动同步词库并重编译，无需手动操作（首次编译 188 万条词库约 1–3 分钟）

**安装信息**
- 包名：`com.kingzcheung.xime`
- 版本：1.0.3（versionCode 10003）
- 架构：arm64-v8a
- 签名：正式签名（`app/xime-release.jks`）
