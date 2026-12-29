Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
rootDir = fso.GetParentFolderName(baseDir)
parentDir = fso.GetParentFolderName(rootDir)
ytPythonW = parentDir & "\yt-downloader\.venv\Scripts\pythonw.exe"
instalarBat = parentDir & "\INSTALAR.bat"

shell.CurrentDirectory = baseDir
If fso.FileExists(ytPythonW) Then
    shell.Run Chr(34) & ytPythonW & Chr(34) & " " & Chr(34) & baseDir & "\run_servers.py" & Chr(34) & " --restart", 0, False
ElseIf fso.FileExists(instalarBat) Then
    shell.Run "cmd /c " & Chr(34) & instalarBat & Chr(34), 1, False
Else
    On Error Resume Next
    shell.Run "pythonw " & Chr(34) & baseDir & "\run_servers.py" & Chr(34) & " --restart", 0, False
    If Err.Number <> 0 Then
        MsgBox "Python (.venv) ainda nao foi configurado. Execute INSTALAR.bat primeiro.", 48, "FlowDownloader"
    End If
End If
