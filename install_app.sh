#!/bin/bash
set -euo pipefail

APP="/Applications/Cherry Studio.app"
STAGED="${1:-}"
SOURCE_ID="${2:-}"

fail() { echo "错误：$*" >&2; exit 1; }
[[ "$STAGED" = /* && -d "$STAGED" && "$STAGED" == *.app ]] || fail "用法：install_app.sh /绝对路径/暂存.app"
[[ "$STAGED" != "$APP" ]] || fail "暂存包不能是当前安装包。"
[[ -d "$APP" ]] || fail "找不到当前 Cherry Studio。"
exec 9< /Applications
/usr/bin/lockf -s -t 0 9 || fail "另一个安装正在运行，或无法锁定应用目录。"

require_closed() {
  local processes command
  processes="$(/bin/ps -axo command)" || fail "无法确认 Cherry Studio 是否已退出。"
  while IFS= read -r command; do
    case "$command" in
      /*.app/Contents/MacOS/Cherry\ Studio|/*.app/Contents/MacOS/Cherry\ Studio\ *)
        fail "请先完全退出 Cherry Studio 及其测试副本。" ;;
    esac
  done <<< "$processes"
}
require_closed

version_of() { /usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$1/Contents/Info.plist" 2>/dev/null; }
VERSION="$(version_of "$APP")"
[[ "$VERSION" == "2.2.8" ]] || fail "当前安装版不受支持，未修改任何文件。"
[[ "$(version_of "$STAGED")" == "$VERSION" ]] || fail "暂存版与当前版本不同，未修改任何文件。"
if [[ -n "${CHERRY_SIGNING_TOOL:-}" ]]; then
  /bin/bash "$CHERRY_SIGNING_TOOL" verify "$STAGED" || fail "暂存应用没有通过固定签名校验。"
fi
/usr/bin/codesign --verify --deep --strict "$STAGED" || fail "暂存应用签名校验失败。"

NEXT_DIR="$(/usr/bin/mktemp -d /Applications/.cherry-unread.XXXXXXXX)"
NEXT="$NEXT_DIR/Cherry Studio.app"
BACKUP="$NEXT_DIR/原应用.app"
installed=0
next_id=""
cleanup() {
  trap '' HUP INT TERM
  if [[ -d "$BACKUP" && "$installed" -eq 0 ]]; then
    # A signal after the swap can leave the unverified candidate in place.
    # Only move back the bundle that this installer staged.
    if [[ -d "$APP" && -n "$next_id" && ! -e "$NEXT" &&
        "$(/usr/bin/stat -f '%d:%i' "$APP")" == "$next_id" ]]; then
      /bin/mv "$APP" "$NEXT"
    fi
    if [[ -e "$APP" ]] || ! /bin/mv "$BACKUP" "$APP"; then
      printf '无法自动恢复旧应用，旧应用位于：%s\n' "$BACKUP" >&2
      return
    fi
    echo "已恢复旧应用。" >&2
  fi
  /bin/rm -rf "$NEXT_DIR"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

/usr/bin/ditto "$STAGED" "$NEXT"
/usr/bin/codesign --verify --deep --strict "$NEXT" || fail "复制后的暂存应用签名校验失败。"
next_id="$(/usr/bin/stat -f '%d:%i' "$NEXT")"
require_closed
[[ -z "$SOURCE_ID" || "$(/usr/bin/stat -f '%d:%i:%m:%c:%z' "$APP/Contents/Resources/app.asar")" == "$SOURCE_ID" ]] ||
  fail "暂存期间应用已变更，请重新运行安装器。"

# Keep the original on the same volume until the new bundle passes verification.
/bin/mv "$APP" "$BACKUP"
/bin/mv "$NEXT" "$APP" || fail "切换失败。"
/usr/bin/codesign --verify --deep --strict "$APP" || fail "安装后签名核验失败。"
installed=1
echo "安装完成。"
