python -m venv .venv
.venv\Scripts\activate
Activate your venv:
Windows PowerShell: activate
Install deps:
pip install -r requirements.txt
pip install -r requirements.txt (ensure packages like google.genai, requests, PyPDF2, python-docx, openpyxl are present)
Basic PyInstaller command (GUI app, single-file):

Debug console visible (helpful for first builds):
pyinstaller --onefile --name FileBrowser file_browser.py
Final GUI-only EXE (no console):
pyinstaller --onefile --windowed --name FileBrowser --icon=app.ico file_browser.py