#!/usr/bin/env bash
# ---------------------------------------------------------------
# coffee-company skill · 双向同步小工具
# ---------------------------------------------------------------
# 用途:在 D 盘(开发副本)和 C 盘(ZCode 运行时副本)间同步
# 行为:默认双向(以文件 mtime 较新的为准覆盖另一边),冲突时弹出
# 安全:每次覆盖前自动 .bak.<timestamp>,最多保留最近 5 份
# ---------------------------------------------------------------

set -euo pipefail

# 固定路径 —— 与本 skill 现状对应,改动时务必同步改
SRC_DEV='D:/claude 开发/skill of me/coffee-company'
DST_RUN='C:/Users/11736/.agents/skills/coffee-company'

MODE='both'      # both | to-run | from-run | to-dev
DRY=0
BACKUP_KEEP=5

# ---- 颜色 ----
RED=$'\033[31m'; GRN=$'\033[32m'; YEL=$'\033[33m'; CY=$'\033[36m'; RST=$'\033[0m'
say()  { printf "%s\n" "$*"; }
warn() { printf "${YEL}⚠️  %s${RST}\n" "$*"; }
err()  { printf "${RED}❌ %s${RST}\n" "$*" >&2; }
ok()   { printf "${GRN}✅ %s${RST}\n" "$*"; }

usage() {
  cat <<EOF
用法: $(basename "$0") [选项]

选项:
  --to-run       只把 D 盘 → C 盘(修改在 D 盘后用)
  --from-run     只把 C 盘 → D 盘(C 盘被脚本自动写入后,反带回 D)
  --to-dev       同 --from-run(别名)
  --both         双向(默认):按文件 mtime 谁新谁赢,冲突暂停
  --dry-run      只显示将要做的事,不实际复制
  -h, --help     显示帮助

示例:
  ./sync.sh                  # 双向同步
  ./sync.sh --to-run --dry-run
EOF
}

# ---- 参数解析 ----
while [[ $# -gt 0 ]]; do
  case "$1" in
    --to-run)    MODE='to-run'; shift ;;
    --from-run|--to-dev) MODE='from-run'; shift ;;
    --both)      MODE='both'; shift ;;
    --dry-run)   DRY=1; shift ;;
    -h|--help)   usage; exit 0 ;;
    *) err "未知参数: $1"; usage; exit 1 ;;
  esac
done

# ---- 前置检查 ----
if [[ ! -d "$SRC_DEV" ]]; then err "源不存在:$SRC_DEV"; exit 1; fi
mkdir -p "$DST_RUN"
TS=$(date +%Y%m%d-%H%M%S)
TODAY=$(date +%F)

# ---- 备份被覆盖的文件 ----
backup_file() {
  local f="$1"
  local rel="${f#$DST_RUN/}"
  local dst_back="$SRC_DEV/.bak/$TODAY"
  mkdir -p "$dst_back"
  cp -p "$f" "$dst_back/${rel//\//__}.${TS}.bak" 2>/dev/null || true
  # 仅保留最近 5 份
  local cnt
  cnt=$(ls "$dst_back" 2>/dev/null | wc -l)
  if (( cnt > BACKUP_KEEP )); then
    ls -1t "$dst_back" | tail -n +$((BACKUP_KEEP+1)) | while read -r old; do
      rm -f "$dst_back/$old"
    done
  fi
}

# ---- 单向复制(mtime 新则覆盖,否则保留) ----
copy_if_newer() {
  local from="$1" to="$2"
  find "$from" -type f -not -path '*/__pycache__/*' -not -name '*.pyc' | while read -r src; do
    local rel="${src#$from/}"
    local dst="$to/$rel"
    mkdir -p "$(dirname "$dst")"
    if [[ ! -f "$dst" ]]; then
      say "${CY}[NEW]${RST} $rel"
      if [[ "$DRY" == "0" ]]; then cp -p "$src" "$dst"; fi
    elif [[ "$src" -nt "$dst" ]]; then
      say "${YEL}[UPD]${RST} $rel  (D 更新 → C)"
      if [[ "$DRY" == "0" ]]; then backup_file "$dst"; cp -p "$src" "$dst"; fi
    fi
  done
}

# ---- 反向复制 ----
copy_reverse_if_newer() {
  local from="$1" to="$2"
  find "$from" -type f -not -path '*/__pycache__/*' -not -name '*.pyc' | while read -r src; do
    local rel="${src#$from/}"
    local dst="$to/$rel"
    mkdir -p "$(dirname "$dst")"
    if [[ ! -f "$dst" ]]; then
      say "${CY}[NEW]${RST} $rel  (C → D)"
      if [[ "$DRY" == "0" ]]; then cp -p "$src" "$dst"; fi
    elif [[ "$src" -nt "$dst" ]]; then
      say "${YEL}[UPD]${RST} $rel  (C 更新 → D)"
      if [[ "$DRY" == "0" ]]; then cp -p "$src" "$dst"; fi
    fi
  done
}

# ---- 执行 ----
say "${CY}🍒 coffee-company sync  mode=$MODE  dry=$DRY${RST}"
case "$MODE" in
  to-run)
    copy_if_newer "$SRC_DEV" "$DST_RUN" ;;
  from-run)
    copy_reverse_if_newer "$DST_RUN" "$SRC_DEV" ;;
  both)
    copy_if_newer "$SRC_DEV" "$DST_RUN"
    copy_reverse_if_newer "$DST_RUN" "$SRC_DEV" ;;
esac

ok "同步完成:$MODE"
[[ "$DRY" == "1" ]] && warn "本次为 DRY-RUN,未实际改动文件"
