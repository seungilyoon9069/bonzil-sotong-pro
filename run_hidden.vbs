' 소통달력 PRO — 검은 창 없이 실행 (run_hidden.vbs)
' 실행.bat 이 이 파일을 부르면 파이썬(pythonw)을 숨김 상태로 띄우고 바로 끝난다.
Option Explicit

Dim fso, sh, base, py, cmd, ex
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
base = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = base

If Not fso.FileExists(base & "\app\main.py") Then
  MsgBox "app\main.py 를 찾지 못했습니다." & vbCrLf & "압축을 풀지 않고 실행했다면 폴더에 풀어서 다시 실행해 주세요.", 48, "소통달력 PRO"
  WScript.Quit 1
End If

py = ""
If fso.FileExists(base & "\.venv\Scripts\pythonw.exe") Then
  py = """" & base & "\.venv\Scripts\pythonw.exe"""
ElseIf fso.FileExists(base & "\.venv\Scripts\python.exe") Then
  py = """" & base & "\.venv\Scripts\python.exe"""
Else
  py = FindOnPath("pythonw.exe")
  If py = "" Then py = FindOnPath("python.exe")
End If

If py = "" Then
  MsgBox "파이썬을 찾지 못했습니다." & vbCrLf & vbCrLf & _
         "먼저 '설치.bat'을 실행해 주세요." & vbCrLf & _
         "파이썬이 없다면 python.org 에서 3.10 이상을 설치하고" & vbCrLf & _
         "'Add python.exe to PATH'를 체크하세요.", 48, "소통달력 PRO"
  WScript.Quit 1
End If

' 실행 전에 새 버전이 있으면 먼저 받아 둔다. (인터넷이 없거나 실패해도 그냥 실행)
On Error Resume Next
sh.Run py & " """ & base & "\app\updater.py""", 0, True
On Error GoTo 0
sh.Run py & " """ & base & "\app\main.py""", 0, False
WScript.Quit 0

Function FindOnPath(name)
  Dim p, line
  FindOnPath = ""
  On Error Resume Next
  Set p = sh.Exec("%comspec% /c where " & name)
  If Err.Number = 0 Then
    line = p.StdOut.ReadLine()
    If Not IsEmpty(line) And Len(Trim(line)) > 0 Then FindOnPath = """" & Trim(line) & """"
  End If
  Err.Clear
  On Error GoTo 0
End Function
