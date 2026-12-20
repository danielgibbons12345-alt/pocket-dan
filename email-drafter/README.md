# Email drafter

Reads your Outlook inbox and saves a reply **draft** for each email that needs one. It never sends anything: you review each draft in Drafts and send it yourself.

## Why it works when the Claude for Outlook add-in is blocked
The script uses no add-in, no Microsoft 365 app registration and no admin consent. It drives the **classic Outlook desktop app** that's already signed in on your Windows PC, through Windows COM automation (the same thing Excel macros use). It reads each new email, sends that one email to the Claude API, and saves the reply into your Drafts folder.

## One-time setup (Windows)
1. Install Python from python.org, or from the Microsoft Store if installs are locked down.
2. `pip install pywin32 anthropic`
3. Get an API key from https://platform.claude.com, then run `setx ANTHROPIC_API_KEY "sk-ant-..."` and open a new terminal. (If you have the `ant` CLI, `ant auth login` works instead.)
4. Edit `my_style.txt` with your name, role, tone and rules.

## Run it
Keep classic Outlook open, then run:

```
python draft_replies.py --dry-run     # preview in the terminal first
python draft_replies.py               # unread mail from the last 2 days, saved as drafts
python draft_replies.py --days 7 --max 50 --include-read --reply-all
```

You can also double-click `run_drafts.bat`. Emails that get a draft are tagged with the category **AI draft ready**. Anything already handled is listed in `processed_ids.json`, so reruns skip it. Delete that file to start over.

To run it automatically, use Windows Task Scheduler: create a task that runs `run_drafts.bat`, for example hourly.

## Things to know
- It needs **classic** Outlook. The "new Outlook" toggle has no COM support. Turn the toggle off, or use Outlook on the web with a different approach.
- Outlook may show a security prompt saying "a program is trying to access email". Click Allow. If your antivirus is out of date, the prompt appears more often.
- **Check your employer's policy.** Each email body goes to Anthropic's API, which sits outside your company. If the add-in was blocked for data-protection reasons, this may break the same rule, so ask IT or your manager before using it on confidential mail.
- Placeholders like `[confirm date]` mark the places where Claude didn't know something. Fill them in before you send.
