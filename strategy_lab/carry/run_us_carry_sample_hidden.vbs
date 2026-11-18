' Hourly EXP009 research sample (Task Scheduler, no window): Bitnomial funding
' plus Kraken spot / Bitnomial perp order-book costs, into the research DB.
' Public data only: no account, no keys, no orders, no Sentinel database.
Set shell = CreateObject("WScript.Shell")
root = "C:\Users\miche\inj-sentinel"
command = "cmd.exe /c cd /d """ & root & """ && " & _
          ".venv\Scripts\python.exe strategy_lab\collectors\bitnomial_funding.py >> logs\us_carry.log 2>&1 && " & _
          ".venv\Scripts\python.exe strategy_lab\carry\us_carry_sampler.py --sample >> logs\us_carry.log 2>&1"
exitCode = shell.Run(command, 0, True)
WScript.Quit exitCode
