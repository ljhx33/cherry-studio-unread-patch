# Cherry Studio 未读标记补丁

给 Cherry Studio 2.2.8 的会话列表加上「标为未读 / 标为已读」（类似 Antigravity / Slack / 常见聊天工具的做法）。

这是一个独立的 macOS 补丁，直接改写应用自带的 `app.asar` 里的渲染层代码，不改主进程和数据库。

## 功能

- **工作（agent 会话）列表**和**对话（topic）列表**的右键菜单里多一项「标为未读 / 标为已读」，排在「编辑名称」和「固定」之间。
- 未读会话在列表里**标题加粗 + 右侧一个主题色小圆点**；同时保留该会话原有的固定、置顶、排序位置不动。
- **打开会话后自动清除未读**（点列表项、切换进入会话、在新标签打开都算）。对已经打开的会话点「标为未读」时会保持未读，再点一下它才会清除。
- 未读状态存在本机的 `localStorage`（键 `cherry.unread.conversations.v1`）里，多个窗口通过 `BroadcastChannel` 同步；重启应用后仍在。
- 不新开数据库表、不改主进程、不改任何消息内容；只是给几百个会话 id 存一个很小的列表，性能开销可以忽略。

## 安装

1. 装好官方 Cherry Studio **2.2.8**（`/Applications/Cherry Studio.app`）。
2. 完全退出 Cherry Studio（⌘Q）。
3. 下载本仓库，双击 `install.command` 或在解压后的目录里运行 `bash install.command`。
4. 脚本会检查版本和锚点、复制到临时目录构建、重算 `app.asar` 的完整性哈希、用本机签名工具签名后再替换原有应用。失败会自动恢复旧应用，不动聊天数据。
5. 重新打开 Cherry Studio。

> 说明：如果本机有固定的 Apple Development 签名脚本（`~/Documents/Cherry Studio维护工具/固定签名.sh`），脚本会自动使用它，保持原来的应用身份和系统权限；没有的话会用 ad-hoc 签名，首次打开可能需要在「系统设置 → 隐私与安全性」里选择「仍要打开」。

## 用法

- 在工作 / 对话的侧栏里，右键某条会话 → 「标为未读」。
- 该会话标题会变粗，右侧出现一个小圆点；再右键会显示「标为已读」。
- 点开这条会话，或它在列表里被切换到当前会话，就会自动恢复为已读。

## 升级与恢复

- 官方更新会替换整个应用，补丁随之消失；重装对应版本的官方包后再跑一次 `install.command` 即可。
- 恢复原版：退出 Cherry Studio，从官网重新安装同版本官方包即可，所有聊天数据仍保存在用户数据目录中。
- 本补丁兼容已安装的 `cherry-studio-orchestrator-patch`（它改的是另一批文件，互不冲突）；两者可以先后安装，安装顺序不限。

## 兼容性

- 只适配 **2.2.8**（build 的渲染层 chunk 名称/内容与 2.2.8 一致）。版本不对时安装脚本会直接停止，不会改动应用。
- 补丁按内容定位要改的 chunk（`agents-*.js`、`chat-*.js`、`useSessionMenuActions-*.js`、`topicsHelpers-*.js` 及各语言包），每个替换锚点都要求恰好匹配一次；锚点变了会报错停止，不会写出半成品。

## 源码与授权

补丁脚本在 `unread.py`：`patch_agents` 改工作会话项（标题/圆点/打开清除/菜单 context），`patch_chat_topics` 改对话项，`patch_session_menu` / `patch_topic_menu` 注册菜单命令，`patch_locale` 给 18 个语言包补文案。
`asar_patch.py` 是读取和重打包 `app.asar` 的标准库实现，`build_app.py` 负责构建与签名。
AGPL-3.0，与原项目一致。
