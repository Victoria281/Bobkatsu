const TRACKER_HEADER = ['Telegram username', 'Report type', 'Report', 'Status', 'Reported on'];
const INBOX_HEADER = ['Submission ID', 'Received at', 'Telegram username', 'Report type', 'Report', 'Review status'];
const INBOX_NAME = 'Buyer submissions';

// Run this once as the spreadsheet owner from the bound Apps Script editor.
function setupBuyerDashboard_() {
  const sheet = SpreadsheetApp.getActiveSpreadsheet();
  if (!sheet) throw new Error('Open Apps Script from the tracker spreadsheet.');
  const inbox = sheet.getSheetByName(INBOX_NAME) || sheet.insertSheet(INBOX_NAME);
  if (!inbox.getLastRow()) {
    inbox.getRange(1, 1, 1, INBOX_HEADER.length).setValues([INBOX_HEADER]);
    inbox.setFrozenRows(1);
  }
  checkHeader_(inbox, 1, INBOX_HEADER);
  const protection = inbox.getProtections(SpreadsheetApp.ProtectionType.SHEET)
    .find(rule => rule.getDescription() === 'Buyer dashboard inbox') || inbox.protect();
  protection.setDescription('Buyer dashboard inbox').setWarningOnly(false);
  protection.setUnprotectedRanges([]);
  const owner = Session.getEffectiveUser();
  protection.addEditor(owner);
  protection.removeEditors(protection.getEditors().filter(editor => editor.getEmail() !== owner.getEmail()));
  if (protection.canDomainEdit()) protection.setDomainEdit(false);
  PropertiesService.getScriptProperties().setProperty('BUYER_TRACKER_SHEET_ID', sheet.getId());
}

function doGet() {
  return HtmlService.createHtmlOutputFromFile('Index').setTitle('Oshikatsu World · Buyer dashboard')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

function lookupReports(username) {
  const key = username_(username);
  const book = workbook_();
  const tracker = book.getSheetByName('Buyer tracker export');
  const inbox = book.getSheetByName(INBOX_NAME);
  const published = [];
  const publishedIds = new Set();

  if (tracker) {
    checkHeader_(tracker, 3, TRACKER_HEADER);
    const width = tracker.getMaxColumns() > TRACKER_HEADER.length &&
      tracker.getRange(3, 6, 1, 1).getDisplayValues()[0][0] === 'Submission ID' ? 6 : 5;
    const rows = tracker.getLastRow() > 3
      ? tracker.getRange(4, 1, tracker.getLastRow() - 3, width).getDisplayValues() : [];
    for (const row of rows) {
      if (row[0].trim().toLowerCase() !== key) continue;
      published.push({type: row[1], title: row[2], status: row[3], date: row[4]});
      if (row[5]) publishedIds.add(row[5].toLowerCase());
    }
  }

  if (inbox && inbox.getLastRow() > 1) {
    checkHeader_(inbox, 1, INBOX_HEADER);
    const rows = inbox.getRange(2, 1, inbox.getLastRow() - 1, INBOX_HEADER.length).getDisplayValues();
    const submissions = new Set();
    for (const [id, date, buyer, type, , status] of rows) {
      const receipt = id.toLowerCase();
      if (!receipt || buyer.trim().toLowerCase() !== key || status !== 'Needs review'
          || !['Missing item', 'Refund follow-up'].includes(type)
          || publishedIds.has(receipt) || submissions.has(receipt)) continue;
      submissions.add(receipt);
      published.push({type, title: 'Report received', status: 'Awaiting review · We’ll contact you or post an update',
                      date: date.split(' ')[0]});
    }
  }
  return published;
}

function submitBuyerReport(input) {
  if (!input || input.website) throw new Error('This report could not be submitted.');
  const username = username_(input.username);
  const type = input.type;
  if (!['Missing item', 'Refund follow-up'].includes(type)) throw new Error('Choose a report type.');
  const id = String(input.id || '');
  const description = typeof input.description === 'string' ? input.description.trim() : '';
  if (!/^[a-f0-9-]{36}$/i.test(id) || !description || description.length > 1000) {
    throw new Error('Enter a report of 1–1,000 characters.');
  }
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const inbox = workbook_().getSheetByName(INBOX_NAME);
    if (!inbox) throw new Error('The report inbox is being set up.');
    checkHeader_(inbox, 1, INBOX_HEADER);
    const lastRow = inbox.getLastRow();
    const prior = lastRow > 1 && inbox.getRange(2, 1, lastRow - 1, 1).createTextFinder(id).matchEntireCell(true).findNext();
    if (!prior) {
      // Force literal text, even if the first character could start a formula.
      inbox.appendRow([id, new Date(), username, type, "'" + description, 'Needs review']);
      SpreadsheetApp.flush();
    }
    return {received: true};
  } finally {
    lock.releaseLock();
  }
}

function workbook_() {
  const id = PropertiesService.getScriptProperties().getProperty('BUYER_TRACKER_SHEET_ID');
  if (!id) throw new Error('The buyer dashboard is being set up.');
  return SpreadsheetApp.openById(id);
}

function checkHeader_(sheet, row, expected) {
  const actual = sheet.getRange(row, 1, 1, expected.length).getDisplayValues()[0];
  if (expected.some((value, index) => actual[index] !== value)) {
    throw new Error('The tracker layout needs attention. Please try again later.');
  }
}

function username_(value) {
  const username = typeof value === 'string' ? value.trim().replace(/^@/, '').toLowerCase() : '';
  if (!/^[a-z0-9_.]{3,64}$/.test(username)) throw new Error('Enter a valid Telegram username.');
  return username;
}
