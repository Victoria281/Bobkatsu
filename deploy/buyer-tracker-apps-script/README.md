# Buyer dashboard in Google Apps Script

The Apps Script project is bound to the tracker spreadsheet. Buyers open the deployed Google Apps Script URL. Keep the workbook itself private. Google Sheets does not run custom sidebars for anonymous or read-only viewers.

1. Open the dedicated tracker spreadsheet and choose **Extensions → Apps Script**.
2. Paste `Code.gs` into the script editor. Add an HTML file named `Index` and paste `Index.html` into it.
3. As the spreadsheet owner, run `setupBuyerDashboard_` once and authorize it. This creates and protects **Buyer submissions**.
4. Choose **Deploy → New deployment → Web app**. Set **Execute as** to yourself and **Who has access** to **Anyone** if your Google account permits it. Open the deployment URL in a private browser window and verify lookup and a test submission before sharing that URL.
5. In the private workbook, review new rows in **Buyer submissions**. These are unverified buyer submissions. To publish an update, process the report in Bobkatsu and give it a public label. The existing Bobkatsu exporter writes approved updates to **Buyer tracker export**. It leaves the submissions tab alone.

Public username lookup returns only the fields Bobkatsu exported for that exact username. New submissions are private, cannot edit existing records, and do not publish automatically. Google Apps Script runs the dashboard and form. Buyer requests do not call Render.

The buyer lookup shows a generic **Report received · Awaiting review** status as soon as a submission is saved. The report description remains private. When Bobkatsu publishes the linked update, that update replaces the pending entry after the next export. Update your Apps Script deployment to a new version after replacing its files.
