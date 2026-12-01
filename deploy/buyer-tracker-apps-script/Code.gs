const TRACKER_HEADER = ['Telegram username', 'Report type', 'Report', 'Status', 'Reported on'];
const LEGACY_INBOX_HEADER = ['Submission ID', 'Received at', 'Telegram username', 'Report type', 'Report', 'Review status'];
const INBOX_HEADER = [...LEGACY_INBOX_HEADER, 'Report name', 'Drive photo ID'];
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
  // Append columns without rewriting or deleting older submissions.
  checkHeader_(inbox, 1, LEGACY_INBOX_HEADER);
  if (inbox.getMaxColumns() < INBOX_HEADER.length) inbox.insertColumnsAfter(inbox.getMaxColumns(), INBOX_HEADER.length-inbox.getMaxColumns());
  const extra = inbox.getRange(1, 7, 1, 2).getDisplayValues()[0];
  if (extra.every(value => !value)) inbox.getRange(1, 7, 1, 2).setValues([INBOX_HEADER.slice(6)]);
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
  const folder = photoFolder_();
  if (folder.getSharingAccess() !== DriveApp.Access.PRIVATE) throw new Error('Use a private Drive folder; public/domain sharing is not allowed.');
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
    const header = tracker.getRange(3, 1, 1, Math.min(tracker.getMaxColumns(), 8)).getDisplayValues()[0];
    // Old exporters clear B2 but do not clear extra columns: ignore stale photos/notes after rollback.
    const modern = tracker.getRange(2, 2, 1, 1).getDisplayValues()[0][0] === 'reviewed_photos_v1';
    const width = modern && header[7] === 'Photo URL' ? 8 : header[5] === 'Submission ID' ? 6 : 5;
    const rows = tracker.getLastRow() > 3
      ? tracker.getRange(4, 1, tracker.getLastRow() - 3, width).getDisplayValues() : [];
    for (const row of rows) {
      if (row[0].trim().toLowerCase() !== key) continue;
      const photo = typeof row[7] === 'string' && /^https:\/\/res\.cloudinary\.com\/[^/]+\/image\/upload\//.test(row[7]) ? row[7] : '';
      published.push({type: row[1], title: row[2], status: row[3], date: row[4], note: row[6] || '', photo});
      if (row[5]) publishedIds.add(row[5].toLowerCase());
    }
  }

  if (inbox && inbox.getLastRow() > 1) {
    checkHeader_(inbox, 1, LEGACY_INBOX_HEADER);
    const width = Math.min(inbox.getMaxColumns(), INBOX_HEADER.length);
    const rows = inbox.getRange(2, 1, inbox.getLastRow() - 1, width).getDisplayValues();
    const submissions = new Set();
    for (const [id, date, buyer, type, , status, reportName] of rows) {
      const receipt = id.toLowerCase();
      if (!receipt || buyer.trim().toLowerCase() !== key || status !== 'Needs review'
          || !['Missing item', 'Refund follow-up'].includes(type)
          || publishedIds.has(receipt) || submissions.has(receipt)) continue;
      submissions.add(receipt);
      published.push({type, title: reportName || 'Report received', status: 'Awaiting review · We’ll contact you or post an update',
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
  const reportName = typeof input.reportName === 'string' ? input.reportName.trim() : '';
  if (!/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i.test(id) || !description || description.length > 1000 || !reportName || reportName.length > 120) {
    throw new Error('Enter a public report name (up to 120 characters) and private description (up to 1,000).');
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
      let fileId = '';
      if (input.photo) {
        const photo = input.photo;
        if (!['image/jpeg','image/png'].includes(photo.mime) || typeof photo.data !== 'string' || photo.data.length > 2796204) throw new Error('Choose one JPG or PNG up to 2 MB.');
        const bytes = Utilities.base64Decode(photo.data);
        const signature = bytes.slice(0,8).map(value => value & 255);
        const jpg = signature[0]===255 && signature[1]===216 && signature[2]===255;
        const png = signature.join(',')==='137,80,78,71,13,10,26,10';
        if (!bytes.length || bytes.length>2097152 || !(photo.mime==='image/jpeg'?jpg:png)) throw new Error('The photo content must be a JPG or PNG up to 2 MB.');
        const folder=photoFolder_();
        if (folder.getSharingAccess()!==DriveApp.Access.PRIVATE) throw new Error('Photo storage is not private. Please contact staff.');
        const blob=Utilities.newBlob(bytes,photo.mime,id+(jpg?'.jpg':'.png'));
        fileId=folder.createFile(blob).getId();
      }
      // Force literal text, even if the first character could start a formula.
      inbox.appendRow([id, new Date(), username, type, "'" + description, 'Needs review', "'"+reportName, fileId]);
      SpreadsheetApp.flush();
    }
    return {received: true};
  } finally {
    lock.releaseLock();
  }
}

function photoFolder_() {
  const id=PropertiesService.getScriptProperties().getProperty('TRACKER_DRIVE_FOLDER_ID');
  if (!id) throw new Error('The private photo folder needs to be configured.');
  return DriveApp.getFolderById(id);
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
