"""Read an already publicly accessible BREAKDOWN; never writes to a source spreadsheet."""
import csv
import io
import re
import requests


def read_public_breakdown(spreadsheet_id):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,160}',spreadsheet_id):
        raise ValueError('Invalid spreadsheet ID')
    url=f'https://docs.google.com/spreadsheets/d/{spreadsheet_id}/gviz/tq'
    with requests.get(url,params={'tqx':'out:csv','sheet':'BREAKDOWN'},timeout=30,allow_redirects=False,stream=True) as response:
        if response.status_code!=200 or 'csv' not in response.headers.get('Content-Type','').lower():
            raise ValueError('Spreadsheet is not publicly readable. Share it with the configured service account as Viewer.')
        parts=[]
        size=0
        for chunk in response.iter_content(16384):
            size+=len(chunk)
            if size>10*1024*1024:
                raise ValueError('Public spreadsheet exceeds the 10 MB extraction limit. Use a mapped API source.')
            parts.append(chunk)
    text=b''.join(parts).decode('utf-8-sig')
    rows=list(csv.reader(io.StringIO(text)))
    return {'BREAKDOWN':rows}
