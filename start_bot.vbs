' Launch the Telegram bill bot with NO window at all.
' wscript runs this silently. We prefer the "pyw" launcher (installed on PATH by
' the Python installer regardless of the "Add to PATH" checkbox) and fall back
' to pythonw.exe. Window style 0 = hidden, so nothing ever pops up on screen.
Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = scriptDir

On Error Resume Next
sh.Run "pyw.exe bot.py", 0, False
If Err.Number <> 0 Then
    Err.Clear
    sh.Run "pythonw.exe bot.py", 0, False
End If
