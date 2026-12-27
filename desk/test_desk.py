"""在本機跑發文網頁，用假的網站、Facebook 和 Threads 測試，不會真的發文。python3 -B desk/test_desk.py（--stay 測完不關，方便看畫面）"""
import json, os, signal, subprocess, sys, tempfile, threading, time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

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
    if '--stay' in sys.argv:
        print('網址', U, '測試密碼', PW, flush=True); time.sleep(900)
    codes = [requests.post(U + '/login', json={'password': 'x'}, headers=O).status_code for _ in range(7)]; assert codes[-1] == 429, codes
    assert not [l for l in (tmp/'log').read_text().splitlines() if 'TOKEN' in l or 'ERROR' in l]
    print('全部通過', flush=True)
except Exception:
    print((tmp/'log').read_text()[-1500:]); raise
finally:
    os.killpg(dev.pid, signal.SIGTERM)
