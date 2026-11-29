"""Chunked operational records stored as literal JSON in the business spreadsheet."""
import hashlib
import json

NAMESPACES = {'jobs', 'buyer_sync', 'contacts', 'import_preferences'}
TABLE = 'Remote_Operations'


def records(db, namespace, key=None):
    if namespace not in NAMESPACES:
        raise ValueError('Invalid operational namespace')
    groups = {}
    for row in db[TABLE]:
        if row['namespace'] == namespace and (key is None or row['key'] == str(key)):
            groups.setdefault(row['key'], []).append(row)
    result = []
    for record_key, parts in groups.items():
        parts.sort(key=lambda row: row['part'])
        count = parts[0]['count']
        if count != len(parts) or [p['part'] for p in parts] != list(range(count)) or any(p['count'] != count or p['checksum'] != parts[0]['checksum'] for p in parts):
            raise ValueError('Remote operational record is incomplete; restore it before resuming imports')
        serialized = ''.join(p['data'] for p in parts)
        if hashlib.sha256(serialized.encode('utf-8')).hexdigest() != parts[0]['checksum']:
            raise ValueError('Remote operational record checksum failed; restore it before resuming imports')
        result.append(json.loads(serialized))
    return result


def get_record(db, namespace, key):
    found = records(db, namespace, key)
    return found[0] if found else None


def put_record(db, namespace, key, value):
    if namespace not in NAMESPACES:
        raise ValueError('Invalid operational namespace')
    key = str(key)
    serialized = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    checksum = hashlib.sha256(serialized.encode('utf-8')).hexdigest()
    current = [r for r in db[TABLE] if r['namespace'] == namespace and r['key'] == key]
    if current and all(r['checksum'] == checksum for r in current):
        # Validate existing chunks before treating this write as a no-op.
        get_record(db, namespace, key)
        return value
    prefix = hashlib.sha256((namespace+'\0'+key).encode()).hexdigest()[:28]
    # Even heavily escaped control characters fit within the Sheets cell limit.
    pieces = [serialized[i:i+5000] for i in range(0, len(serialized), 5000)]
    db[TABLE] = [r for r in db[TABLE] if not (r['namespace'] == namespace and r['key'] == key)]
    db[TABLE].extend({'id':f'{prefix}:{i}', 'revision':1, 'namespace':namespace, 'key':key,
                      'part':i, 'count':len(pieces), 'checksum':checksum, 'data':piece}
                     for i,piece in enumerate(pieces))
    return value
