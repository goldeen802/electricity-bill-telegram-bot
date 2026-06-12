' Launch the Telegram bill bot with NO window at all.
' wscript runs this silently; pythonw.exe (windowless Python) runs bot.py.
' Window style 0 = hidden, so nothing ever pops up on screen.
Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = scriptDir
sh.Run "pythonw.exe bot.py", 0, False
