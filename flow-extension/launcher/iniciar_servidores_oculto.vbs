Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
rootDir = fso.GetParentFolderName(baseDir)
ytPythonW = fso.GetParentFolderName(rootDir) & "\yt-downloader\.venv\Scripts\pythonw.exe"

shell.CurrentDirectory = baseDir
If fso.FileExists(ytPythonW) Then
    shell.Run Chr(34) & ytPythonW & Chr(34) & " " & Chr(34) & baseDir & "\run_servers.py" & Chr(34) & " --restart", 0, False
Else
    shell.Run "pythonw " & Chr(34) & baseDir & "\run_servers.py" & Chr(34) & " --restart", 0, False
End If
