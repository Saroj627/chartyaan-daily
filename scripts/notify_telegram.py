"""Send the result of the daily run to Telegram (TG_BOT_TOKEN, TG_CHAT_ID secrets). No secrets -> skip."""
import json, os, sys, urllib.parse, urllib.request

def main():
    tok, chat = os.environ.get("TG_BOT_TOKEN", "").strip(), os.environ.get("TG_CHAT_ID", "").strip()
    if not (tok and chat):
        print("Telegram secrets nahi hain -> skip"); return
    outdir = sys.argv[1]
    run = os.environ.get("RUN_URL", "")
    ok = os.environ.get("JOB_STATUS", "success") == "success"
    yt = os.path.join(outdir, "youtube.json")
    if ok and os.path.exists(yt):
        y = json.load(open(yt, encoding="utf-8"))
        if y.get("public_at"):
            head = f"✅ Chartyaan Daily ready\n🕔 {y['public_at']} pe apne aap PUBLIC hogi"
            foot = (f"Sab theek hai to kuch mat karo.\n🛑 Galti dikhe to {y['public_at']} se pehle: Studio link → Visibility → "
                    "Private → Save.")
        else:
            head = "✅ Chartyaan Daily ready (PRIVATE)"
            foot = "Dekh lo, theek ho to Studio me Public kar do."
        msg = f"{head}\n{y['title']}\n\n▶️ {y['url']}\n🛠 Studio: {y['studio']}\n\n{foot}"
    elif ok:
        msg = f"✅ Chartyaan Daily video ban gayi (YouTube upload abhi set nahi).\nDownload: {run}"
    else:
        msg = f"❌ Chartyaan Daily video FAIL hui.\nLog: {run}"
    data = urllib.parse.urlencode({"chat_id": chat, "text": msg, "disable_web_page_preview": "true"}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data=data, timeout=30).read()
    print("telegram sent")

if __name__ == "__main__":
    main()
