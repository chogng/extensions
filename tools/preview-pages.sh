#!/usr/bin/env bash

set -euo pipefail

usage() {
  cat <<'EOF'
用法：
  ./tools/preview-pages.sh [--port <port>]

环境变量：
  MARKETPLACE_PREVIEW_PORT  默认端口（默认：4173）
EOF
}

port="${MARKETPLACE_PREVIEW_PORT:-4173}"

while (($# > 0)); do
  case "$1" in
    --port)
      if (($# < 2)); then
        echo "--port 需要一个端口号" >&2
        exit 2
      fi
      port="$2"
      shift 2
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      echo "未知参数：$1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ ! "$port" =~ ^[0-9]+$ ]] || ((port < 1 || port > 65535)); then
  echo "端口必须是 1 到 65535 之间的整数：$port" >&2
  exit 2
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "本地预览需要 Python 3（用于提供静态 HTTP 服务）。" >&2
  exit 1
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "本地预览需要 npm（用于编译 TypeScript 页面资源）。" >&2
  exit 1
fi

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repository_root="$(cd -- "$script_dir/.." && pwd)"
preview_root="$(mktemp -d "${TMPDIR:-/tmp}/marketplace-preview.XXXXXX")"
key_root="$preview_root/keys"
trusted_root="$preview_root/trusted-root.json"
distribution_root="$preview_root/dist"
metadata_version="$(date +%s)"

cleanup() {
  rm -rf -- "$preview_root"
}
trap cleanup EXIT INT TERM

cd -- "$repository_root"

echo "[1/5] 构建网页资源"
npm ci --ignore-scripts --cache "$preview_root/npm-cache"
npm run build:web

echo "[2/5] 验证仓库"
cargo run --locked -p marketplace-tool -- validate "$repository_root"

echo "[3/5] 创建临时 TUF 密钥"
cargo run --locked -p marketplace-tool -- init-keys "$key_root" "$trusted_root"

echo "[4/5] 构建 Pages 分发目录"
cargo run --locked -p marketplace-tool -- build \
  "$repository_root" "$key_root" "$trusted_root" "$distribution_root" "$metadata_version"

echo "[5/5] 验证 Pages 分发目录"
cargo run --locked -p marketplace-tool -- verify \
  "$repository_root" "$distribution_root" "$trusted_root"

echo
echo "本地预览已准备完成：http://127.0.0.1:$port/"
echo "预览的是刚刚通过验证的完整 Pages 产物。按 Ctrl-C 停止并清理临时文件。"

python3 -m http.server "$port" \
  --bind 127.0.0.1 \
  --directory "$distribution_root"
