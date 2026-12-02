from fastapi.testclient import TestClient
from pydantic import SecretStr

from bot_wumtaaba.config import Settings
from bot_wumtaaba.main import create_app


def config(database, **extra):
    return Settings(_env_file=None, whatsapp_token='test', meta_app_secret='test',
                    webhook_verify_token='x'*32, gemini_api_key='test',
                    whatsapp_phone_number_id='123', allowed_senders='22670000000',
                    **database, aws_access_key_id='test-key',
                    aws_secret_access_key='test-secret', admin_password='test-password-'+'x'*32,
                    **extra)


def test_admin_private_session_logout_and_headers(database):
    settings = config(database)
    with TestClient(create_app(settings, run_worker=False), base_url='https://testserver') as client:
        for endpoint in ('overview', 'agreements', 'agreement-sellers', 'conversations', 'reminders', 'media/in:abc'):
            assert client.get('/admin/api/'+endpoint).status_code == 401
        assert client.post('/admin/login', json={'password':'wrong'}).status_code == 401
        response = client.post('/admin/login', json={'password':settings.admin_password.get_secret_value()})
        assert response.status_code == 200
        assert all(x in response.headers['set-cookie'].lower() for x in ['httponly','secure','samesite=strict'])
        response = client.get('/admin/api/overview')
        assert response.status_code == 200
        assert response.headers['cache-control'] == 'no-store'
        assert 'test-password' not in response.text
        assert client.get('/admin/api/conversations/999').status_code == 404
        assert client.get('/admin/api/media/in:missing').status_code == 404
        client.post('/admin/logout')
        assert client.get('/admin/api/overview').status_code == 401


def test_admin_origin_and_bruteforce(database):
    with TestClient(create_app(config(database), run_worker=False)) as client:
        assert client.post('/admin/login', json={'password':'wrong'},
                           headers={'Origin':'https://evil.example'}).status_code == 403
        for _ in range(10):
            assert client.post('/admin/login', json={'password':'wrong'}).status_code == 401
        assert client.post('/admin/login', json={'password':'wrong'}).status_code == 429


def test_admin_session_lasts_thirty_days(database, monkeypatch):
    import time

    now = time.time()
    monkeypatch.setattr('bot_wumtaaba.admin.time.time', lambda: now)
    settings = config(database)
    with TestClient(create_app(settings, run_worker=False), base_url='https://testserver') as client:
        response = client.post('/admin/login', json={'password': settings.admin_password.get_secret_value()})
        assert response.status_code == 200
        assert 'Max-Age=2592000' in response.headers['set-cookie']
        now += 29 * 24 * 3600
        assert client.get('/admin/api/environment').status_code == 200
        now += 24 * 3600 + 1
        assert client.get('/admin/api/environment').status_code == 401


def test_admin_session_survives_restart_and_logout_is_durable(database):
    import hashlib

    settings = config(database)
    with TestClient(create_app(settings, run_worker=False), base_url='https://testserver') as client:
        client.post('/admin/login', json={'password': settings.admin_password.get_secret_value()})
        token = client.cookies.get('wuumtaaba_admin')
        row = client.app.state.store.db.execute('SELECT * FROM admin_sessions').fetchone()
        assert row['token_hash'] == hashlib.sha256(token.encode()).hexdigest()
        assert token not in str(row)
    # Recreate both the application and its database connection, as on a Fly wake-up.
    with TestClient(create_app(settings, run_worker=False), base_url='https://testserver') as client:
        client.cookies.set('wuumtaaba_admin', token)
        assert client.get('/admin/api/environment').status_code == 200
        assert client.post('/admin/logout').status_code == 200
    with TestClient(create_app(settings, run_worker=False), base_url='https://testserver') as client:
        client.cookies.set('wuumtaaba_admin', token)
        assert client.get('/admin/api/environment').status_code == 401


def test_admin_password_change_invalidates_persistent_session(database):
    settings = config(database)
    with TestClient(create_app(settings, run_worker=False), base_url='https://testserver') as client:
        client.post('/admin/login', json={'password': settings.admin_password.get_secret_value()})
        token = client.cookies.get('wuumtaaba_admin')
    settings = settings.model_copy(update={'admin_password': SecretStr('new-password-' + 'z'*32)})
    with TestClient(create_app(settings, run_worker=False), base_url='https://testserver') as client:
        client.cookies.set('wuumtaaba_admin', token)
        assert client.get('/admin/api/environment').status_code == 401


def test_admin_disabled_by_default(database):
    settings = config(database)
    settings = Settings(**{**settings.model_dump(), 'admin_password':''})
    with TestClient(create_app(settings, run_worker=False)) as client:
        assert client.post('/admin/login', json={'password':''}).status_code == 503


def test_shell_csp_and_no_inline_events(database):
    with TestClient(create_app(config(database), run_worker=False)) as client:
        response = client.get('/admin')
        assert response.status_code == 200
        assert "frame-ancestors 'none'" in response.headers['content-security-policy']
        assert 'unsafe-inline' not in response.headers['content-security-policy']
        assert 'sha256-' in response.headers['content-security-policy']


def test_audio_private_and_supports_range(database, media):
    settings = config(database)
    name = 'a' * 64 + '.audio'
    media.objects[name] = (b'OggS' + b'0' * 96, 'audio/ogg')
    with TestClient(create_app(settings, run_worker=False), base_url='https://testserver') as client:
        client.app.state.media = media
        store = client.app.state.store
        store.enqueue('clip','22670000000',{'type':'audio','audio':{'id':'meta-id'}})
        store.record_media('clip', {'storage_path':name,'mime_type':'audio/ogg'}, transcript='Bonjour')
        assert client.get('/admin/api/media/in:clip').status_code == 401
        client.post('/admin/login',json={'password':settings.admin_password.get_secret_value()},
                    headers={'Origin':'https://testserver'})
        response=client.get('/admin/api/media/in:clip',headers={'Range':'bytes=0-3'})
        assert response.status_code == 206
        assert response.content == b'OggS'
        assert response.headers['content-type'] == 'audio/ogg'
        assert response.headers['cache-control'] == 'no-store'
        detail=client.get('/admin/api/conversations/22670000000').json()
        assert detail['messages'][0]['media']['transcript'] == 'Bonjour'
        assert 'storage_path' not in str(detail)


def test_models_admin_auth_offline_and_persisted_selection(database):
    from bot_wumtaaba.model_bridge import ModelBridge

    settings = config(database)
    with TestClient(create_app(settings, run_worker=False), base_url='https://testserver') as client:
        bridge = ModelBridge(client.app.state.store, 'test-bridge-secret-' + 'x'*32)
        client.app.state.model_bridge = bridge
        assert client.get('/admin/api/models').status_code == 401
        assert client.post('/admin/api/models', json={'provider': 'mac'}).status_code == 401
        client.post('/admin/login', json={'password': settings.admin_password.get_secret_value()})
        status = client.get('/admin/api/models')
        assert status.status_code == 200 and status.json()['provider'] == 'cloud'
        assert status.headers['cache-control'] == 'no-store'
        assert 'test-bridge-secret' not in status.text
        assert client.post('/admin/api/models', json={'provider': 'mac'}).status_code == 409
        bridge.poll(heartbeat_only=True)
        response = client.post('/admin/api/models', json={'provider': 'mac'},
                               headers={'Origin': 'https://testserver'})
        assert response.status_code == 200 and response.json()['provider'] == 'mac'
        assert bridge.provider == 'mac'
        assert client.post('/admin/api/models', json={'provider': 'cloud'},
                           headers={'Origin': 'https://evil.test'}).status_code == 403
        assert bridge.provider == 'mac'
        response = client.post('/admin/api/models', json={'provider': 'cloud'})
        assert response.status_code == 200 and bridge.provider == 'cloud'
        client.post('/admin/logout')
        assert client.get('/admin/api/models').status_code == 401


def test_models_admin_strict_small_json(database):
    from bot_wumtaaba.model_bridge import ModelBridge

    settings = config(database)
    with TestClient(create_app(settings, run_worker=False), base_url='https://testserver') as client:
        bridge = ModelBridge(client.app.state.store, 'test-bridge-secret-' + 'x'*32)
        client.app.state.model_bridge = bridge
        client.post('/admin/login', json={'password': settings.admin_password.get_secret_value()})
        for value in ({'provider': 'other'}, {'provider': []}, {'provider': 'cloud', 'extra': True}, []):
            assert client.post('/admin/api/models', json=value).status_code == 400
        assert client.post('/admin/api/models', content='{"provider":"mac"}',
                           headers={'Content-Type': 'text/plain'}).status_code == 400
        assert client.post('/admin/api/models', content='not-json',
                           headers={'Content-Type': 'application/json'}).status_code == 400
        assert client.post('/admin/api/models', content='x'*1025,
                           headers={'Content-Type': 'application/json'}).status_code == 413
        assert bridge.provider == 'cloud'


def test_check_uses_admin_session_and_private_assets(database):
    settings = config(database)
    with TestClient(create_app(settings, run_worker=False), base_url='https://testserver') as client:
        page = client.get('/admin/check', follow_redirects=False)
        assert page.status_code == 303 and page.headers['location'] == '/admin?next=check'
        assert client.get('/admin/check/assets/check.js').status_code == 401
        client.post('/admin/login', json={'password': settings.admin_password.get_secret_value()})
        page = client.get('/admin/check')
        assert page.status_code == 200
        assert "media-src 'self' blob:" in page.headers['content-security-policy']
        assert "frame-ancestors 'none'" in page.headers['content-security-policy']
        assert 'unsafe-inline' not in page.headers['content-security-policy']
        assert page.headers['cache-control'] == 'no-store'
        for asset in ('check.js', 'check.css', 'check-library.js', 'check-recording-worklet.js'):
            response = client.get('/admin/check/assets/' + asset)
            assert response.status_code == 200
            assert response.headers['x-content-type-options'] == 'nosniff'
        assert client.get('/admin/check/assets/admin.py').status_code == 404
        shell = client.get('/admin').text
        assert 'data-admin-sidebar' in shell
        assert '/admin/assets/admin-shell.js' in shell
        assert client.get('/admin/assets/admin-shell.js').status_code == 200


def test_whatsapp_model_selection_is_private_atomic_and_persistent(database):
    settings = config(database, moore_neon_enabled=True)
    path = "/admin/api/models/whatsapp"
    chosen = {"transcription": "antigravity/carbon-low", "translation": "antigravity/neon"}
    with TestClient(create_app(settings, run_worker=False), base_url="https://testserver") as client:
        assert client.get(path).status_code == 401
        assert client.post(path, json=chosen).status_code == 401
        client.post("/admin/login", json={"password": settings.admin_password.get_secret_value()})
        assert client.get(path).json()["transcription"] == "antigravity/neon"
        assert client.post(path, json=chosen, headers={"Origin": "https://evil.test"}).status_code == 403
        assert client.post(path, json=chosen).json()["transcription"] == "antigravity/carbon-low"
        for body in ({"translation": "antigravity/neon"}, {**chosen, "translation": []},
                     {**chosen, "transcription": "carbon-high"}, {**chosen, "provider": "mac"}):
            assert client.post(path, json=body).status_code == 400
    with TestClient(create_app(settings, run_worker=False), base_url="https://testserver") as client:
        client.post("/admin/login", json={"password": settings.admin_password.get_secret_value()})
        status = client.get(path).json()
        assert {key: status[key] for key in chosen} == chosen
        assert status["enabled"] is True
        assert {opt["id"] for opt in status["options"]} == {*chosen.values(), "gemini-api/carbon-medium"}
        assert client.get("/admin/api/models").json()["provider"] == "cloud"
