' Hourly INJ spot/perp book sample for FC3-CARRY (Task Scheduler, no window).
' Dry run only: reads public order books, writes to the research DB. No orders.
Set shell = CreateObject("WScript.Shell")
root = "C:\Users\miche\inj-sentinel"
command = "cmd.exe /c cd /d """ & root & """ && " & _
          ".venv\Scripts\python.exe strategy_lab\carry\fc3_carry.py --sample >> logs\fc3_sample.log 2>&1"
exitCode = shell.Run(command, 0, True)
WScript.Quit exitCode
