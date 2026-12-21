
import os
import hashlib
import secrets
import time
import hmac

from fastapi import HTTPException, Request, Form
from fastapi.responses import JSONResponse


def digest(password, salt):
    return hashlib.pbkdf2_hmac(
        'sha256',
        password.encode(),
        bytes.fromhex(salt),
        600000
    ).hex()


def install(app, db):
    login_failures = {}
    guest_attempts = []
    # Production frontend shares a host-only session cookie through the Vercel rewrite.
    public_origin = 'https://med-seq-assist-sz5f-eta.vercel.app'

    def session_cookie(response, req, token, max_age):
        secure = (os.getenv('MEDSEG_SECURE_COOKIE') == '1'
                  or req.url.scheme == 'https'
                  or req.headers.get('origin') == public_origin)
        response.set_cookie('medseg_session', token, httponly=True,
                            samesite='lax', secure=secure, max_age=max_age, path='/')
        return response


    # Database tables
    with db() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS users(
                name TEXT PRIMARY KEY,
                salt TEXT,
                digest TEXT,
                role TEXT
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS sessions(
                token TEXT PRIMARY KEY,
                name TEXT,
                expires INTEGER
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS owners(
                study TEXT PRIMARY KEY,
                name TEXT
            )
        """)

        # Preserve the former administrator as an independent full-access
        # account instead of renaming or deleting it.
        doctor = c.execute("SELECT 1 FROM users WHERE name='doctor'").fetchone()
        former_admin = c.execute("SELECT 1 FROM users WHERE name='admin'").fetchone()
        if former_admin:
            c.execute("UPDATE users SET role='doctor' WHERE name='admin'")
        c.execute("UPDATE users SET role='doctor' WHERE role='admin'")

        # Optional first-run/reset password for the clinician account.
        password = os.getenv('MEDSEG_DOCTOR_PASSWORD')

        if password:
            if not 6 <= len(password) <= 128:
                raise RuntimeError(
                    'Doctor password must be 6-128 characters'
                )

            salt = secrets.token_hex(16)
            hashed_password = digest(password, salt)

            c.execute("""
                INSERT INTO users(name, salt, digest, role)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    salt = excluded.salt,
                    digest = excluded.digest,
                    role = excluded.role
            """, (
                'doctor',
                salt,
                hashed_password,
                'doctor'
            ))
            c.execute("""
                INSERT INTO users(name, salt, digest, role)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    salt = excluded.salt,
                    digest = excluded.digest,
                    role = excluded.role
            """, (
                'admin',
                salt,
                hashed_password,
                'doctor'
            ))

            c.execute(
                'DELETE FROM sessions WHERE name=?',
                ('doctor',)
            )
            c.execute(
                'DELETE FROM sessions WHERE name=?',
                ('admin',)
            )

            c.commit()

            print('[SUCCESS] Doctor account configured.')
            print('[SUCCESS] Username: doctor')
            print('[SUCCESS] Administrator account configured.')
            print('[SUCCESS] Username: admin')

    # Current user
    def identity(req):
        token = req.cookies.get('medseg_session', '')

        if not token:
            return None

        token_hash = hashlib.sha256(
            token.encode()
        ).hexdigest()

        with db() as c:
            r = c.execute("""
                SELECT u.name, u.role
                FROM sessions s
                JOIN users u ON u.name = s.name
                WHERE s.token = ?
                AND s.expires > ?
            """, (token_hash, time.time())).fetchone()

        return dict(r) if r else None

    # Authentication middleware
    @app.middleware('http')
    async def guard(req: Request, call_next):
        p = req.url.path
        user = identity(req)
        req.state.user = user

        public_routes = (
            '/api/login',
            '/api/register',
            '/api/guest',
            '/api/health'
        )

        if (
            p.startswith('/api/')
            and p not in public_routes
            and req.method != 'OPTIONS'
        ):
            if not user:
                return JSONResponse(
                    {'detail': 'Нэвтэрнэ үү'},
                    status_code=401
                )

            if (
                p.startswith('/api/clinic/')
                and user['role'] != 'doctor'
            ):
                return JSONResponse(
                    {'detail': 'Эмчийн эрх шаардлагатай'},
                    status_code=403
                )

            if p.startswith('/api/studies/'):
                study_id = p.split('/')[3]

                with db() as c:
                    owner = c.execute(
                        'SELECT name FROM owners WHERE study=?',
                        (study_id,)
                    ).fetchone()

                if user['role'] != 'doctor':
                    if not owner or owner[0] != user['name']:
                        return JSONResponse(
                            {'detail': 'Хандах эрхгүй'},
                            status_code=403
                        )

                if (
                    p.endswith('/decision')
                    and user['role'] != 'doctor'
                ):
                    return JSONResponse(
                        {'detail': 'Эмчийн эрх шаардлагатай'},
                        status_code=403
                    )

        # Origin protection
        if (
            req.method not in ('GET', 'HEAD', 'OPTIONS')
            and req.headers.get('origin')
        ):
            allowed = [
                x.strip()
                for x in os.getenv(
                    'MEDSEG_ORIGINS', ''
                ).split(',')
                if x.strip()
            ]

            allowed.extend((str(req.base_url).rstrip('/'), public_origin))

            if req.headers['origin'] not in allowed:
                return JSONResponse(
                    {'detail': 'Origin rejected'},
                    status_code=403
                )

        response = await call_next(req)
        if p.startswith('/api/'):
            response.headers['Cache-Control'] = 'private, no-store'
        return response

    @app.post('/api/guest')
    def guest(req: Request):
        # Reuse the current session if present; never promote a visitor to doctor.
        if req.state.user:
            return {'ok': True, **req.state.user}
        now = int(time.time())
        guest_attempts[:] = [stamp for stamp in guest_attempts if now - stamp < 60]
        if len(guest_attempts) >= 30:
            raise HTTPException(429, 'Зочны хүсэлт их байна. Түр хүлээнэ үү.')
        guest_attempts.append(now)
        name = 'guest_' + secrets.token_hex(12)
        token = secrets.token_urlsafe(32)
        salt = secrets.token_hex(16)
        # No public password; the guest can only use this short-lived session.
        with db() as c:
            c.execute('DELETE FROM sessions WHERE expires <= ?', (now,))
            if c.execute("SELECT COUNT(*) FROM sessions s JOIN users u ON s.name=u.name WHERE u.role='guest'").fetchone()[0] >= 80:
                raise HTTPException(429, 'Зочны идэвхтэй хандалтын хязгаар хүрсэн. Түр хүлээнэ үү.')
            c.execute("INSERT INTO users(name,salt,digest,role) VALUES(?,?,?,?)",
                      (name, salt, digest(secrets.token_urlsafe(32), salt), 'guest'))
            c.execute("INSERT INTO sessions(token,name,expires) VALUES(?,?,?)",
                      (hashlib.sha256(token.encode()).hexdigest(), name, now + 7200))
        return session_cookie(JSONResponse({'ok': True, 'name': name, 'role': 'guest'}), req, token, 7200)

    # Register
    @app.post('/api/register')
    def register(
        name: str = Form(...),
        password: str = Form(...)
    ):
        name = name.strip().lower()

        if (
            not name.isascii()
            or not name.isalnum()
            or not 3 <= len(name) <= 40
        ):
            raise HTTPException(
                400,
                'Хэрэглэгчийн нэр 3-40 латин үсэг эсвэл тоо байна'
            )

        if not 6 <= len(password) <= 128:
            raise HTTPException(
                400,
                'Нууц үг 6–128 тэмдэгт байна'
            )

        salt = secrets.token_hex(16)

        with db() as c:
            existing = c.execute(
                'SELECT 1 FROM users WHERE name=?',
                (name,)
            ).fetchone()

            if existing:
                raise HTTPException(
                    409,
                    'Хэрэглэгчийн нэр бүртгэлтэй байна'
                )

            c.execute("""
                INSERT INTO users(name, salt, digest, role)
                VALUES (?, ?, ?, ?)
            """, (
                name,
                salt,
                digest(password, salt),
                'user'
            ))

            c.commit()

        return {
            'ok': True,
            'message': 'Бүртгэл амжилттай'
        }

    # Login
    @app.post('/api/login')
    def login(
        req: Request,
        name: str = Form(...),
        password: str = Form(...)
    ):
        name = name.strip().lower()

        bucket = f"{req.client.host if req.client else 'unknown'}:{name.lower()}"
        recent = [stamp for stamp in login_failures.get(bucket, []) if time.time() - stamp < 300]
        if len(recent) >= 8:
            raise HTTPException(429, 'Олон удаа буруу оролдлоо. 5 минутын дараа дахин оролдоно уу.')
        with db() as c:
            r = c.execute(
                'SELECT * FROM users WHERE name=?',
                (name,)
            ).fetchone()

            if (
                not r
                or r['role'] == 'guest'
                or len(password) > 128
                or not hmac.compare_digest(
                    r['digest'],
                    digest(password, r['salt'])
                )
            ):
                recent.append(time.time())
                login_failures[bucket] = recent
                raise HTTPException(
                    401,
                    'Хэрэглэгчийн нэр эсвэл нууц үг буруу'
                )
            token = secrets.token_urlsafe(32)

            token_hash = hashlib.sha256(
                token.encode()
            ).hexdigest()

            c.execute(
                'DELETE FROM sessions WHERE expires <= ?',
                (time.time(),)
            )

            c.execute("""
                INSERT INTO sessions(token, name, expires)
                VALUES (?, ?, ?)
            """, (
                token_hash,
                name,
                int(time.time() + 28800)
            ))

            c.commit()
        login_failures.pop(bucket, None)

        response = JSONResponse({
            'ok': True,
            'name': name,
            'role': r['role']
        })

        session_cookie(response, req, token, 28800)

        print(f'[LOGIN SUCCESS] {name} ({r["role"]})')

        return response

    @app.post('/api/password')
    def change_password(req: Request, current_password: str = Form(...),
                        new_password: str = Form(...)):
        user = req.state.user
        if user['role'] == 'guest':
            raise HTTPException(403, 'Зочны бүртгэлд нууц үг байхгүй.')
        if not 6 <= len(new_password) <= 128:
            raise HTTPException(400, 'Шинэ нууц үг 6–128 тэмдэгт байна.')
        with db() as c:
            row = c.execute('SELECT salt,digest FROM users WHERE name=?', (user['name'],)).fetchone()
            if not row or not hmac.compare_digest(row['digest'], digest(current_password, row['salt'])):
                raise HTTPException(401, 'Одоогийн нууц үг буруу байна.')
            salt = secrets.token_hex(16)
            c.execute('UPDATE users SET salt=?, digest=? WHERE name=?',
                      (salt, digest(new_password, salt), user['name']))
            token = req.cookies.get('medseg_session', '')
            token_hash = hashlib.sha256(token.encode()).hexdigest()
            c.execute('DELETE FROM sessions WHERE name=? AND token<>?', (user['name'], token_hash))
            c.commit()
        return {'ok': True}

    # Logout
    @app.post('/api/logout')
    def logout(req: Request):
        token = req.cookies.get('medseg_session', '')

        token_hash = hashlib.sha256(
            token.encode()
        ).hexdigest()

        with db() as c:
            c.execute(
                'DELETE FROM sessions WHERE token=?',
                (token_hash,)
            )
            c.commit()

        response = JSONResponse({'ok': True})
        response.delete_cookie('medseg_session', path='/')

        return response

    # Current user
    @app.get('/api/me')
    def me(req: Request):
        return req.state.user

    # Doctor: users list
    @app.get('/api/clinic/users')
    def users():
        with db() as c:
            return [
                dict(r)
                for r in c.execute(
                    'SELECT name, role FROM users ORDER BY name'
                )
            ]

    # Doctor: create a doctor account with an initial password
    @app.post('/api/clinic/doctors')
    def create_doctor(
        name: str = Form(...),
        password: str = Form(...)
    ):
        name = name.strip().lower()
        if not name.isascii() or not name.isalnum() or not 3 <= len(name) <= 40:
            raise HTTPException(400, 'Нэвтрэх нэр 3–40 латин үсэг эсвэл тоо байна')
        if not 6 <= len(password) <= 128:
            raise HTTPException(400, 'Нууц үг 6–128 тэмдэгт байна')

        salt = secrets.token_hex(16)
        with db() as c:
            if c.execute('SELECT 1 FROM users WHERE name=?', (name,)).fetchone():
                raise HTTPException(409, 'Энэ нэвтрэх нэр ашиглагдаж байна')
            c.execute(
                'INSERT INTO users(name, salt, digest, role) VALUES(?,?,?,?)',
                (name, salt, digest(password, salt), 'doctor'),
            )
            c.commit()
        return {'ok': True, 'name': name, 'role': 'doctor'}

    # Doctor: remove a doctor and revoke active sessions
    @app.delete('/api/clinic/doctors/{name}')
    def delete_doctor(name: str, req: Request):
        name = name.strip().lower()
        if name == 'doctor' or name == req.state.user['name']:
            raise HTTPException(400, 'Нэвтэрсэн эмч өөрийн бүртгэлийг хаах боломжгүй')
        with db() as c:
            doctor = c.execute(
                'SELECT role FROM users WHERE name=?', (name,)
            ).fetchone()
            if not doctor or doctor['role'] != 'doctor':
                raise HTTPException(404, 'Эмчийн бүртгэл олдсонгүй')
            c.execute('UPDATE owners SET name=? WHERE name=?', ('doctor', name))
            c.execute('UPDATE chats SET owner=? WHERE owner=?', ('doctor', name))
            c.execute('DELETE FROM sessions WHERE name=?', (name,))
            c.execute('DELETE FROM users WHERE name=?', (name,))
            c.commit()
        return {'ok': True, 'name': name}

    # Doctor: change user role
    @app.post('/api/clinic/role')
    def role(
        req: Request,
        name: str = Form(...),
        role: str = Form(...)
    ):
        if name.startswith('guest_') or name == 'doctor' or (name == req.state.user['name'] and role != 'doctor') or role not in ('user', 'doctor'):
            raise HTTPException(
                400,
                'Хэрэглэгчийн эрх буруу'
            )

        with db() as c:
            result = c.execute(
                'UPDATE users SET role=? WHERE name=?',
                (role, name)
            )

            if result.rowcount == 0:
                raise HTTPException(
                    404,
                    'Хэрэглэгч олдсонгүй'
                )

            c.commit()

        return {
            'ok': True,
            'message': 'Хэрэглэгчийн эрх шинэчлэгдлээ'
        }

