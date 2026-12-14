"""Cherry Studio 2.2.8 renderer patch: mark conversations as unread.

Adds a "标为未读 / 标为已读" context-menu action to both the Work (agent
session) list and the Chat (topic) list, a bold title + unread dot on
unread rows, and auto-clearing when a conversation is opened.

All patches are plain string insertions into the shipped Vite chunks; the
unread state lives in localStorage (shared through a BroadcastChannel between
windows), so no main-process or database change is needed.
"""

from __future__ import annotations

import re

STORE_JS = r"""// cherry-unread: shared unread flags for conversations (agent sessions + topics).
var __cherryUnread = window.__cherryUnread || (() => {
	const KEY = "cherry.unread.conversations.v1";
	let ids = new Set();
	let version = 0;
	const listeners = new Set();
	try {
		const raw = window.localStorage.getItem(KEY);
		if (raw) {
			const parsed = JSON.parse(raw);
			if (Array.isArray(parsed)) ids = new Set(parsed.filter((id) => typeof id === "string"));
		}
	} catch (error) {}
	const emit = () => {
		version++;
		for (const listener of Array.from(listeners)) {
			try { listener(); } catch (error) {}
		}
	};
	const persist = () => {
		try { window.localStorage.setItem(KEY, JSON.stringify(Array.from(ids))); } catch (error) {}
	};
	let channel = null;
	try {
		if (typeof BroadcastChannel !== "undefined") channel = new BroadcastChannel("cherry.unread.conversations.v1");
	} catch (error) {}
	const sync = () => {
		if (channel) { try { channel.postMessage(1); } catch (error) {} }
	};
	const reload = () => {
		try {
			const raw = window.localStorage.getItem(KEY);
			const parsed = raw ? JSON.parse(raw) : [];
			ids = new Set(Array.isArray(parsed) ? parsed.filter((id) => typeof id === "string") : []);
		} catch (error) {}
		emit();
	};
	if (channel) channel.onmessage = reload;
	window.addEventListener("storage", (event) => {
		if (event.key === KEY) reload();
	});
	const api = {
		isUnread: (id) => ids.has(id),
		getVersion: () => version,
		subscribe: (listener) => {
			listeners.add(listener);
			return () => { listeners.delete(listener); };
		},
		markRead: (id) => {
			if (!ids.delete(id)) return;
			persist();
			emit();
			sync();
		},
		markUnread: (id) => {
			if (ids.has(id)) return;
			ids.add(id);
			persist();
			emit();
			sync();
		},
		toggle: (id) => {
			if (ids.has(id)) api.markRead(id); else api.markUnread(id);
		}
	};
	return api;
})();
window.__cherryUnread = __cherryUnread;
"""

SESSION_HOOKS_JS = """\tconst __unreadSync = (0, import_react.useSyncExternalStore)(__cherryUnread.subscribe, __cherryUnread.getVersion);
\tconst isUnread = __cherryUnread.isUnread(session.id);
\tconst __wasActiveRef = (0, import_react.useRef)(active);
\t(0, import_react.useEffect)(() => {
\t\tif (active && !__wasActiveRef.current) __cherryUnread.markRead(session.id);
\t\t__wasActiveRef.current = active;
\t}, [active, session.id]);
"""

TOPIC_HOOKS_JS = """\tconst __unreadSync = (0, import_react.useSyncExternalStore)(__cherryUnread.subscribe, __cherryUnread.getVersion);
\tconst isUnread = __cherryUnread.isUnread(topic.id);
\tconst __wasActiveRef = (0, import_react.useRef)(isActive);
\t(0, import_react.useEffect)(() => {
\t\tif (isActive && !__wasActiveRef.current) __cherryUnread.markRead(topic.id);
\t\t__wasActiveRef.current = isActive;
\t}, [isActive, topic.id]);
"""

SESSION_DOT_JS = """\t\t\t!rowState.renaming && isUnread && /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", {
\t\t\t\t"data-cherry-unread": "dot",
\t\t\t\trole: "img",
\t\t\t\t"aria-label": t("agent.session.mark_unread.title"),
\t\t\t\tclassName: "ml-0.5 size-1.5 shrink-0 rounded-full bg-primary group-hover:hidden"
\t\t\t}),
"""

TOPIC_DOT_JS = """\t\t\t!rowState.renaming && isUnread && /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", {
\t\t\t\t"data-cherry-unread": "dot",
\t\t\t\trole: "img",
\t\t\t\t"aria-label": t("chat.topics.mark_unread"),
\t\t\t\tclassName: "ml-0.5 size-1.5 shrink-0 rounded-full bg-primary group-hover:hidden"
\t\t\t}),
"""

SESSION_MENU_COMMAND = """sessionActionRegistry.registerCommand({
\tid: "session.toggle-unread",
\tavailability: ({ session }) => ({
\t\tvisible: !!session && !!window.__cherryUnread,
\t\tenabled: !!session && !!window.__cherryUnread
\t}),
\trun: ({ session }) => window.__cherryUnread?.toggle(session.id)
});
"""

SESSION_MENU_ACTION = """sessionActionRegistry.registerAction({
\tid: "session.toggle-unread",
\tcommandId: "session.toggle-unread",
\tlabel: ({ session, t }) => window.__cherryUnread?.isUnread(session.id) ? t("agent.session.mark_read.title") : t("agent.session.mark_unread.title"),
\ticon: ({ session }) => (0, import_jsx_runtime.jsx)("svg", {
\t\twidth: 14,
\t\theight: 14,
\t\tviewBox: "0 0 24 24",
\t\tfill: "none",
\t\tstroke: "currentColor",
\t\tstrokeWidth: 2,
\t\tstrokeLinecap: "round",
\t\tstrokeLinejoin: "round",
\t\t"aria-hidden": "true",
\t\tchildren: window.__cherryUnread?.isUnread(session.id) ? (0, import_jsx_runtime.jsx)("path", { d: "M20 6 9 17l-5-5" }) : (0, import_jsx_runtime.jsx)("circle", { cx: 12, cy: 12, r: 6 })
\t}),
\torder: 25,
\tsurface: "menu"
});
"""

TOPIC_MENU_COMMAND = """topicActionRegistry.registerCommand({
\tid: "topic.toggle-unread",
\tavailability: ({ topic }) => ({
\t\tvisible: !!topic && !!window.__cherryUnread,
\t\tenabled: !!topic && !!window.__cherryUnread
\t}),
\trun: ({ topic }) => window.__cherryUnread?.toggle(topic.id)
});
"""

TOPIC_MENU_ACTION = """topicActionRegistry.registerAction({
\tid: "topic.toggle-unread",
\tcommandId: "topic.toggle-unread",
\tlabel: ({ topic, t }) => window.__cherryUnread?.isUnread(topic.id) ? t("chat.topics.mark_read") : t("chat.topics.mark_unread"),
\ticon: ({ topic }) => (0, import_jsx_runtime.jsx)("svg", {
\t\twidth: 14,
\t\theight: 14,
\t\tviewBox: "0 0 24 24",
\t\tfill: "none",
\t\tstroke: "currentColor",
\t\tstrokeWidth: 2,
\t\tstrokeLinecap: "round",
\t\tstrokeLinejoin: "round",
\t\t"aria-hidden": "true",
\t\tchildren: window.__cherryUnread?.isUnread(topic.id) ? (0, import_jsx_runtime.jsx)("path", { d: "M20 6 9 17l-5-5" }) : (0, import_jsx_runtime.jsx)("circle", { cx: 12, cy: 12, r: 6 })
\t}),
\torder: 25,
\tsurface: "menu"
});
"""

LOCALE_TEXT = {
    "en-us": ("Mark as read", "Mark as unread"),
    "zh-cn": ("标为已读", "标为未读"),
    "zh-tw": ("標為已讀", "標為未讀"),
    "ja-jp": ("既読にする", "未読にする"),
    "ko-kr": ("읽음으로 표시", "읽지 않음으로 표시"),
    "de-de": ("Als gelesen markieren", "Als ungelesen markieren"),
    "fr-fr": ("Marquer comme lu", "Marquer comme non lu"),
    "es-es": ("Marcar como leído", "Marcar como no leído"),
    "it-it": ("Segna come letto", "Segna come non letto"),
    "pt-pt": ("Marcar como lido", "Marcar como não lido"),
    "ru-ru": ("Отметить как прочитанное", "Отметить как непрочитанное"),
    "vi-vn": ("Đánh dấu đã đọc", "Đánh dấu chưa đọc"),
    "th-th": ("ทำเครื่องหมายว่าอ่านแล้ว", "ทำเครื่องหมายว่ายังไม่ได้อ่าน"),
    "tr-tr": ("Okundu olarak işaretle", "Okunmadı olarak işaretle"),
    "pl-pl": ("Oznacz jako przeczytane", "Oznacz jako nieprzeczytane"),
    "cs-cz": ("Označit jako přečtené", "Označit jako nepřečtené"),
    "el-gr": ("Σήμανση ως αναγνωσμένο", "Σήμανση ως μη αναγνωσμένο"),
    "ro-ro": ("Marchează ca citit", "Marchează ca necitit"),
}


def replace_once(source: str, old: str, new: str, what: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"Expected exactly one match for {what}, found {count}")
    return source.replace(old, new, 1)


def patch_agents(source: str) -> str:
    if "cherry-unread" in source:
        return source

    source = replace_once(
        source,
        "// src/renderer/pages/agents/components/sessions/SessionItem.tsx\n",
        STORE_JS + "// src/renderer/pages/agents/components/sessions/SessionItem.tsx\n",
        "agents SessionItem marker",
    )

    header_anchor = "var SessionItem = ({ active = false, channelType, onDelete, onDeletePermanently, permanentDeleteShortcut, isDeleting = false, onOpenInNewTab, onOpenInNewWindow, onOpenRenameDialog, onPress, onSetPanePosition, panePosition, onTogglePin, onToggleSidebar, pinned = false, reserveLeadingIconSlot = true, sidebarPinned = false, session, sessionMenuActions, shortcutHint }) => {\n\tconst { t } = useTranslation();\n"
    source = replace_once(
        source,
        header_anchor,
        "var SessionItem = ({ active = false, channelType, onDelete, onDeletePermanently, permanentDeleteShortcut, isDeleting = false, onOpenInNewTab, onOpenInNewWindow, onOpenRenameDialog, onPress, onSetPanePosition, panePosition, onTogglePin, onToggleSidebar, pinned = false, reserveLeadingIconSlot = true, sidebarPinned = false, session, sessionMenuActions, shortcutHint }) => {\n"
        + SESSION_HOOKS_JS
        + "\tconst { t } = useTranslation();\n",
        "SessionItem header",
    )

    source = replace_once(
        source,
        "\tconst handlePress = (0, import_react.useCallback)((event) => {\n\t\tif ((event.metaKey || event.ctrlKey) && onOpenInNewTab && !active) {",
        "\tconst handlePress = (0, import_react.useCallback)((event) => {\n\t\t__cherryUnread.markRead(session.id);\n\t\tif ((event.metaKey || event.ctrlKey) && onOpenInNewTab && !active) {",
        "SessionItem handlePress",
    )

    source = replace_once(
        source,
        '\t\t\t\t\tclassName: cn(nameAnimationClassName, showStreamIndicator && "mr-7 transition-[margin] duration-150 group-hover:mr-0 group-has-[[data-slot=hover-card-trigger][data-state=open]]:mr-0 group-has-[[data-resource-list-item-actions]:focus-within]:mr-0 group-has-[[data-resource-list-item-actions][data-active=true]]:mr-0 no-hover:mr-0"),',
        '\t\t\t\t\tclassName: cn(nameAnimationClassName, isUnread && "font-semibold", showStreamIndicator && "mr-7 transition-[margin] duration-150 group-hover:mr-0 group-has-[[data-slot=hover-card-trigger][data-state=open]]:mr-0 group-has-[[data-resource-list-item-actions]:focus-within]:mr-0 group-has-[[data-resource-list-item-actions][data-active=true]]:mr-0 no-hover:mr-0"),\n\t\t\t\t\tstyle: isUnread ? { fontWeight: 600 } : void 0,',
        "SessionItem title className",
    )

    source = replace_once(
        source,
        "\tconst actionContext = (0, import_react.useMemo)(() => ({\n\t\texportMenuOptions: sessionMenuActions.exportMenuOptions,",
        "\tconst actionContext = (0, import_react.useMemo)(() => ({\n\t\tsession,\n\t\texportMenuOptions: sessionMenuActions.exportMenuOptions,",
        "SessionItem actionContext",
    )

    source = replace_once(
        source,
        "\t\t\t!rowState.renaming && (showStreamIndicator || showAwaitingApprovalBadge) && /* @__PURE__ */ (0, import_jsx_runtime.jsx)(ConversationRowStatus, {",
        SESSION_DOT_JS
        + "\t\t\t!rowState.renaming && (showStreamIndicator || showAwaitingApprovalBadge) && /* @__PURE__ */ (0, import_jsx_runtime.jsx)(ConversationRowStatus, {",
        "SessionItem status anchor",
    )
    return source


def patch_chat_topics(source: str) -> str:
    if "cherry-unread" in source:
        return source

    source = replace_once(
        source,
        "var TopicRow = (0, import_react.memo)(function TopicRow(",
        STORE_JS + "var TopicRow = (0, import_react.memo)(function TopicRow(",
        "chat TopicRow marker",
    )

    source = replace_once(
        source,
        "\tconst { isRenaming, isNewlyRenamed } = useTopicRenameState(topic.id);\n\tconst rightPanelState = useOptionalRightPanelState();",
        TOPIC_HOOKS_JS + "\tconst { isRenaming, isNewlyRenamed } = useTopicRenameState(topic.id);\n\tconst rightPanelState = useOptionalRightPanelState();",
        "TopicRow hooks",
    )

    source = replace_once(
        source,
        "\t\tonClick: () => {\n\t\t\tif (rightPanelState?.maximized) rightPanelActions?.minimize();\n\t\t\tonSwitchTopic(topic);\n\t\t},",
        "\t\tonClick: () => {\n\t\t\t__cherryUnread.markRead(topic.id);\n\t\t\tif (rightPanelState?.maximized) rightPanelActions?.minimize();\n\t\t\tonSwitchTopic(topic);\n\t\t},",
        "TopicRow onClick",
    )

    source = replace_once(
        source,
        '\t\t\t\t\tclassName: cn(nameAnimationClassName, hasTopicStreamIndicator && "mr-7 transition-[margin] duration-150 group-hover:mr-0 group-has-[[data-slot=hover-card-trigger][data-state=open]]:mr-0 group-has-[[data-resource-list-item-actions]:focus-within]:mr-0 group-has-[[data-resource-list-item-actions][data-active=true]]:mr-0 no-hover:mr-0"),',
        '\t\t\t\t\tclassName: cn(nameAnimationClassName, isUnread && "font-semibold", hasTopicStreamIndicator && "mr-7 transition-[margin] duration-150 group-hover:mr-0 group-has-[[data-slot=hover-card-trigger][data-state=open]]:mr-0 group-has-[[data-resource-list-item-actions]:focus-within]:mr-0 group-has-[[data-resource-list-item-actions][data-active=true]]:mr-0 no-hover:mr-0"),\n\t\t\t\t\tstyle: isUnread ? { fontWeight: 600 } : void 0,',
        "TopicRow title className",
    )

    source = replace_once(
        source,
        "\t\t\t!rowState.renaming && /* @__PURE__ */ (0, import_jsx_runtime.jsx)(TopicTrailingStatus, {",
        TOPIC_DOT_JS
        + "\t\t\t!rowState.renaming && /* @__PURE__ */ (0, import_jsx_runtime.jsx)(TopicTrailingStatus, {",
        "TopicRow status anchor",
    )
    return source


def patch_session_menu(source: str) -> str:
    if "session.toggle-unread" in source:
        return source

    source = replace_once(
        source,
        "// src/renderer/components/chat/actions/sessionItemActions.tsx\n",
        STORE_JS + "// src/renderer/components/chat/actions/sessionItemActions.tsx\n",
        "session menu marker",
    )

    source = replace_once(
        source,
        'sessionActionRegistry.registerCommand({\n\tid: "session.toggle-pin",\n\tavailability: ({ onTogglePin }) => ({\n\t\tvisible: !!onTogglePin,\n\t\tenabled: !!onTogglePin\n\t}),\n\trun: ({ onTogglePin }) => onTogglePin?.()\n});',
        'sessionActionRegistry.registerCommand({\n\tid: "session.toggle-pin",\n\tavailability: ({ onTogglePin }) => ({\n\t\tvisible: !!onTogglePin,\n\t\tenabled: !!onTogglePin\n\t}),\n\trun: ({ onTogglePin }) => onTogglePin?.()\n});\n' + SESSION_MENU_COMMAND,
        "session toggle-pin command",
    )

    source = replace_once(
        source,
        'sessionActionRegistry.registerAction({\n\tid: "session.toggle-pin",\n\tcommandId: "session.toggle-pin",\n\tlabel: ({ pinned, t }) => pinned ? t("agent.session.unpin.title") : t("agent.session.pin.title"),\n\ticon: ({ pinned }) => pinned ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(PinOff, { size: 14 }) : /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Pin, { size: 14 }),\n\torder: 30,\n\tsurface: "menu"\n});',
        'sessionActionRegistry.registerAction({\n\tid: "session.toggle-pin",\n\tcommandId: "session.toggle-pin",\n\tlabel: ({ pinned, t }) => pinned ? t("agent.session.unpin.title") : t("agent.session.pin.title"),\n\ticon: ({ pinned }) => pinned ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(PinOff, { size: 14 }) : /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Pin, { size: 14 }),\n\torder: 30,\n\tsurface: "menu"\n});\n' + SESSION_MENU_ACTION,
        "session toggle-pin action",
    )
    return source


def patch_topic_menu(source: str) -> str:
    if "topic.toggle-unread" in source:
        return source

    source = replace_once(
        source,
        "// src/renderer/components/chat/actions/topicContextMenuActions.tsx\n",
        STORE_JS + "// src/renderer/components/chat/actions/topicContextMenuActions.tsx\n",
        "topic menu marker",
    )

    source = replace_once(
        source,
        'topicActionRegistry.registerCommand({\n\tid: "topic.pin",\n\trun: ({ onPinTopic, topic }) => onPinTopic(topic)\n});',
        'topicActionRegistry.registerCommand({\n\tid: "topic.pin",\n\trun: ({ onPinTopic, topic }) => onPinTopic(topic)\n});\n' + TOPIC_MENU_COMMAND,
        "topic pin command",
    )

    source = replace_once(
        source,
        'topicActionRegistry.registerAction({\n\tid: "topic.pin",\n\tcommandId: "topic.pin",\n\tlabel: ({ t, topic }) => topic.pinned ? t("chat.topics.unpin") : t("chat.topics.pin"),\n\ticon: ({ topic }) => topic.pinned ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(PinOff, { size: 14 }) : /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Pin, { size: 14 }),\n\torder: 30,\n\tsurface: "menu"\n});',
        'topicActionRegistry.registerAction({\n\tid: "topic.pin",\n\tcommandId: "topic.pin",\n\tlabel: ({ t, topic }) => topic.pinned ? t("chat.topics.unpin") : t("chat.topics.pin"),\n\ticon: ({ topic }) => topic.pinned ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(PinOff, { size: 14 }) : /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Pin, { size: 14 }),\n\torder: 30,\n\tsurface: "menu"\n});\n' + TOPIC_MENU_ACTION,
        "topic pin action",
    )
    return source


def locale_code(filename: str):
    match = re.fullmatch(r"([a-z]{2}-[a-z]{2})-[A-Za-z0-9_-]{8}\.js", filename)
    return match.group(1) if match else None


def patch_locale(source: str, code: str) -> str:
    if '"chat.topics.mark_unread"' in source:
        return source
    read_text, unread_text = LOCALE_TEXT.get(code, LOCALE_TEXT["en-us"])
    topics_re = re.compile(r'(\n\t"chat\.topics\.pin": "(?:[^"\\]|\\.)*",\n)')
    if len(topics_re.findall(source)) != 1:
        raise ValueError(f"locale {code}: topic pin key not found once")
    source = topics_re.sub(
        lambda m: m.group(1)
        + f'\t"chat.topics.mark_read": "{read_text}",\n'
        + f'\t"chat.topics.mark_unread": "{unread_text}",\n',
        source,
        count=1,
    )
    session_re = re.compile(r'(\n\t"agent\.session\.pin\.title": "(?:[^"\\]|\\.)*",\n)')
    if len(session_re.findall(source)) != 1:
        raise ValueError(f"locale {code}: session pin key not found once")
    source = session_re.sub(
        lambda m: m.group(1)
        + f'\t"agent.session.mark_read.title": "{read_text}",\n'
        + f'\t"agent.session.mark_unread.title": "{unread_text}",\n',
        source,
        count=1,
    )
    return source
