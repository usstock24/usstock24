"""在本機跑發文網頁，用假的網站、Facebook 和 Threads 測試，不會真的發文。python3 -B desk/test_desk.py（--stay 測完不關，方便看畫面）"""
import base64, json, os, signal, subprocess, sys, tempfile, threading, time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

HERE, TPE = Path(__file__).resolve().parent, timezone(timedelta(hours=8))
seen, mode, clip = [], {'fail': ''}, os.urandom(2_500_000)
now = datetime.now(TPE)
D = lambda n: (now - timedelta(days=n)).date().isoformat()


def day(date, hour, vid, fb=True, ahead=False):
    slot = f'{date}T{hour:02d}:00:00+08:00'
    post = lambda k: {'body': f'{k}內文 a&b', 'question': f'{k}問題？', 'topic': '台股', 'answer': {'text': f'{k}答案'}}
    pub = (now + timedelta(hours=1) if ahead else datetime.fromisoformat(slot)).astimezone(timezone.utc).isoformat()
    return ({'date': date, 'slot': slot, 'kind': 'daily', 'series': '台股', 'title': '標題' + vid, 'posts': [post('重點')], 'greeting': '🎆 新年快樂', **({'facebook': '粉專內文'} if fb else {})},
            {'slot': slot, 'video': f'videos/{date}-{hour:02d}00.mp4', 'youtube': {'id': vid, 'url': 'https://youtube.com/shorts/' + vid, 'publishAt': pub}})


rows = [day(D(1), 8, 'short-a'), day(D(1), 14, 'short-b'), day(D(2), 8, 'short-c'), day(D(2), 14, 'short-d'), day(D(3), 14, 'short-e'), day(D(0), 0, 'short-f', ahead=True), day(D(30), 8, 'short-old')]
data = {'threads': {'drafts': [r[0] for r in rows]}, 'reports': {'reports': [r[1] for r in rows]},
        'longform': {'videos': [{'date': D(n), 'series': s, 'publishAt': f'{D(n)}T07:30:00+08:00', 'youtube': {'url': f'https://youtu.be/{s[-2:]}{D(n)}'}} for n in range(5) for s in ('美股收盤總整理', '美股一週回顧')]}}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def out(self, d, code=200, kind='application/json'):
        b = d if isinstance(d, bytes) else json.dumps(d).encode()
        self.send_response(code); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}; p = u.path
        if p.startswith('/data/'): return self.out(data[p[6:-5]])
        if p.startswith('/videos/'): return self.out(clip, kind='video/mp4') if mode['fail'] != 'video' else self.out({}, 404)
        if p == '/oembed': return self.out({}, 403 if mode['fail'] == 'private' else 200)
        if p == '/g/oauth/access_token': return self.out({'access_token': 'LONG'})
        if p == '/g/me/accounts':
            pages = [{'id': '1', 'name': '資安急診室', 'access_token': 'BAD'}, {'id': '2', 'name': '美股觀測站 24H', 'access_token': 'PAGETOKEN'}]
            return self.out({'data': pages[:1] if mode['fail'] == 'page' else pages})
        if p == '/t/access_token': return self.out({'access_token': 'THTOKEN', 'expires_in': 5184000})
        if p == '/t/v1.0/me': return self.out({'id': '5', 'username': 'usstock24h' if q['access_token'] == 'THTOKEN' else 'someone'})
        if p.startswith('/t/v1.0/'):
            assert q['access_token'] == 'THTOKEN'
            return self.out({'permalink': 'https://www.threads.com/p/1'} if q['fields'] == 'permalink' else {'status': 'FINISHED'})
        assert q['access_token'] == 'PAGETOKEN'
        self.out({'status': {'video_status': 'ready', 'publishing_phase': {'status': 'complete', 'publish_status': 'published'}}})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        if self.path.startswith('/push/'): pushed.append((self.path[6:], dict(self.headers), raw)); return self.out({}, mode.get('push', 201))
        if self.path.startswith('/up/'):
            seen.append(('up', raw == clip, self.headers['Authorization'])); return self.out({'success': True})
        d = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
        err = lambda: self.out({'error': {'message': 'no access_token=THTOKEN x', 'code': 100}}, 400)
        if self.path == '/t/v1.0/me/threads':
            seen.append(('box', d)); return err() if mode['fail'] == 'threply' and 'reply_to_id' in d else self.out({'id': '31'})
        if self.path == '/t/v1.0/me/threads_publish':
            seen.append(('send', d))
            return err() if mode['fail'] == 'thsend' else self.out({}, 502) if mode['fail'] == 'thdrop' else self.out({'id': '32'})
        assert d['access_token'] == 'PAGETOKEN'
        if self.path.endswith('/comments'): seen.append(('comment', self.path, d['message'])); return err() if mode['fail'] == 'comment' else self.out({'id': '9'})
        seen.append((d['upload_phase'], d))
        if d['upload_phase'] == 'start': return self.out({'video_id': '777'})
        if mode['fail'] == 'finish': return err()
        if mode['fail'] == 'drop': return self.out({}, 502)
        self.out({'success': True})


pushed = []
b64u = lambda b: base64.urlsafe_b64encode(b).decode().rstrip('=')
unb = lambda s: base64.urlsafe_b64decode(s + '='*(-len(s) % 4))
raw = lambda k: k.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
phone, secret = ec.generate_private_key(ec.SECP256R1()), os.urandom(16)      # 假手機


def opened(p, key):
    """照瀏覽器的做法解開通知，並驗證識別簽章。"""
    name, h, b = p
    pub = b[21:86]; kdf = lambda salt, info, n, k: HKDF(hashes.SHA256(), n, salt, info).derive(k)
    ikm = kdf(secret, b'WebPush: info\0' + raw(phone.public_key()) + pub, 32, phone.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub)))
    t = AESGCM(kdf(b[:16], b'Content-Encoding: aes128gcm\0', 16, ikm)).decrypt(kdf(b[:16], b'Content-Encoding: nonce\0', 12, ikm), b[86:], None)
    assert t[-1] == 2 and h['Content-Encoding'] == 'aes128gcm' and int(h['TTL']) > 0
    jwt, k = h['Authorization'].removeprefix('vapid t=').split(', k=')
    a, c, sig = jwt.split('.'); sig = unb(sig); claim = json.loads(unb(c)); assert k == key and claim['aud'] == f'http://127.0.0.1:{fake.server_port}' and time.time() < claim['exp'] < time.time() + 86400
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb(k)).verify(utils.encode_dss_signature(int.from_bytes(sig[:32], 'big'), int.from_bytes(sig[32:], 'big')), f'{a}.{c}'.encode(), ec.ECDSA(hashes.SHA256()))
    return json.loads(t[:-1])


fake = ThreadingHTTPServer(('127.0.0.1', 0), Fake); threading.Thread(target=fake.serve_forever, daemon=True).start()
tmp = Path(tempfile.mkdtemp()); PORT, PW = 8798, 'test-password-123'; U = f'http://localhost:{PORT}'
log = open(tmp/'log', 'w')
dev = subprocess.Popen(['npx', '-y', 'wrangler@4.177.0', 'dev', '--port', str(PORT), '--persist-to', str(tmp/'state'), '--show-interactive-dev-session=false', '--var',
                        f'LOGIN_PASSWORD:{PW}', f'SESSION_KEY:{"s"*40}', f'TEST_BASE:http://127.0.0.1:{fake.server_port}', f'TEST_START:{D(10)}'],
                       cwd=HERE, stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
try:
    for _ in range(120):
        try:
            if requests.get(U + '/', timeout=2).ok: break
        except requests.RequestException: pass
        time.sleep(0.5)
    else: raise SystemExit('沒有啟動：' + (tmp/'log').read_text()[-1500:])
    O = {'Origin': U}
    # 沒登入什麼都看不到
    r = requests.get(U + '/'); assert '密碼' in r.text and '一起發' not in r.text and "frame-ancestors 'none'" in r.headers['Content-Security-Policy']
    r = requests.get(U + '/privacy'); assert r.ok and '隱私政策' in r.text and '__NONCE__' not in r.text and '資安' not in r.text
    assert requests.get(U + '/state').status_code == 401 and requests.post(U + '/publish', json={}, headers=O).status_code == 401
    assert requests.get(U + '/state', headers={'Cookie': '__Host-desk=9999999999999.a.b'}).status_code == 401
    assert requests.post(U + '/login', json={'password': PW}).status_code == 403 and requests.post(U + '/login', json={'password': 'wrong'}, headers=O).status_code == 401
    r = requests.post(U + '/login', json={'password': PW}, headers=O); assert r.ok
    H = {**O, 'Cookie': r.headers['Set-Cookie'].split(';')[0]}; assert all(x in r.headers['Set-Cookie'] for x in ('HttpOnly', 'Secure', 'SameSite=Strict'))
    post = lambda n, **b: requests.post(f'{U}/{n}', json=b, headers=H)
    state = lambda: requests.get(U + '/state', headers=H).json()
    get = lambda i: next(x for p in state()['posts'] for x in p['items'] if x['id'] == i)
    key = lambda n, h, k: D(n).replace('-', '') + f'-{h:02d}00-{k}'
    kinds = lambda: [s[0] for s in seen]

    def wait(i):
        for _ in range(200):
            x = get(i)
            if x.get('job') and not x['job']['on']: return x
            time.sleep(0.1)
        raise SystemExit('逾時 ' + str(x))
    # 內容：舊的不列、連結和早上下午的規則
    s = state(); assert len(s['posts']) == 6 and not s['page'] and not s['threads'] and not s['posts'][0]['open'] and s['posts'][1]['open'], s
    a, b, t0 = get(key(1, 8, 'fb')), get(key(1, 14, 'fb')), get(key(1, 8, 't0'))
    week = (now - timedelta(days=1)).weekday(); long = f"https://youtu.be/{'回顧' if week in (6, 0) else '整理'}{D(2) if week == 0 else D(1)}"
    assert long in a['comment'] and 'sub_confirmation' in a['comment'] and 'shorts' not in a['comment'] and 'youtu.be' not in b['comment'] and 'sub_confirmation' in b['comment']
    assert a['text'] == '粉專內文\n\n🎆 新年快樂\n\n重點問題？\n留言告訴我你的看法。' and t0['text'] == '重點內文 a&b\n\n🎆 新年快樂\n\n重點問題？'
    assert long in t0['comment'] and 'shorts/short-a' in t0['comment'] and get(key(1, 14, 't0'))['comment'] == '一分鐘重點看這則 Shorts 👇\nhttps://youtube.com/shorts/short-b'
    # 連接：粉專與帳號不對就擋
    go = lambda *i, **k: post('publish', ids=list(i), **k)
    r = go(a['id'], t0['id']); assert '還沒連接粉專' in r.json()['error'] and '還沒連接 Threads' in r.json()['error']
    mode['fail'] = 'page'; r = post('connect', app='1', secret='SEC', token='T'); assert r.status_code == 400 and '資安急診室' in r.json()['error']
    mode['fail'] = ''; r = post('connect', app='1', secret='SEC', token='T'); assert r.json()['page'] == '美股觀測站 24H' and 'PAGETOKEN' not in r.text
    r = post('connect-threads', token='OTHER'); assert r.status_code == 400 and '@someone' in r.json()['error']
    r = post('connect-threads', token='THTOKEN'); assert r.json()['threads'] == '@usstock24h' and 'THTOKEN' not in r.text
    assert post('disconnect', what='threads').json()['threads'] is None and post('connect-threads', token='SHORT', secret='S').json()['threads'] == '@usstock24h'
    # 一起發；連按三次只發一次
    mode['fail'] = 'private'; assert 'YouTube 上看不到' in go(a['id']).json()['error']
    mode['fail'] = ''; rs = []
    ts = [threading.Thread(target=lambda: rs.append(go(a['id'], t0['id'], ai=[a['id']]).status_code)) for _ in range(3)]; [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(rs) == [200, 400, 400], rs
    x, y = wait(a['id']), wait(t0['id'])
    assert x['posted']['status'] == y['posted']['status'] == 'ok' and x['posted']['comment'] == y['posted']['comment'] == 'ok' and x['posted']['url'].endswith('/777') and y['posted']['url'], (x, y)
    assert sorted(kinds()) == sorted(['start', 'up', 'finish', 'comment', 'box', 'send', 'box', 'send']), kinds()
    up, fin = next(s for s in seen if s[0] == 'up'), next(s for s in seen if s[0] == 'finish')[1]; assert up[1:] == (True, 'OAuth PAGETOKEN') and fin['description'] == a['text'] and fin['video_state'] == 'PUBLISHED' and fin['is_ai_generated'] == 'true'
    boxes = [s[1] for s in seen if s[0] == 'box']; assert boxes[0]['text'] == t0['text'] and boxes[0]['topic_tag'] == '台股' and boxes[0]['media_type'] == 'VIDEO' and boxes[0]['video_url'] == f'https://usstock24.net/videos/{D(1)}-0800.mp4' and 'is_made_with_ai' not in boxes[0] and boxes[1]['media_type'] == 'TEXT' and boxes[1]['reply_to_id'] == '32' and boxes[1]['text'] == t0['comment'], boxes
    assert '已經發過' in go(a['id']).json()['error'] and '公開' in go(key(0, 0, 'fb')).json()['error']
    # 公布答案各一次
    assert post('answer', id=a['id']).ok and seen[-1] == ('comment', '/g/777/comments', '重點答案') and post('answer', id=a['id']).status_code == 400
    assert post('answer', id=t0['id']).ok and seen[-2][1]['text'] == '重點答案' and get(t0['id'])['posted']['answer'] == 'ok'
    # 連結放主文、改過的字、字數上限
    i = key(1, 14, 't0'); post('clip', on=False); post('inline', on=True); assert post('save', id=i, text='改', comment=get(i)['comment']).ok and get(i)['edited']
    n = len(seen); assert go(i).ok; wait(i); assert len(seen) == n + 2 and seen[n][1]['text'] == '改\n\n一分鐘重點看這則 Shorts 👇\nhttps://youtube.com/shorts/short-b'
    assert seen[n][1]['media_type'] == 'TEXT' and 'video_url' not in seen[n][1]
    post('inline', on=False); post('clip', on=True); i = key(3, 14, 't0'); post('save', id=i, text='字'*499 + '🎆'); assert '上限' in go(i).json()['error'] and post('reset', id=i).ok and not get(i)['edited']
    # FB 失敗的各種情況
    i = key(1, 14, 'fb'); mode['fail'] = 'video'; go(i); x = wait(i); assert '影片檔' in x['job']['error'] and not x.get('posted')
    mode['fail'] = 'finish'; go(i); x = wait(i); assert not x.get('posted') and 'THTOKEN' not in x['job']['error']
    mode['fail'] = 'comment'; go(i); x = wait(i); assert x['posted']['status'] == 'ok' and x['posted']['comment'] == 'failed'
    mode['fail'] = ''; assert post('comment', id=i).ok and get(i)['posted']['comment'] == 'ok'
    i = key(2, 14, 'fb'); mode['fail'] = 'drop'; go(i); x = wait(i); assert x['posted']['status'] == 'unsure' and '不確定' in x['job']['error']
    mode['fail'] = ''; assert '已經發過' in go(i).json()['error'] and post('unmark', id=i).ok and not get(i).get('posted') and post('manual', id=i).ok and get(i)['posted']['manual']
    # Threads 失敗的各種情況
    i = key(2, 14, 't0'); mode['fail'] = 'thsend'; go(i); x = wait(i); assert not x.get('posted') and x['job']['error']
    mode['fail'] = 'threply'; go(i); x = wait(i); assert x['posted']['status'] == 'ok' and x['posted']['comment'] == 'failed' and 'THTOKEN' not in x['job']['error']
    i = key(2, 8, 't0'); mode['fail'] = 'thdrop'; go(i); x = wait(i); assert x['posted']['status'] == 'unsure'
    mode['fail'] = ''; assert '已經發過' in go(i).json()['error']
    # 手機提醒：公開檔案不含資料；沒登入不能登記；只收正規的通知服務
    r = requests.get(U + '/sw.js'); assert r.ok and 'javascript' in r.headers['Content-Type'] and requests.get(U + '/manifest.webmanifest').json()['display'] == 'standalone' and requests.get(U + '/icon.png').content[:4] == b'\x89PNG'
    keys = {'p256dh': b64u(raw(phone.public_key())), 'auth': b64u(secret)}; end = f'http://127.0.0.1:{fake.server_port}/push/'
    assert requests.post(U + '/push-on', json={'endpoint': end + 'a', 'keys': keys}, headers=O).status_code == 401
    for bad in ('https://evil.test/x', 'https://fcm.googleapis.com.evil.test/x', 'http://fcm.googleapis.com/x', 'x'): assert post('push-on', endpoint=bad, keys=keys).status_code == 400, bad
    assert post('push-on', endpoint=end + 'a', keys={'p256dh': 'AA', 'auth': 'AA'}).status_code == 400
    cron = lambda: (requests.get(U + '/cdn-cgi/handler/scheduled').raise_for_status(), [pushed.pop(0) for _ in list(pushed)])[1]
    def add(mins, vid):      # 幾分鐘前公開的 Shorts
        at = datetime.now(TPE) - timedelta(minutes=mins); a, b = day(at.date().isoformat(), at.hour, vid)
        a['slot'] = b['slot'] = at.strftime('%Y-%m-%dT%H:%M:00+08:00'); b['youtube']['publishAt'] = at.isoformat()
        data['threads']['drafts'].append(a); data['reports']['reports'].append(b); return at.strftime('%Y%m%d-%H%M')
    new = add(1, 'new'); add(-5, 'fresh'); add(300, 'stale'); time.sleep(10.5)      # 草稿 10 秒內不重讀
    assert cron() == []                                                       # 還沒有手機登記
    st = post('push-on', endpoint=end + 'a', keys=keys).json(); assert st['devices'] == 1 and post('push-on', endpoint=end + 'a', keys=keys).json()['devices'] == 1
    assert post('push-test', endpoint=end + 'a').ok and opened(pushed.pop(), st['pushKey'])['title'] == '測試通知' and post('push-test', endpoint=end + 'zz').status_code == 400
    mode['push'] = 500; assert len(cron()) == 1                               # 沒送成，下次重試
    mode['push'] = 201; got = [opened(p, st['pushKey']) for p in cron()]; assert got == [{'id': new, 'title': '可以發 FB、Threads 了', 'body': '標題new'}], got
    n = next(p for p in state()['posts'] if p['key'] == new)['nudge']; assert n['times'] == 1 and [x['got'] for x in n['log']] == [['fail'], ['ok']] and state()['phones'] == ['127.0.0.1'], n
    assert cron() == [] and post('manual', id=new + '-fb').ok; time.sleep(1.6)      # 不連續吵；發了一邊，只提醒另一邊
    got = [opened(p, st['pushKey'])['title'] for p in cron()]; assert got == ['還沒發到 Threads'], got
    time.sleep(1.6); assert cron() == []                                      # 最多兩次
    two = add(50, 'two'); done = add(40, 'done'); time.sleep(10.5); assert post('manual', id=done + '-fb').ok and post('manual', id=done + '-t0').ok
    mode['push'] = 410; got = cron(); assert [opened(p, st['pushKey'])['id'] for p in got] == [two] and state()['devices'] == 0      # 都發了不提醒；手機取消後自動移除
    mode['push'] = 201; post('push-on', endpoint=end + 'a', keys=keys); assert post('push-off', endpoint=end + 'a').json()['devices'] == 0
    if '--stay' in sys.argv:
        print('網址', U, '測試密碼', PW, flush=True); time.sleep(900)
    codes = [requests.post(U + '/login', json={'password': 'x'}, headers=O).status_code for _ in range(7)]; assert codes[-1] == 429, codes
    assert not [l for l in (tmp/'log').read_text().splitlines() if 'TOKEN' in l or 'ERROR' in l]
    print('全部通過', flush=True)
except Exception:
    print((tmp/'log').read_text()[-1500:]); raise
finally:
    os.killpg(dev.pid, signal.SIGTERM)
