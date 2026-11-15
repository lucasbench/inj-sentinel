' Runs the FC2-TREND evaluator without a console window (Task Scheduler).
' Appends output to logs\fc2_trend.log. Research only: no orders.
' The Hyperliquid funding step (INJ BNB SUI) feeds the dashboard's funding
' comparison. FC4 is a dry-run variant of FC3 (no orders). Both run before
' FC3 so the task's exit code is still FC3's.
Set shell = CreateObject("WScript.Shell")
root = "C:\Users\miche\inj-sentinel"
command = "cmd.exe /c cd /d """ & root & """ && echo ==== %DATE% %TIME% >> logs\fc2_trend.log && " & _
          ".venv\Scripts\python.exe strategy_lab\research\fc2_trend.py --update >> logs\fc2_trend.log 2>&1 & " & _
          ".venv\Scripts\python.exe strategy_lab\collectors\injective_funding.py --symbols BTC ETH INJ BNB SUI >> logs\fc2_trend.log 2>&1 & " & _
          ".venv\Scripts\python.exe strategy_lab\collectors\market_history.py --symbols INJ BNB SUI --no-candles >> logs\funding_compare.log 2>&1 & " & _
          ".venv\Scripts\python.exe strategy_lab\carry\fc4_carry.py >> logs\fc4_carry.log 2>&1 & " & _
          ".venv\Scripts\python.exe strategy_lab\carry\fc3_carry.py >> logs\fc3_carry.log 2>&1 && " & _
          ".venv\Scripts\python.exe strategy_lab\carry\fc3_testnet.py --broadcast >> logs\fc3_testnet.log 2>&1"
exitCode = shell.Run(command, 0, True)
WScript.Quit exitCode
