#!/bin/bash
# 只需執行一次，由你本人在終端機執行。金鑰自動產生並直接存進 Cloudflare，不會顯示。可以重跑（等於換新密碼與金鑰，FB 和 Threads 要重新連接）。
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
W="npx -y wrangler@4.177.0"

echo "1/3 登入 Cloudflare（已登入會略過，否則瀏覽器會打開，按同意）"
$W whoami 2>/dev/null | grep -q "Account ID" || $W login

echo "2/3 設定發文網頁的登入密碼，至少 12 個字。輸入時不會顯示，請存進你的密碼管理工具"
while true; do
  read -r -s -p "密碼：" P1; echo
  read -r -s -p "再輸入一次：" P2; echo
  if [ "$P1" != "$P2" ]; then echo "兩次不一樣，再來一次"; elif [ ${#P1} -lt 12 ]; then echo "太短，至少 12 個字"; else break; fi
done

echo "3/3 部署網頁"
umask 077
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
P1="$P1" S=$(openssl rand -hex 32) python3 -c 'import json,os; print(json.dumps({"LOGIN_PASSWORD": os.environ["P1"], "SESSION_KEY": os.environ["S"]}))' > "$TMP/s.json"
$W deploy --secrets-file "$TMP/s.json" | tee "$TMP/log"
rm -f "$TMP/s.json"
DESK_URL=$(grep -Eo 'https://usstock24-desk\.[a-z0-9-]+\.workers\.dev' "$TMP/log" | head -1)
[ -n "$DESK_URL" ] || { echo "沒有拿到網址，請把上面的訊息給 Claude 看"; exit 1; }
echo
echo "完成。網址：$DESK_URL"
echo "回到 Claude 說「部署好了」。"
