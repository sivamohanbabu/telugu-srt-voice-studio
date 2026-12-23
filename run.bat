@echo off
title SwaraSRT - Telugu SRT to Voice Studio
echo Starting SwaraSRT at http://127.0.0.1:8000 ...
start "" "http://127.0.0.1:8000"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
