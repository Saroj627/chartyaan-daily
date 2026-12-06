"""
ONE-TIME, run by YOU on your PC (opens Google sign-in in the browser):

  pip install google-auth-oauthlib
  python scripts/youtube_auth.py path\\to\\client_secret.json

It saves the refresh token to youtube_refresh_token.txt (NOT printed on screen).
Copy that line into GitHub -> repo Settings -> Secrets -> Actions -> YT_REFRESH_TOKEN, then delete the file.
"""
import json, sys

def main():
    from google_auth_oauthlib.flow import InstalledAppFlow
    path = sys.argv[1]
    flow = InstalledAppFlow.from_client_secrets_file(path, scopes=["https://www.googleapis.com/auth/youtube.upload"])
    creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    open("youtube_refresh_token.txt", "w").write(creds.refresh_token)
    c = json.load(open(path))["installed"]
    print("✅ Done. Refresh token -> youtube_refresh_token.txt")
    print("GitHub Secrets me daalo:  YT_CLIENT_ID =", c["client_id"])
    print("                          YT_CLIENT_SECRET = (client_secret.json me 'client_secret')")
    print("                          YT_REFRESH_TOKEN = (youtube_refresh_token.txt ki line)")

if __name__ == "__main__":
    main()
