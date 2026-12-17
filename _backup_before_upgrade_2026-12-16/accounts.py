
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

        # Admin account setup / password reset
        password = os.getenv('MEDSEG_ADMIN_PASSWORD')

        if password:
            if not 6 <= len(password) <= 128:
                raise RuntimeError(
                    'Admin password must be 6-128 characters'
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
                'admin',
                salt,
                hashed_password,
                'admin'
            ))

            c.execute(
                'DELETE FROM sessions WHERE name=?',
                ('admin',)
            )

            c.commit()

            print('[SUCCESS] Admin account configured.')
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

        if not r:
            return None
        user = dict(r)
        if user['role'] == 'admin':
            user['role'] = 'doctor'
        return user

    # Authentication middleware
    @app.middleware('http')
    async def guard(req: Request, call_next):
        p = req.url.path
        user = identity(req)
        req.state.user = user

        public_routes = (
            '/api/login',
            '/api/register',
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
                p.startswith('/api/admin')
                and user['role'] != 'admin'
            ):
                return JSONResponse(
                    {'detail': 'Админ эрх шаардлагатай'},
                    status_code=403
                )

            if p.startswith('/api/studies/'):
                study_id = p.split('/')[3]

                with db() as c:
                    owner = c.execute(
                        'SELECT name FROM owners WHERE study=?',
                        (study_id,)
                    ).fetchone()

                if user['role'] not in ('admin', 'doctor'):
                    if not owner or owner[0] != user['name']:
                        return JSONResponse(
                            {'detail': 'Хандах эрхгүй'},
                            status_code=403
                        )

                if (
                    p.endswith('/decision')
                    and user['role'] not in ('admin', 'doctor')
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

            allowed.append(
                str(req.base_url).rstrip('/')
            )

            if req.headers['origin'] not in allowed:
                return JSONResponse(
                    {'detail': 'Origin rejected'},
                    status_code=403
                )

        return await call_next(req)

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
        name: str = Form(...),
        password: str = Form(...)
    ):
        name = name.strip()

        if name.lower() == 'admin':
            name = 'admin'

        with db() as c:
            r = c.execute(
                'SELECT * FROM users WHERE name=?',
                (name,)
            ).fetchone()

            if (
                not r
                or len(password) > 128
                or not hmac.compare_digest(
                    r['digest'],
                    digest(password, r['salt'])
                )
            ):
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

        response = JSONResponse({
            'ok': True,
            'name': name,
            'role': r['role']
        })

        response.set_cookie(
            key='medseg_session',
            value=token,
            httponly=True,
            samesite='lax',
            secure=os.getenv('MEDSEG_SECURE_COOKIE') == '1',
            max_age=28800,
            path='/'
        )

        print(f'[LOGIN SUCCESS] {name} ({r["role"]})')

        return response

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

    # Admin: users list
    @app.get('/api/admin/users')
    def users():
        with db() as c:
            return [
                dict(r)
                for r in c.execute(
                    'SELECT name, role FROM users ORDER BY name'
                )
            ]

    # Admin: create a doctor account with an initial password
    @app.post('/api/admin/doctors')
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

    # Admin: remove a doctor and revoke active sessions
    @app.delete('/api/admin/doctors/{name}')
    def delete_doctor(name: str):
        name = name.strip().lower()
        with db() as c:
            doctor = c.execute(
                'SELECT role FROM users WHERE name=?', (name,)
            ).fetchone()
            if not doctor or doctor['role'] != 'doctor':
                raise HTTPException(404, 'Эмчийн бүртгэл олдсонгүй')
            c.execute('UPDATE owners SET name=? WHERE name=?', ('admin', name))
            c.execute('DELETE FROM sessions WHERE name=?', (name,))
            c.execute('DELETE FROM users WHERE name=?', (name,))
            c.commit()
        return {'ok': True, 'name': name}

    # Admin: change user role
    @app.post('/api/admin/role')
    def role(
        name: str = Form(...),
        role: str = Form(...)
    ):
        if name == 'admin' or role not in ('user', 'doctor'):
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
