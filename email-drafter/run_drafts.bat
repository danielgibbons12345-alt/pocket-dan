@echo off
REM Double-click to draft replies for unread mail from the last 2 days.
cd /d "%~dp0"
python draft_replies.py %*
pause
