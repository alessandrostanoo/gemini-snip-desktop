# Gemini Snip Desktop

A Windows utility that sends a screenshot or selected clipboard text to Google Gemini when you press a shortcut. It can copy the reply to the clipboard or show it in a small overlay.

![Default keyboard shortcuts](docs/anteprima.png)

## Set up

Install Python on Windows and open PowerShell in the project directory. Create a virtual environment, install the dependencies and make a local configuration file.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item config.example.json config.json
```

Open `config.json` and set `gemini_keys` to a list containing your own Gemini API key. Set `modello_principale` to a model available to your account and review `modelli_fallback`. Start the utility with `.\.venv\Scripts\python.exe gemini_snip.py`.

## Keyboard reference

| Shortcut | Action |
| --- | --- |
| Alt+Q | Send a screenshot and copy the reply |
| Alt+W | Send clipboard text and copy the reply |
| Alt+A / Alt+E | Send a screenshot / clipboard text for the overlay |
| Alt+S | Show or hide the overlay |
| F12 | Exit |

## Configuration and data

The shortcuts, overlay appearance and screenshot-saving preference are configurable. Captured content is sent to Google's API when a request is made. Use sample text for the first run. If a request fails, check the configured model, key and API quota before retrying.

`gemini_snip.py` is the application. `config.example.json` contains the settings template. `avvia.bat` and `avvia.vbs` are optional Windows launchers. Personal configuration, logs and lock files are excluded from version control.
