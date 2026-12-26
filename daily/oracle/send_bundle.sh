#!/usr/bin/env bash
# Chartyaan Daily — Oracle cron (Mon–Fri 4:10 PM IST): make today's bundle and push it to GitHub.
# The push starts the GitHub Actions workflow that renders + uploads the video.
# Token: ~/chartyaan_daily/.github_token (fine-grained, ONLY repo chartyaan-daily, Contents: read & write). chmod 600.
set -euo pipefail
cd "$(dirname "$0")"
REPO="Saroj627/chartyaan-daily"
TOKEN="$(tr -d '[:space:]' < .github_token)"
DAY="${1:-$(TZ=Asia/Kolkata date +%F)}"

OUT="$(/usr/bin/python3 make_bundle.py "$DAY")"            # prints: <path> <bytes> bytes {counts}
FILE="$(echo "$OUT" | awk '{print $1}')"
echo "$(date '+%F %T') $OUT"
if grep -q '"vcp_breakouts":0,"vcp_near":0,"ema":0' "$FILE" && grep -q '"momentum":0' "$FILE"; then
  echo "Aaj koi scan data nahi (chhutti?) -> skip"; exit 0
fi

if grep -q '"market_open":false' "$FILE"; then
  echo "$DAY ka candle nahi hai (chhutti, ya daily_store fail) -> video skip"; exit 0
fi

DEST="bundles/bundle_${DAY}.json"
API="https://api.github.com/repos/${REPO}/contents/${DEST}"
SHA="$(curl -s -H "Authorization: Bearer ${TOKEN}" "$API" | /usr/bin/python3 -c 'import sys,json; print(json.load(sys.stdin).get("sha",""))' 2>/dev/null || true)"
/usr/bin/python3 - "$FILE" "$DAY" "$SHA" > /tmp/chartyaan_put.json <<'EOF'
import base64, json, sys
f, day, sha = sys.argv[1], sys.argv[2], sys.argv[3]
body = {"message": f"bundle {day}", "content": base64.b64encode(open(f, "rb").read()).decode()}
if sha:
    body["sha"] = sha
print(json.dumps(body))
EOF
CODE="$(curl -s -o /tmp/chartyaan_put.out -w '%{http_code}' -X PUT -H "Authorization: Bearer ${TOKEN}" \
        -H "Accept: application/vnd.github+json" "$API" --data @/tmp/chartyaan_put.json)"
rm -f /tmp/chartyaan_put.json
echo "GitHub: HTTP $CODE"
[ "$CODE" = "200" ] || [ "$CODE" = "201" ]
