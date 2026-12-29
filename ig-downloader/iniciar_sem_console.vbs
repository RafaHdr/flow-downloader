Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = baseDir

pythonw = baseDir & "\.venv\Scripts\pythonw.exe"
If fso.FileExists(pythonw) Then
    shell.Run Chr(34) & pythonw & Chr(34) & " " & Chr(34) & baseDir & "\app.py" & Chr(34), 0, False
Else
    shell.Run "pythonw " & Chr(34) & baseDir & "\app.py" & Chr(34), 0, False
End If
