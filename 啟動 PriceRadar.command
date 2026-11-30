#!/bin/zsh
cd "$(dirname "$0")" || exit 1
if [[ ! -f web/dist/index.html ]]; then
  (cd web && npm ci && npm run build) || exit 1
fi
echo "正在啟動 價變雷達 · PriceRadar (http://127.0.0.1:8789)..."
(sleep 2 && open "http://127.0.0.1:8789") &
if [ -x "./.venv/bin/python" ]; then
  ./.venv/bin/python server/app.py --port 8789
elif [ -x "../indie-dev-radar/.venv/bin/python" ]; then
  ../indie-dev-radar/.venv/bin/python server/app.py --port 8789
else
  python3 server/app.py --port 8789
fi
