' Big-move alerts (Task Scheduler, no window). Reads public CoinGecko prices
' and sends a Telegram message when a coin moved 10% or more in an hour.
' Alerts only: no orders, no wallet key, no Sentinel database.
Set shell = CreateObject("WScript.Shell")
root = "C:\Users\miche\inj-sentinel"
command = "cmd.exe /c cd /d """ & root & """ && " & _
          ".venv\Scripts\python.exe strategy_lab\discovery\move_alerts.py >> logs\move_alerts.log 2>&1"
exitCode = shell.Run(command, 0, True)
WScript.Quit exitCode
