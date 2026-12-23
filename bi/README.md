# Business intelligence

A Power BI report on the final tables, saved as text files so that changes can be reviewed.

- `powerbi/Hotel performance.SemanticModel/`: which tables it reads, how they join and how each measure is worked out.
- `powerbi/Hotel performance.Report/`: the pages and charts.

| Page | Shows |
|---|---|
| Profit and loss | sales, costs and profit for each hotel |
| Rooms over time | occupancy and RevPAR (room sales for each available room) by month |
| Groups of guests | when guests last stayed, what they spend and where they live |

It never reads names or email addresses.

## How to run

You need Power BI Desktop, which is free and only runs on Windows.

1. Open `powerbi/Hotel performance.pbip`.
2. When it asks for a login, choose **Database**. The user name is `postgres` and the password is your MotherDuck token. Power BI keeps it on your computer, not in these files.
3. Choose **Refresh**.

It reads dev. To read another environment, go to **Transform data > Edit parameters** and change `Database`.

## How to test

`make test` checks that every table, column and measure the report uses still exists. How it looks needs a person to open it.
