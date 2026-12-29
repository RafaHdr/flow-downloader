Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
launcherVbs = baseDir & "\flow-extension\launcher\iniciar_servidores_oculto.vbs"
shell.Run "wscript " & Chr(34) & launcherVbs & Chr(34), 0, False
