' =========================================================
' GeminiSnip - Launcher 100% Invisibile (Senza finestra CMD)
' =========================================================
Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
batPath = scriptDir & "\avvia.bat"

Set WshShell = CreateObject("WScript.Shell")
' 0 = vbHide (nessun lampo o finestra CMD visibile)
WshShell.Run "cmd.exe /c """ & batPath & """", 0, False
