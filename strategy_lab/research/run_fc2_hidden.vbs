' Runs the FC2-TREND evaluator without a console window (Task Scheduler).
' Appends output to logs\fc2_trend.log. Research only: no orders.
Set shell = CreateObject("WScript.Shell")
root = "C:\Users\miche\inj-sentinel"
command = "cmd.exe /c cd /d """ & root & """ && echo ==== %DATE% %TIME% >> logs\fc2_trend.log && " & _
          ".venv\Scripts\python.exe strategy_lab\research\fc2_trend.py --update >> logs\fc2_trend.log 2>&1 & " & _
          ".venv\Scripts\python.exe strategy_lab\collectors\injective_funding.py --symbols BTC ETH INJ BNB SUI >> logs\fc2_trend.log 2>&1 & " & _
          ".venv\Scripts\python.exe strategy_lab\carry\fc3_carry.py >> logs\fc3_carry.log 2>&1 && " & _
          ".venv\Scripts\python.exe strategy_lab\carry\fc3_testnet.py --broadcast >> logs\fc3_testnet.log 2>&1"
exitCode = shell.Run(command, 0, True)
WScript.Quit exitCode
